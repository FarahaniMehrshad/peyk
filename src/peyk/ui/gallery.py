"""The pictures of messages: fetched when they come into view, kept in memory only.

Stickers and GIFs of one's own collection are also kept on disk, in the cache. In a terminal
that plays animations, those that move are fetched whole after their still picture.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Coroutine
from functools import partial

from PIL import Image
from rich.segment import Segment

from peyk import animation, images
from peyk.backend.base import Backend, BackendError, ErrorKind
from peyk.cache import FileCache
from peyk.images import Backdrop, Box
from peyk.models import Media, Message
from peyk.platform.graphics import Graphics

log = logging.getLogger(__name__)
SIDE = 360  # pixels of pictures between messages
LARGE_SIDE = 1600
AVATAR_SIDE = 96
AT_ONCE = 6
MAX_KEPT = 200
MAX_SOURCES = 80  # animation files: more than a screen of stickers holds
MAX_PLAYING = 80  # animations ready for the terminal
MOVING_SIDE = 480  # pixels at most: the terminal scales it up
ENCODERS = 2  # animations made at once: each keeps a processor busy
MAX_QUEUED = 64  # waiting to be made, more than a screen holds; the latest asked for go first
MAX_LARGE = 6
MAX_DRAWN = 300
RETRY = 30  # seconds after network trouble
STICKER_ROWS = 6
AVATAR_BOX = Box(3, 2)  # thumb inside a taller result row (see ResultList)
AVATAR_ROW = 3  # avatar (2) + one blank line under it
AVATAR_TOP = 0  # thumb starts on the first line of the row

NOTHING, BLURRED, SHARP = range(3)
Fetch = Callable[[], Awaitable[bytes | None]]


class Gallery:
    def __init__(
        self,
        backend: Backend,
        graphics: Graphics,
        start: Callable[[Coroutine], object],
        changed: Callable[[], None],
        animate: bool = False,
        cache: FileCache | None = None,
    ) -> None:
        """`start` runs a coroutine in the background."""
        self._backend = backend
        self.graphics = graphics
        self.animate = animate and graphics.iterm
        self._cache = cache
        self._pruned = False
        self._start = start
        self._changed = changed
        self._sharp: OrderedDict[int, Image.Image] = OrderedDict()
        self._blurred: OrderedDict[int, Image.Image | None] = OrderedDict()
        self._large: OrderedDict[int, Image.Image] = OrderedDict()
        self._avatars: OrderedDict[int, Image.Image] = OrderedDict()
        self._not_before: dict[int, float] = {}
        self._avatar_not_before: dict[int, float] = {}
        self._avatar_revisions: dict[int, int] = {}
        # Pictures of stickers and GIFs go first: they are asked for by a popup on top.
        # Then the still pictures of messages, then the files of what moves.
        self._wanted: dict[str, list[tuple[Media, Fetch]]] = {
            "files": [], "messages": [], "file-clips": [], "message-clips": []
        }  # fmt: skip
        self._sources: OrderedDict[int, bytes] = OrderedDict()
        self._broken: set[int] = set()
        self._fetching_sources: set[int] = set()
        self._source_not_before: dict[int, float] = {}
        self._own: set[int] = set()  # from `want_files`: their animations are kept on disk
        self._playing: OrderedDict[tuple[int, Box], str] = OrderedDict()
        self._queued: OrderedDict[tuple[int, Box], Media] = OrderedDict()
        self._making: set[tuple[int, Box]] = set()
        self._encoders = 0
        self._wanted_avatars: list[tuple[int, Fetch]] = []
        self._fetching: set[int] = set()
        self._fetching_avatars: set[int] = set()
        self._workers = 0
        self._drawn: OrderedDict[tuple, object] = OrderedDict()
        self._watchers: list[Callable[[int], None]] = []

    def watch(self, changed: Callable[[int], None]) -> Callable[[], None]:
        """Called too when a picture arrives, with its media or peer id. Returns what stops it."""
        self._watchers.append(changed)
        return lambda: self._watchers.remove(changed)

    def _arrived(self, what: int) -> None:
        self._changed()
        for watcher in list(self._watchers):
            watcher(what)

    # -- what there is ------------------------------------------------------

    def box(self, media: Media, max_cols: int, max_rows: int) -> Box | None:
        """Known before the picture is there, so nothing moves when it arrives."""
        if not media.picture or not media.id:
            return None
        if media.kind == "sticker":
            max_rows = min(max_rows, STICKER_ROWS)
        cell = self.graphics.cell
        return images.fit(media.width, media.height, max_cols, max_rows, cell)

    def state(self, media: Media) -> int:
        if self.sharp(media):
            return SHARP
        return BLURRED if self._blur(media) else NOTHING

    def sharp(self, media: Media) -> Image.Image | None:
        return self._sharp.get(media.id)

    def best(self, media: Media) -> Image.Image | None:
        return self._large.get(media.id) or self._sharp.get(media.id) or self._blur(media)

    def _blur(self, media: Media) -> Image.Image | None:
        if not media.preview:
            return None
        if media.id not in self._blurred:
            _keep(self._blurred, media.id, images.decode(media.preview, 64), MAX_KEPT)
        return self._blurred[media.id]

    def avatar(self, peer_id: int) -> Image.Image | None:
        return self._avatars.get(peer_id)

    def moving(self, media: Media) -> bool:
        """Its animation is there: `picture` makes it ready to play."""
        return media.id in self._sources and media.id not in self._broken

    def playing(self, media: Media, box: Box) -> bool:
        """`picture` plays it at this size, when all of it is in view."""
        return (media.id, box) in self._playing

    # -- drawing ------------------------------------------------------------

    def blocks(
        self, media: Media, box: Box, background: Backdrop, large: bool = False
    ) -> list[list[Segment]] | None:
        image = self.best(media) if large else self.sharp(media) or self._blur(media)
        if image is None:
            return None
        if self.playing(media, box):
            # A still frame would show through where the moving picture is clear.
            return [[Segment(" " * box.cols)]] * box.rows
        key = ("blocks", media.id, image.size, box, background)
        if key not in self._drawn:
            # A sharp picture on top lets blocks show through where it is transparent.
            solid = self.graphics.sharp
            drawn = images.blocks(image, box, background, self.graphics.half, solid)
            _keep(self._drawn, key, drawn, MAX_DRAWN)
        return self._drawn[key]  # type: ignore[return-value]

    def avatar_blocks(
        self, peer_id: int, box: Box, background: Backdrop
    ) -> list[list[Segment]] | None:
        image = self._avatars.get(peer_id)
        if image is None:
            return None
        key = ("avatar-blocks", peer_id, self._avatar_revisions.get(peer_id, 0), box, background)
        if key not in self._drawn:
            solid = self.graphics.sharp
            drawn = images.blocks(image, box, background, self.graphics.half, solid)
            _keep(self._drawn, key, drawn, MAX_DRAWN)
        return self._drawn[key]  # type: ignore[return-value]

    async def picture(
        self,
        media: Media,
        image: Image.Image,
        box: Box,
        background: Backdrop,
        first: int,
        last: int,
    ) -> str:
        """Sixel or iTerm2 image, encoded outside the event loop: large ones take a while.

        An animation when it is ready and the whole picture is in view. Until then the still
        picture, while the animation is made in the background (`playing` says when).
        """
        if (first, last) == (0, box.rows) and self.moving(media):
            key = (media.id, box)
            if key in self._playing:
                self._playing.move_to_end(key)
                return self._playing[key]
            self._queue(media, box)
        return await self._encoded(("picture", media.id), image, box, background, first, last)

    def _queue(self, media: Media, box: Box) -> None:
        key = (media.id, box)
        if key in self._making:
            return
        self._queued[key] = media
        self._queued.move_to_end(key)
        while len(self._queued) > MAX_QUEUED:  # no longer in view, most likely
            self._queued.popitem(last=False)
        if self._encoders < ENCODERS:
            self._encoders += 1
            self._start(self._make_queued())

    async def _make_queued(self) -> None:
        try:
            while self._queued:
                key, media = self._queued.popitem()
                if key in self._playing or not self.moving(media):
                    continue
                self._making.add(key)
                try:
                    data = await self._make(media, key[1])
                finally:
                    self._making.discard(key)
                if data is None:
                    self._broken.add(media.id)
                    self._sources.pop(media.id, None)
                else:
                    _keep(self._playing, key, data, MAX_PLAYING)
                self._arrived(media.id)
        finally:
            self._encoders -= 1

    async def _make(self, media: Media, box: Box) -> str | None:
        source = self._sources[media.id]
        width, height = box.cols * self.graphics.cell[0], box.rows * self.graphics.cell[1]
        scale = min(1.0, MOVING_SIDE / max(width, height))
        size = (max(1, round(width * scale)), max(1, round(height * scale)))
        cache = self._cache if media.id in self._own else None
        name = _name("play", media.id, *size)

        def make() -> str | None:
            data = cache.get(name) if cache else None
            if data is not None and not animation.moves(data):  # kept by an older Peyk
                data = None
            if data is None:
                clip = animation.decode(source, media.mime, max(size))
                if clip is None:
                    return None
                data = animation.encode(clip, size)
                if data is None:
                    return None
                if cache:
                    cache.put(name, data)
            return images.inline(data, box.cols, box.rows)

        return await asyncio.to_thread(make)

    async def avatar_picture(
        self,
        peer_id: int,
        image: Image.Image,
        box: Box,
        background: Backdrop,
        first: int,
        last: int,
    ) -> str:
        key = ("avatar", peer_id, self._avatar_revisions.get(peer_id, 0))
        return await self._encoded(key, image, box, background, first, last)

    async def _encoded(
        self, what: tuple, image: Image.Image, box: Box, background: Backdrop, first: int, last: int
    ) -> str:
        key = (*what, image.size, box, background, first, last)
        if key not in self._drawn:
            if self.graphics.iterm:
                data = await asyncio.to_thread(images.iterm, image, box, background, first, last)
            else:
                data = await asyncio.to_thread(
                    images.sixel, image, box, self.graphics.cell, background, first, last
                )
            _keep(self._drawn, key, data, MAX_DRAWN)
        return self._drawn[key]  # type: ignore[return-value]

    # -- fetching -----------------------------------------------------------

    def want(self, messages: list[Message]) -> None:
        """These are on screen. What was wanted before no longer is."""
        backend = self._backend
        found = [
            (m.media, partial(backend.picture, m.chat_id, m.id, SIDE)) for m in messages if m.media
        ]
        clips = [
            (m.media, partial(backend.animation, m.chat_id, m.id)) for m in messages if m.media
        ]
        self._want("messages", found, clips)

    def want_files(self, files: list[Media]) -> None:
        """Stickers and GIFs of our own; the same as `want`, for messages."""
        if self._cache and not self._pruned:
            self._pruned = True
            self._start(asyncio.to_thread(self._cache.prune))
        backend = self._backend
        self._own.update(f.id for f in files)

        def cached(name: str, fetch: Fetch) -> Fetch:
            return partial(self._cached, name, fetch)

        found = [
            (f, cached(_name("still", f.id, SIDE), partial(backend.file_picture, f.id, SIDE)))
            for f in files
        ]
        clips = [
            (f, cached(_name("clip", f.id), partial(backend.file_animation, f.id))) for f in files
        ]
        self._want("files", found, clips)

    async def _cached(self, name: str, fetch: Fetch) -> bytes | None:
        if self._cache and (data := await asyncio.to_thread(self._cache.get, name)):
            return data
        data = await fetch()
        if data and self._cache:
            await asyncio.to_thread(self._cache.put, name, data)
        return data

    def want_avatars(self, peer_ids: list[int]) -> None:
        """Profile pictures for peers currently on screen."""
        now = time.monotonic()
        backend = self._backend
        self._wanted_avatars = [
            (peer_id, partial(backend.profile_picture, peer_id, AVATAR_SIDE))
            for peer_id in peer_ids
            if peer_id
            and peer_id not in self._avatars
            and peer_id not in self._fetching_avatars
            and self._avatar_not_before.get(peer_id, 0) <= now
        ]
        self._kick()

    def invalidate_avatar(self, peer_id: int) -> None:
        self._avatar_revisions[peer_id] = self._avatar_revisions.get(peer_id, 0) + 1
        self._avatars.pop(peer_id, None)
        self._avatar_not_before.pop(peer_id, None)

    def _want(
        self, kind: str, found: list[tuple[Media, Fetch]], clips: list[tuple[Media, Fetch]]
    ) -> None:
        now = time.monotonic()
        self._wanted[kind] = [
            (media, fetch)
            for media, fetch in found
            if media.picture
            and media.id
            and media.id not in self._sharp
            and media.id not in self._fetching
            and self._not_before.get(media.id, 0) <= now
        ]
        self._wanted[kind.removesuffix("s") + "-clips"] = [
            (media, fetch)
            for media, fetch in clips
            if self.animate
            and media.id
            and animation.animated(media)
            and media.id not in self._sources
            and media.id not in self._broken
            and media.id not in self._fetching_sources
            and self._source_not_before.get(media.id, 0) <= now
        ]
        self._kick()

    def _kick(self) -> None:
        waiting = sum(len(some) for some in self._wanted.values()) + len(self._wanted_avatars)
        for _ in range(min(AT_ONCE - self._workers, waiting)):
            self._workers += 1
            self._start(self._fetch_wanted())

    def try_again(self) -> None:
        """The connection is back."""
        self._not_before.clear()
        self._avatar_not_before.clear()
        self._source_not_before.clear()

    async def _fetch_wanted(self) -> None:
        try:
            while True:
                if some := self._wanted["files"]:
                    await self._fetch(*some.pop(0))
                elif some := self._wanted["messages"]:
                    await self._fetch(*some.pop(0))
                elif some := self._wanted_avatars:
                    await self._fetch_avatar(*some.pop(0))
                elif some := self._wanted["file-clips"] or self._wanted["message-clips"]:
                    await self._fetch_source(*some.pop(0))
                else:
                    break
        finally:
            self._workers -= 1

    async def _fetch(self, media: Media, fetch: Fetch) -> None:
        if media.id in self._sharp or media.id in self._fetching:
            return
        self._fetching.add(media.id)
        try:
            data = await fetch()
            image = await asyncio.to_thread(images.decode, data, SIDE * 2) if data else None
        except BackendError as error:
            log.info("picture not loaded: %s", error.kind.name)
            wait = error.retry_after or RETRY
            lasting = error.kind not in (ErrorKind.NETWORK, ErrorKind.FLOOD)
            self._not_before[media.id] = float("inf") if lasting else time.monotonic() + wait
            return
        finally:
            self._fetching.discard(media.id)
        if image is None:
            self._not_before[media.id] = float("inf")
            return
        _keep(self._sharp, media.id, image, MAX_KEPT)
        self._arrived(media.id)

    async def _fetch_source(self, media: Media, fetch: Fetch) -> None:
        if media.id in self._sources or media.id in self._fetching_sources:
            return
        self._fetching_sources.add(media.id)
        try:
            data = await fetch()
        except BackendError as error:
            log.info("animation not loaded: %s", error.kind.name)
            wait = error.retry_after or RETRY
            lasting = error.kind not in (ErrorKind.NETWORK, ErrorKind.FLOOD)
            self._source_not_before[media.id] = float("inf") if lasting else time.monotonic() + wait
            return
        finally:
            self._fetching_sources.discard(media.id)
        if not data:
            self._broken.add(media.id)
            return
        _keep(self._sources, media.id, data, MAX_SOURCES)
        self._arrived(media.id)

    async def _fetch_avatar(self, peer_id: int, fetch: Fetch) -> None:
        if peer_id in self._avatars or peer_id in self._fetching_avatars:
            return
        revision = self._avatar_revisions.get(peer_id, 0)
        self._fetching_avatars.add(peer_id)
        try:
            data = await fetch()
            image = await asyncio.to_thread(images.decode, data, AVATAR_SIDE * 2) if data else None
        except BackendError as error:
            if revision != self._avatar_revisions.get(peer_id, 0):
                return
            log.info("avatar not loaded: %s", error.kind.name)
            wait = error.retry_after or RETRY
            lasting = error.kind not in (ErrorKind.NETWORK, ErrorKind.FLOOD)
            self._avatar_not_before[peer_id] = float("inf") if lasting else time.monotonic() + wait
            return
        finally:
            self._fetching_avatars.discard(peer_id)
        if revision != self._avatar_revisions.get(peer_id, 0):
            return
        if image is None:
            self._avatar_not_before[peer_id] = float("inf")
            return
        _keep(self._avatars, peer_id, image, MAX_KEPT)
        self._arrived(peer_id)

    async def large(self, message: Message) -> Image.Image | None:
        """For the whole window. None if there is none; may raise."""
        media = message.media
        assert media
        if media.id not in self._large:
            data = await self._backend.picture(message.chat_id, message.id, LARGE_SIDE)
            image = await asyncio.to_thread(images.decode, data, LARGE_SIDE) if data else None
            if image is None:
                return None
            _keep(self._large, media.id, image, MAX_LARGE)
        return self._large[media.id]


def _name(kind: str, file_id: int, *sizes: int) -> str:
    """For the cache: ids are signed, names are not."""
    return "-".join((kind, str(file_id % 2**64), *map(str, sizes)))


def _keep[K, V](store: OrderedDict[K, V], key: K, value: V, most: int) -> None:
    store[key] = value
    while len(store) > most:
        store.popitem(last=False)
