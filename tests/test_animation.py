"""GIFs and stickers that move: decoded, written for the terminal, cached."""

import asyncio
import base64
import gzip
import io
import json
import os

import pytest
from PIL import Image
from rich.segment import Segment

from peyk import animation, images
from peyk.backend import sample, sample_files
from peyk.backend.fake import FakeBackend
from peyk.cache import FileCache
from peyk.images import Box
from peyk.models import Media
from peyk.platform.graphics import Graphics
from peyk.ui import gallery
from peyk.ui.gallery import Gallery

ITERM = Graphics(iterm=True, cell=(10, 20), half=False)
GIF = sample.GIFS[0]
LOTTIE, VIDEO = sample.MOVING[0], sample.MOVING[2]


def frames_of(data: bytes) -> int:
    with Image.open(io.BytesIO(data)) as image:
        return getattr(image, "n_frames", 1)


@pytest.mark.parametrize(
    ("media", "mode", "clear"), [(GIF, "RGB", False), (LOTTIE, "RGBA", True), (VIDEO, "RGBA", True)]
)
def test_what_telegram_sends_is_decoded(media, mode, clear):
    clip = animation.decode(sample_files.animation_file(media), media.mime, 120)
    assert clip and len(clip.frames) > 1 and len(clip.durations) == len(clip.frames)
    assert {f.mode for f in clip.frames} == {mode} and clip.clear is clear
    assert max(clip.frames[0].size) == 120
    assert min(clip.durations) >= animation.SHORTEST


def test_lottie_keeps_its_speed():
    clip = animation.decode(sample_files.animation_file(LOTTIE), LOTTIE.mime, 64)
    assert clip and sum(clip.durations) == pytest.approx(1000, abs=60)  # 60 frames at 60 a second


@pytest.mark.parametrize(
    ("data", "mime"),
    [
        (b"not a video", "video/mp4"),
        (b"not a video", "video/webm"),
        (b"not gzip", animation.LOTTIE),
        (gzip.compress(b"{not json"), animation.LOTTIE),
        (gzip.compress(b"\0" * (animation.MAX_JSON + 1)), animation.LOTTIE),  # unpacks too big
        (b"anything", "image/jpeg"),
    ],
    ids=["mp4", "webm", "not-gzip", "not-json", "too-big", "jpeg"],
)
def test_bad_files_are_not_played(data, mime):
    assert animation.decode(data, mime, 64) is None


def test_lottie_does_not_read_files_from_this_computer(tmp_path):
    secret = tmp_path / "secret.png"
    Image.new("RGB", (8, 8), (255, 0, 0)).save(secret)
    document = json.loads(gzip.decompress(sample_files.animation_file(LOTTIE)))
    document["assets"] = [{"id": "x", "w": 8, "h": 8, "u": f"{tmp_path}/", "p": "secret.png"}]
    clip = animation.decode(gzip.compress(json.dumps(document).encode()), LOTTIE.mime, 64)
    assert clip  # still played, without the picture


def test_only_small_gifs_and_stickers_that_move():
    assert animation.animated(GIF) and animation.animated(LOTTIE) and animation.animated(VIDEO)
    assert not animation.animated(sample.FACES[0])  # a still WebP
    big = Media("gif", "GIF", 1, "", "video/mp4", animation.MAX_BYTES + 1, True, 320, 180)
    assert not animation.animated(big)
    video = Media("video", "Video", 1, "", "video/mp4", 1000, True, 320, 180)
    assert not animation.animated(video)


@pytest.mark.parametrize(("media", "mode"), [(GIF, "RGB"), (LOTTIE, "RGBA"), (VIDEO, "RGBA")])
def test_written_as_animated_webp(media, mode):
    clip = animation.decode(sample_files.animation_file(media), media.mime, 64)
    data = animation.encode(clip, (40, 30))
    assert data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    with Image.open(io.BytesIO(data)) as image:
        assert image.size == (40, 30) and image.n_frames > 1 and image.mode == mode


def test_clear_ones_are_whole_in_every_frame():
    """WezTerm would leave the last frame where a frame of changes is clear."""
    clip = animation.decode(sample_files.animation_file(VIDEO), VIDEO.mime, 64)
    data = animation.encode(clip, (40, 40))
    frames = []
    at = 12
    while at < len(data):
        kind, size = data[at : at + 4], int.from_bytes(data[at + 4 : at + 8], "little")
        if kind == b"ANMF":
            head = data[at + 8 : at + 24]
            x, y = (int.from_bytes(head[i : i + 3], "little") for i in (0, 3))
            w, h = (int.from_bytes(head[i : i + 3], "little") + 1 for i in (6, 9))
            frames.append((x, y, w, h, bool(head[15] & 2)))  # 2: drawn without blending
        at += 8 + size + size % 2
    assert len(frames) == len(clip.frames)  # the first is drawn on nothing
    assert frames[1:] == [(0, 0, 40, 40, True)] * (len(frames) - 1)


def test_inline_sequence():
    sequence = images.inline(b"abc", 7, 3)
    assert sequence.startswith("\x1b]1337;File=inline=1;size=3;width=7;height=3;")
    assert "doNotMoveCursor=1" in sequence and sequence.endswith(
        base64.b64encode(b"abc").decode() + "\x07"
    )


# -- the cache ----------------------------------------------------------------


def test_cache_keeps_files(tmp_path):
    cache = FileCache(tmp_path / "cache")
    assert cache.get("clip-1") is None
    cache.put("clip-1", b"data")
    assert cache.get("clip-1") == b"data"
    assert not list((tmp_path / "cache").glob("*.part"))


@pytest.mark.parametrize("name", ["../x", "clip-1/../../x", "Clip-1", "clip", "c-1-2-3-4", ""])
def test_cache_names_are_checked(tmp_path, name):
    with pytest.raises(ValueError):
        FileCache(tmp_path).get(name)


def test_cache_drops_the_least_recently_used(tmp_path):
    folder = tmp_path / "cache"
    cache = FileCache(folder, most=300)  # pruned down to 225
    for i in range(5):
        cache.put(f"clip-{i}", b"x" * 100)
        os.utime(folder / f"clip-{i}", (1000 + i, 1000 + i))
    os.utime(folder / "clip-0", (2000, 2000))  # used lately
    cache.prune()
    assert sorted(p.name for p in folder.iterdir()) == ["clip-0", "clip-4"]


# -- the gallery --------------------------------------------------------------


class Pictures:
    """A gallery with its background work run to the end on request."""

    def __init__(self, backend=None, graphics=ITERM, animate=True, cache=None):
        self.backend = backend or FakeBackend()
        self.tasks = []
        self.arrived = []
        self.gallery = Gallery(
            self.backend, graphics, lambda work: self.tasks.append(asyncio.ensure_future(work)),
            lambda: None, animate=animate, cache=cache,
        )  # fmt: skip
        self.gallery.watch(self.arrived.append)

    async def done(self):
        while self.tasks:
            await self.tasks.pop(0)

    async def played(self, media, box, first=0, last=None):
        """What `picture` gives once what it started in the background is done."""
        last = box.rows if last is None else last
        image = self.gallery.sharp(media)
        await self.gallery.picture(media, image, box, None, first, last)
        await self.done()
        return await self.gallery.picture(media, image, box, None, first, last)

    def calls(self, name):
        return [argument for found, argument in self.backend.calls if found == name]


def payload(sequence):
    return base64.b64decode(sequence.split(":", 1)[1].rstrip(""))


async def test_animations_are_fetched_after_still_pictures():
    p = Pictures()
    p.gallery.want_files([GIF, LOTTIE, sample.FACES[0]])
    await p.done()
    assert p.backend.calls.index(("file_picture", f"{LOTTIE.id}:360")) < p.backend.calls.index(
        ("file_animation", str(GIF.id))
    )
    assert p.calls("file_animation") == [str(GIF.id), str(LOTTIE.id)]  # not the still sticker
    assert p.gallery.moving(GIF) and p.gallery.moving(LOTTIE)
    assert not p.gallery.moving(sample.FACES[0])
    assert GIF.id in p.arrived


async def test_whole_pictures_move_and_cut_ones_do_not():
    p = Pictures()
    p.gallery.want_files([LOTTIE])
    await p.done()
    box = Box(6, 3)
    whole = await p.played(LOTTIE, box)
    assert frames_of(payload(whole)) > 1 and "width=6;height=3" in whole
    with Image.open(io.BytesIO(payload(whole))) as played:
        assert played.size == (60, 60)  # the cells' pixels
    assert p.gallery.playing(LOTTIE, box) and not p.gallery.playing(LOTTIE, Box(4, 2))
    cut = await p.played(LOTTIE, box, 1, 3)
    assert frames_of(payload(cut)) == 1


async def test_the_still_picture_comes_first_and_the_animation_follows():
    p = Pictures()
    p.gallery.want_files([GIF])
    await p.done()
    box = Box(8, 3)
    first = await p.gallery.picture(GIF, p.gallery.sharp(GIF), box, None, 0, 3)
    assert frames_of(payload(first)) == 1 and not p.gallery.playing(GIF, box)
    p.arrived.clear()
    await p.done()
    assert p.gallery.playing(GIF, box) and p.arrived == [GIF.id]  # to be drawn again


async def test_the_latest_asked_for_is_made_first(monkeypatch):
    p = Pictures()
    media = [*sample.GIFS[:4]]
    p.gallery.want_files(media)
    await p.done()
    made = []
    real = animation.decode
    monkeypatch.setattr(animation, "decode", lambda data, *a: made.append(data) or real(data, *a))
    monkeypatch.setattr(gallery, "ENCODERS", 1)
    for m in media:
        await p.gallery.picture(m, p.gallery.sharp(m), Box(8, 3), None, 0, 3)
    await p.done()
    order = [sample_files.animation_file(m) for m in (media[0], media[3], media[2], media[1])]
    assert made == order  # the first had started already


async def test_large_ones_are_written_smaller_for_the_terminal_to_scale():
    p = Pictures()
    p.gallery.want_files([GIF])
    await p.done()
    with Image.open(io.BytesIO(payload(await p.played(GIF, Box(100, 30))))) as played:
        assert max(played.size) == 480


@pytest.mark.parametrize(
    ("graphics", "animate"), [(ITERM, False), (Graphics(sixel=True, half=False), True)]
)
async def test_no_animations_when_turned_off_or_in_sixel_terminals(graphics, animate):
    p = Pictures(graphics=graphics, animate=animate)
    p.gallery.want_files([GIF])
    await p.done()
    assert p.calls("file_animation") == [] and not p.gallery.moving(GIF)


async def test_one_that_cannot_be_played_stays_still(monkeypatch):
    p = Pictures()
    p.gallery.want_files([GIF])
    await p.done()
    monkeypatch.setattr(animation, "decode", lambda *args: None)
    data = await p.played(GIF, Box(8, 3))
    assert not p.gallery.moving(GIF) and frames_of(payload(data)) == 1
    p.gallery.want_files([GIF])
    await p.done()
    assert p.calls("file_animation") == [str(GIF.id)]  # not asked again


async def test_own_stickers_and_gifs_are_kept_between_runs(tmp_path, monkeypatch):
    first = Pictures(cache=FileCache(tmp_path))
    first.gallery.want_files([GIF, LOTTIE])
    await first.done()
    await first.played(GIF, Box(8, 3))
    again = Pictures(cache=FileCache(tmp_path))
    again.gallery.want_files([GIF, LOTTIE])
    await again.done()
    assert again.calls("file_picture") == again.calls("file_animation") == []
    assert again.gallery.moving(GIF) and again.gallery.sharp(LOTTIE)
    monkeypatch.setattr(animation, "decode", lambda *args: None)  # made already
    assert frames_of(payload(await again.played(GIF, Box(8, 3)))) > 1


async def test_pictures_in_messages_are_not_cached(tmp_path):
    p = Pictures(cache=FileCache(tmp_path / "cache"))
    found = p.backend.messages[sample.PHOTOS]
    message = next(m for m in found if m.media and m.media.kind == "gif")
    p.gallery.want([message])
    await p.done()
    await p.played(message.media, Box(8, 3))
    assert p.gallery.playing(message.media, Box(8, 3)) and not (tmp_path / "cache").exists()


async def test_nothing_is_drawn_under_one_that_plays():
    p = Pictures()
    p.gallery.want_files([VIDEO])
    await p.done()
    box = Box(4, 2)
    assert p.gallery.blocks(VIDEO, box, None) != [[Segment("    ")]] * 2  # not yet
    await p.played(VIDEO, box)
    assert p.gallery.blocks(VIDEO, box, None) == [[Segment("    ")]] * 2


def test_one_that_does_not_move_is_not_written():
    """All frames the same come out as a plain WebP, which WezTerm cannot read."""
    frame = Image.new("RGB", (20, 10), (200, 30, 30))
    clip = animation.Clip((frame,) * 5, (100,) * 5)
    assert animation.encode(clip, (20, 10)) is None


async def test_a_still_one_stays_a_still_picture(monkeypatch):
    p = Pictures()
    p.gallery.want_files([GIF])
    await p.done()
    frame = Image.new("RGB", (20, 10))
    monkeypatch.setattr(animation, "decode", lambda *a: animation.Clip((frame,) * 3, (100,) * 3))
    data = await p.played(GIF, Box(8, 3))
    assert frames_of(payload(data)) == 1 and not p.gallery.playing(GIF, Box(8, 3))
