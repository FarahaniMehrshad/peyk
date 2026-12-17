"""Profiles for a chat or a message sender."""

import re
from functools import partial

from rich.text import Text
from textual import events
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Static

from peyk import images
from peyk.backend.base import Backend, BackendError
from peyk.keys import hints
from peyk.models import Kind, Profile
from peyk.platform import clipboard, opener
from peyk.ui.gallery import Gallery
from peyk.ui.keymap import action_for, pressed
from peyk.ui.widgets.bidi_label import BidiLabel
from peyk.ui.widgets.hints import Hints
from peyk.ui.widgets.sixels import SixelLayer, Spot
from peyk.ui.widgets.strips import TextOptions


def profile_links(profile: Profile) -> list[str]:
    urls = [f"https://t.me/{name}" for name in profile.usernames]
    pattern = r"\b(?:https?://|t\.me/)\S+|(?<!\w)@[a-z][a-z0-9_]{2,31}\b"
    for match in re.finditer(pattern, profile.about, re.I | re.ASCII):
        url = match.group().rstrip(".,!?:;)]}،。")
        if url.startswith("@"):
            url = "https://t.me/" + url[1:]
        elif "://" not in url:
            url = "https://" + url
        if opener.is_web_link(url) and url not in urls:
            urls.append(url)
    return urls


class ProfileAvatar(Static):
    box = images.Box(20, 10)

    def __init__(self, gallery: Gallery, peer_id: int) -> None:
        super().__init__(id="profile-avatar")
        self.gallery = gallery
        self.peer_id = peer_id
        self._layer = SixelLayer(self, self._spots)
        self.display = False

    def on_mount(self) -> None:
        self._unwatch = self.gallery.watch(self._arrived)
        if self.gallery.graphics.on:
            self._arrived(self.peer_id)
            self.gallery.want_avatars([self.peer_id])

    def on_unmount(self) -> None:
        self._unwatch()

    def _arrived(self, peer_id: int) -> None:
        if peer_id != self.peer_id:
            return
        rows = self.gallery.avatar_blocks(peer_id, self.box, None)
        if not rows:
            return
        picture = Text(no_wrap=True)
        for i, row in enumerate(rows):
            if i:
                picture.append("\n")
            for segment in row:
                picture.append(segment.text, segment.style)
        self.update(picture)
        self.display = True

    def render_lines(self, crop):
        lines = super().render_lines(crop)
        if self.gallery.graphics.sharp:
            self._layer.painted()
        return lines

    def _spots(self) -> list[Spot]:
        image = self.gallery.avatar(self.peer_id)
        region = self.content_region
        page = self.screen.query_one(VerticalScroll)
        if image is None or not page.content_region.contains_region(region):
            return []
        encode = partial(
            self.gallery.avatar_picture, self.peer_id, image, self.box, None, 0, self.box.rows
        )
        return [Spot(self.peer_id, region.x, region.y, encode)]


class ProfileScreen(ModalScreen[str | None]):
    def __init__(
        self,
        backend: Backend,
        peer_id: int,
        title: str,
        options: TextOptions,
        keys: dict[str, str],
        gallery: Gallery,
    ) -> None:
        super().__init__()
        self._backend = backend
        self._peer_id = peer_id
        self._title = title
        self._options = options
        self._keys = keys
        self._gallery = gallery
        self._links: list[str] = []
        self._handle = ""

    def compose(self) -> ComposeResult:
        with Vertical(classes="frame"), Vertical(classes="finder"):
            with VerticalScroll():
                with Horizontal(id="profile-header"):
                    yield ProfileAvatar(self._gallery, self._peer_id)
                    with Vertical(id="profile-details"):
                        yield BidiLabel(
                            self._title,
                            id="profile-name",
                            mode=self._options.mode,
                            lam_alef=self._options.lam_alef,
                        )
                        yield BidiLabel("Loading...", id="profile-info")
                yield BidiLabel(
                    mode=self._options.mode, lam_alef=self._options.lam_alef, id="profile-about"
                )
            yield Hints(self._footer(), classes="finder-hints")

    def _footer(self) -> str:
        actions = [("down up", "scroll")]
        if self._handle:
            actions.append(("copy", "copy @username"))
        return f"{hints(self._keys, *actions)}  Esc close"

    def on_mount(self) -> None:
        self.query_one(".finder").border_title = "Profile"
        self.run_worker(self._load())

    async def _load(self) -> None:
        info = self.query_one("#profile-info", BidiLabel)
        try:
            profile = await self._backend.profile(self._peer_id)
        except BackendError as error:
            info.update(error.message)
            return
        self.query_one("#profile-name", BidiLabel).update(profile.name or self._title)
        kind = "Your account" if profile.kind is Kind.SAVED else profile.kind.value.title()
        details = [f"@{name}" for name in profile.usernames]
        if details:
            self._handle = details[0]
            self.query_one(Hints).update(self._footer())
        else:
            details.append("No public username")
        details.append(kind + (" · Verified" if profile.verified else ""))
        if profile.members is not None:
            noun = "subscribers" if profile.kind is Kind.CHANNEL else "members"
            details.append(f"{profile.members:,} {noun}")
        if profile.phone:
            details.append(f"+{profile.phone}")
        info.update("\n".join(details))
        self.query_one("#profile-about", BidiLabel).update(profile.about)
        self._links = profile_links(profile)
        page = self.query_one(VerticalScroll)
        if self._links:
            await page.mount(BidiLabel("\nLinks · click or press a number to open"))
        for i, url in enumerate(self._links, 1):
            await page.mount(BidiLabel(f"{i}  {url}", classes="profile-link", id=f"url-{i}"))

    def on_click(self, event: events.Click) -> None:
        widget = event.widget
        if widget and widget.has_class("profile-link"):
            self.dismiss(self._links[int(widget.id.removeprefix("url-")) - 1])

    def on_key(self, event: events.Key) -> None:
        key = pressed(event)
        action = action_for(event, self._keys)
        if key in ("escape", "q", "enter") or action in ("profile", "deselect"):
            self.dismiss(None)
        elif len(key) == 1 and key in "123456789" and int(key) <= len(self._links):
            self.dismiss(self._links[int(key) - 1])
        elif action == "copy" and self._handle:
            copied = clipboard.copy(self._handle)
            self.query_one(".finder").border_title = "Username copied" if copied else "Copy failed"
        elif action in ("up", "down", "page_up", "page_down"):
            step = 10 if action.startswith("page") else 1
            page = self.query_one(VerticalScroll)
            page.scroll_relative(y=-step if action.endswith("up") else step, animate=False)
        else:
            return
        event.stop()
        event.prevent_default()
