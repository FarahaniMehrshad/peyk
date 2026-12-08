"""GIFs and animated stickers, for terminals that play animations themselves (WezTerm).

Telegram sends GIFs as MP4, animated stickers as TGS (Lottie) and video stickers as WebM.
They are decoded into frames here, then written as animated WebP for the terminal to play.
Their bytes come from other people: decoding is guarded and bounded.
"""

from __future__ import annotations

import io
import json
import logging
import math
import zlib
from dataclasses import dataclass

from PIL import Image

from peyk.models import Media

log = logging.getLogger(__name__)
VIDEO = ("video/mp4", "video/webm")
LOTTIE = "application/x-tgsticker"
MAX_BYTES = 4_000_000  # larger files stay still pictures
MAX_FRAMES = 150
SHORTEST = 50  # milliseconds a frame is shown at least: 20 frames a second at most
MAX_JSON = 16_000_000  # a TGS unpacked; Telegram allows 64 KB packed


@dataclass(frozen=True, slots=True)
class Clip:
    frames: tuple[Image.Image, ...]  # RGBA or RGB, all the same size
    durations: tuple[int, ...]  # milliseconds each

    @property
    def clear(self) -> bool:
        """Some of it is transparent."""
        return any(f.mode == "RGBA" and f.getextrema()[3][0] < 255 for f in self.frames)


def animated(media: Media) -> bool:
    """A GIF or sticker that moves, small enough to fetch whole."""
    return (
        media.kind in ("gif", "sticker")
        and media.mime in (*VIDEO, LOTTIE)
        and 0 < media.size <= MAX_BYTES
    )


def decode(data: bytes, mime: str, side: int) -> Clip | None:
    """At most `side` pixels in both directions. None if it cannot be played."""
    try:
        if mime == LOTTIE:
            clip = _lottie(data, side)
        elif mime in VIDEO:
            clip = _video(data, side)
        else:
            return None
    except Exception as error:
        log.info("animation not readable: %s", type(error).__name__)
        return None
    return clip if clip and len(clip.frames) > 1 else None


def _video(data: bytes, side: int) -> Clip | None:
    import av

    frames: list[Image.Image] = []
    times: list[float] = []
    with av.open(io.BytesIO(data)) as container:
        stream = container.streams.video[0]
        width, height = stream.codec_context.width, stream.codec_context.height
        if width * height > 4096 * 4096 or width <= 0 or height <= 0:
            return None
        scale = min(side / width, side / height, 1.0)
        size = {"width": max(1, round(width * scale)), "height": max(1, round(height * scale))}
        # FFmpeg's own VP9 decoder leaves out the transparency of video stickers.
        alpha = stream.codec_context.name == "vp9"
        decoder = av.CodecContext.create("libvpx-vp9", "r") if alpha else stream.codec_context
        decoder.thread_type = "AUTO"
        step = 1 / 1000 * SHORTEST
        last = None
        for packet in container.demux(stream):
            for frame in decoder.decode(packet if packet.size else None):
                time = float(frame.time or 0.0)
                if last is not None and time - last < step:
                    continue
                last = time
                # Made smaller while converting: far quicker than after.
                picture = frame.to_ndarray(format="rgba" if alpha else "rgb24", **size)
                frames.append(Image.fromarray(picture, "RGBA" if alpha else "RGB"))
                times.append(time)
                if len(frames) >= MAX_FRAMES:
                    break
            if len(frames) >= MAX_FRAMES:
                break
        rate = stream.average_rate or stream.guessed_rate or 25
    if len(frames) < 2:
        return None
    ending = times[-1] + max(step, 1 / float(rate))
    durations = [round((b - a) * 1000) for a, b in zip(times, [*times[1:], ending], strict=True)]
    return Clip(tuple(frames), tuple(max(SHORTEST, d) for d in durations))


def _lottie(data: bytes, side: int) -> Clip | None:
    from rlottie_python import LottieAnimation

    unpacked = zlib.decompressobj(16 + zlib.MAX_WBITS)  # gzip
    text = unpacked.decompress(data, MAX_JSON)
    if unpacked.unconsumed_tail:
        return None
    document = json.loads(text)
    # Pictures in a sticker must be inside it; a path would be read from this computer.
    for asset in document.get("assets", ()):
        if isinstance(asset, dict) and not str(asset.get("p", "data:")).startswith("data:"):
            asset.pop("p", None)
            asset.pop("u", None)
    with LottieAnimation.from_data(json.dumps(document)) as lottie:
        total = lottie.lottie_animation_get_totalframe()
        rate = lottie.lottie_animation_get_framerate() or 30
        width, height = lottie.lottie_animation_get_size()
        if total < 2 or width <= 0 or height <= 0:
            return None
        scale = min(side / width, side / height, 1.0)
        size = (max(1, round(width * scale)), max(1, round(height * scale)))
        every = max(1, math.ceil(rate * SHORTEST / 1000))
        numbers = range(0, total, every)[:MAX_FRAMES]
        frames = tuple(
            lottie.render_pillow_frame(frame_num=n, width=size[0], height=size[1]).convert("RGBA")
            for n in numbers
        )
    duration = round(every * 1000 / rate)
    return Clip(frames, (max(SHORTEST, duration),) * len(frames))


def encode(clip: Clip, size: tuple[int, int]) -> bytes | None:
    """Animated WebP, for the terminal to play at `size` pixels. None if it does not move.

    Frames that are all the same come out as a plain WebP, which WezTerm cannot read: it
    showed black. Telegram sends some still pictures as GIFs.
    """
    bilinear = Image.Resampling.BILINEAR
    frames = [f if f.size == size else f.resize(size, bilinear) for f in clip.frames]
    if clip.clear:
        # Every frame whole: WezTerm draws a frame made of changes over the last one, so parts
        # that became clear would keep what was there.
        options = {"kmin": 1, "kmax": 1, "alpha_quality": 60}
    else:
        frames = [f.convert("RGB") for f in frames]
        options = {}
    out = io.BytesIO()
    frames[0].save(out, "WEBP", save_all=True, append_images=frames[1:], loop=0,
                   duration=list(clip.durations), quality=70, method=0, **options)  # fmt: skip
    data = out.getvalue()
    return data if moves(data) else None


def moves(webp: bytes) -> bool:
    """More than one frame, as `encode` writes them."""
    return webp.count(b"ANMF") > 1
