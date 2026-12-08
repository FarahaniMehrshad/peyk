"""Shared media in the open chat: photos, videos, voice, music, files and links."""

from __future__ import annotations

from collections.abc import Callable, MutableMapping
from functools import partial

from rich.style import Style
from textual import events, on
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.geometry import Region
from textual.message import Message as UiMessage
from textual.screen import ModalScreen
from textual.strip import Strip
from textual.timer import Timer
from textual.widget import Widget
from textual.widgets import Static

from peyk.backend.base import Backend, BackendError
from peyk.images import Backdrop, Box
from peyk.keys import hints
from peyk.models import Chat, Message
from peyk.text import format as fmt
from peyk.ui.gallery import Gallery
from peyk.ui.keymap import action_for, pressed
from peyk.ui.screens.viewer import ViewerScreen
from peyk.ui.widgets.hints import Hints
from peyk.ui.widgets.results import Entry, ResultList
from peyk.ui.widgets.sixels import Covering, SixelLayer, Spot
from peyk.ui.widgets.strips import Row, TextOptions, backdrop

TABS = ("photos", "videos", "voice", "music", "files", "links")
TAB_LABELS = {
    "photos": "Photos",
    "videos": "Videos",
    "voice": "Voice",
    "music": "Music",
    "files": "Files",
    "links": "Links",
}
GRID_TABS = frozenset({"photos", "videos"})
EMPTY = {
    "photos": "No photos in this chat.",
    "videos": "No videos in this chat.",
    "voice": "No voice messages in this chat.",
    "music": "No music in this chat.",
    "files": "No files in this chat.",
    "links": "No links in this chat.",
}
CELL = (16, 6)
PAGE = 50
LOOK = 0.05


def link_label(message: Message) -> str:
    """The first URL in the message, or its text."""
    for span in message.spans:
        if span.kind == "link":
            return span.url or message.text[span.start : span.end] or "Link"
    return message.text.strip() or "Link"


class MediaGrid(Widget):
    """Thumbnails of photo or video messages."""

    COMPONENT_CLASSES = {"grid--selected", "grid--label"}
    DEFAULT_CSS = """
    MediaGrid {
        height: 1fr;
        width: 1fr;
    }
    MediaGrid > .grid--selected { color: $on-primary; background: $primary; }
    MediaGrid > .grid--label { color: $text-muted; }
    """

    class Moved(UiMessage):
        pass

    class Chosen(UiMessage):
        pass

    class NearEnd(UiMessage):
        pass

    def __init__(self, gallery: Gallery, options: TextOptions) -> None:
        super().__init__()
        self._gallery = gallery
        self._options = options
        self.messages: list[Message] = []
        self.index = 0
        self._first = 0
        self._layer = SixelLayer(self, self._spots)
        self._look_timer: Timer | None = None

    def _set_dirty(self, *regions: Region) -> None:
        super()._set_dirty(*regions)
        self._layer.dirty(regions)

    def show(self, messages: list[Message]) -> None:
        self.messages, self.index, self._first = messages, 0, 0
        self.refresh()
        self.post_message(self.Moved())

    def extend(self, messages: list[Message]) -> None:
        if messages:
            self.messages.extend(messages)
            self.refresh()

    @property
    def selected(self) -> Message | None:
        return self.messages[self.index] if self.messages else None

    @property
    def _columns(self) -> int:
        return max(1, self.content_size.width // CELL[0])

    @property
    def _rows_shown(self) -> int:
        return max(1, self.content_size.height // CELL[1])

    def _keep_in_view(self) -> None:
        row, shown = self.index // self._columns, self._rows_shown
        rows = -(-len(self.messages) // self._columns) if self.messages else 1
        if row < self._first:
            self._first = row
        elif row >= self._first + shown:
            self._first = row - shown + 1
        self._first = max(0, min(self._first, max(0, rows - shown)))

    def move(self, step: int, rows: int = 0) -> None:
        if not self.messages:
            return
        columns, last = self._columns, len(self.messages) - 1
        target = self.index + step + rows * columns
        if rows and target > last and self.index // columns < last // columns:
            target = last
        elif rows and target < 0 and self.index >= columns:
            target = self.index % columns
        if 0 <= target <= last and target != self.index:
            self.index = target
            self._keep_in_view()
            self.refresh()
            self.post_message(self.Moved())
            if self.index >= len(self.messages) - self._columns:
                self.post_message(self.NearEnd())

    def page(self, direction: int) -> None:
        self.move(0, rows=direction * self._rows_shown)

    def _box(self, message: Message) -> Box | None:
        media = message.media
        if media is None:
            return None
        cols, rows = CELL
        return self._gallery.box(media, cols - 2, rows - 1)

    def _background(self, selected: bool) -> Backdrop:
        if not selected:
            return backdrop(self)
        colour = self.get_component_rich_style("grid--selected").bgcolor
        return tuple(colour.triplet) if colour and colour.triplet else None

    def render_line(self, y: int) -> Strip:
        row = Row(self.size.width, self.rich_style)
        cell_rows = CELL[1]
        shown, line = divmod(y, cell_rows)
        if shown < self._rows_shown:
            first = (self._first + shown) * self._columns
            for i in range(first, min(first + self._columns, len(self.messages))):
                self._cell_line(row, self.messages[i], i == self.index, line)
        return row.strip()

    def _cell_line(self, row: Row, message: Message, selected: bool, line: int) -> None:
        cols, rows = CELL
        lit = self.get_component_rich_style("grid--selected") if selected else Style()
        media = message.media
        box = self._box(message)
        if box is None or media is None:
            label = media.label if media and line == (rows - 1) // 2 else ""
            self._label(row, label, lit, selected)
            return
        if line == rows - 1:
            tag = media.kind if media.kind in ("video", "video_note", "gif") else ""
            self._label(row, tag, lit, selected)
            return
        top, left = (rows - 1 - box.rows) // 2, (cols - box.cols) // 2
        if not top <= line < top + box.rows:
            row.add(" " * cols, cols, lit)
            return
        blocks = self._gallery.blocks(media, box, self._background(selected))
        row.add(" " * left, left, lit)
        if blocks is None:
            row.add(" " * box.cols, box.cols, lit)
        else:
            for piece in blocks[line - top]:
                row.add(piece.text, piece.cell_length, lit + piece.style if piece.style else lit)
        right = cols - left - box.cols
        row.add(" " * right, right, lit)

    def _label(self, row: Row, text: str, lit: Style, selected: bool) -> None:
        cols = CELL[0]
        shown, cells = self._options.fit(text, cols - 2) if text else ("", 0)
        before = (cols - cells) // 2
        style = lit if selected else self.get_component_rich_style("grid--label")
        row.add(" " * before, before, lit).add(shown, cells, style)
        row.add(" " * (cols - before - cells), cols - before - cells, lit)

    def render_lines(self, crop) -> list[Strip]:
        strips = super().render_lines(crop)
        self._layer.painted()
        if self._look_timer:
            self._look_timer.stop()
        self._look_timer = self.set_timer(LOOK, self._look)
        return strips

    def _in_view(self) -> list[tuple[int, int, int]]:
        found = []
        for shown in range(self._rows_shown):
            for column in range(self._columns):
                i = (self._first + shown) * self._columns + column
                if i < len(self.messages):
                    found.append((i, column, shown))
        return found

    def _look(self) -> None:
        self._gallery.want([self.messages[i] for i, _, _ in self._in_view()])

    def _spots(self) -> list[Spot]:
        gallery = self._gallery
        if not gallery.graphics.sharp:
            return []
        cols, rows = CELL
        spots = []
        for i, column, shown in self._in_view():
            message = self.messages[i]
            media = message.media
            if media is None:
                continue
            box, image = self._box(message), gallery.sharp(media)
            if box is None or image is None:
                continue
            background = self._background(i == self.index)
            top, left = (rows - 1 - box.rows) // 2, (cols - box.cols) // 2
            x = self.content_region.x + column * cols + left
            y = self.content_region.y + shown * rows + top
            key = (media.id, image.size, box, background, gallery.playing(media, box))
            encode = partial(gallery.picture, media, image, box, background, 0, box.rows)
            spots.append(Spot(key, x, y, encode, box.cols, box.rows))
        return spots

    def on_resize(self) -> None:
        self._keep_in_view()

    def on_click(self, event: events.Click) -> None:
        cols, rows = CELL
        column, shown = event.x // cols, event.y // rows
        i = (self._first + shown) * self._columns + column
        if 0 <= column < self._columns and shown < self._rows_shown and i < len(self.messages):
            self.index = i
            self.refresh()
            self.post_message(self.Chosen())

    def on_mouse_scroll_down(self, event: events.MouseScrollDown) -> None:
        event.stop()
        self.move(0, rows=1)

    def on_mouse_scroll_up(self, event: events.MouseScrollUp) -> None:
        event.stop()
        self.move(0, rows=-1)


class MediaBrowser(Covering, ModalScreen[Message | None]):
    """Dismissed with a message to jump to, or None."""

    def __init__(
        self,
        backend: Backend,
        gallery: Gallery,
        options: TextOptions,
        chat: Chat,
        keys: dict[str, str],
        open_media: Callable[[Message], None],
        progress: MutableMapping[tuple[int, int], str] | None = None,
    ) -> None:
        super().__init__()
        self._backend = backend
        self._gallery = gallery
        self._options = options
        self._chat = chat
        self._keys = keys
        self._open_media = open_media
        self._progress = progress if progress is not None else {}
        self._tab = 0
        self._messages: list[Message] = []
        self._more = True
        self._loading = False
        self._note = "Loading..."

    def compose(self) -> ComposeResult:
        with Vertical(classes="frame"), Vertical(classes="finder"):
            yield Static("", markup=False, id="media-tabs")
            with Vertical(id="media-body"):
                yield MediaGrid(self._gallery, self._options)
                yield ResultList(self._options, id="media-list")
            yield Static("", markup=False, id="media-name")
            yield Hints("", markup=False, classes="finder-hints")

    def on_mount(self) -> None:
        title = self._chat.title.replace("[", r"\[")
        self.query_one(".finder").border_title = f"Shared media · {title}"
        self._show_tab()

    @property
    def kind(self) -> str:
        return TABS[self._tab]

    @property
    def grid(self) -> MediaGrid:
        return self.query_one(MediaGrid)

    @property
    def listing(self) -> ResultList:
        return self.query_one("#media-list", ResultList)

    def _is_grid(self) -> bool:
        return self.kind in GRID_TABS

    def _show_tab(self) -> None:
        parts = []
        for i, name in enumerate(TABS):
            label = TAB_LABELS[name]
            parts.append(f"[{label}]" if i == self._tab else label)
        self.query_one("#media-tabs", Static).update("  ".join(parts))
        grid, listing = self.grid, self.listing
        if self._is_grid():
            grid.display = True
            listing.display = False
        else:
            grid.display = False
            listing.display = True
        self._messages = []
        self._more = True
        self._note = "Loading..."
        self._describe()
        self._update_hints()
        if self._is_grid():
            grid.show([])
        else:
            listing.show([], self._note)
        self.run_worker(self._load(first=True), group="shared-media", exclusive=True)

    def _update_hints(self) -> None:
        shown = hints(
            self._keys,
            ("next_tab previous_tab", "kind"),
            ("open", "go to message"),
            ("open_media", "open"),
            ("preview", "picture"),
        )
        self.query_one(".finder-hints", Static).update(f"{shown}  Esc close")

    def progress_changed(self) -> None:
        """Download or playback progress updated under the modal."""
        if self.is_attached:
            self._describe()

    def _describe(self) -> None:
        message = self._selected()
        if message is None:
            text = self._note
        else:
            who = "You" if message.outgoing else message.sender
            place = f"{self._index() + 1} of {len(self._messages)}"
            label = message.media.label if message.media else link_label(message)
            progress = self._progress.get((message.chat_id, message.id), "")
            if progress:
                label = f"{label}  {progress}" if label else progress
            text = f"{label}  {place}  {who}  {fmt.list_date(message.date)}"
        self.query_one("#media-name", Static).update(text)

    def _selected(self) -> Message | None:
        if self._is_grid():
            return self.grid.selected
        entry = self.listing.chosen
        return entry.value if entry else None  # type: ignore[return-value]

    def _index(self) -> int:
        return self.grid.index if self._is_grid() else self.listing.index

    async def _load(self, first: bool = False) -> None:
        if self._loading or not self._more:
            return
        kind = self.kind
        grid = kind in GRID_TABS
        self._loading = True
        before = self._messages[-1].id if self._messages else 0
        try:
            page = await self._backend.shared_media(self._chat.id, kind, before, PAGE)
        except BackendError as error:
            if kind != self.kind or not self.is_attached:
                return
            self._more = False
            self._note = error.message
            if first and grid:
                self.grid.show([])
            elif first:
                self.listing.show([], error.message)
            else:
                self.listing.set_note(error.message)
            self._describe()
            return
        finally:
            self._loading = False
        if kind != self.kind or not self.is_attached:
            return
        if kind != "links":
            page = [m for m in page if m.media]
        self._more = len(page) >= PAGE
        self._messages.extend(page)
        self._note = EMPTY[kind] if not self._messages else ""
        if grid:
            if first:
                self.grid.show(page)
            else:
                self.grid.extend(page)
        elif first:
            self.listing.show(self._entries(page), self._note)
        else:
            self.listing.extend(self._entries(page))
        self._describe()

    def _entries(self, messages: list[Message]) -> list[Entry]:
        found = []
        for message in messages:
            who = "You" if message.outgoing else message.sender
            date = fmt.list_date(message.date)
            if self.kind == "links":
                title = link_label(message)
                detail = message.text if message.text != title else ""
                found.append(Entry(title, message, who, date, detail))
                continue
            media = message.media
            if media is None:
                continue
            found.append(Entry(media.label, message, who, date, message.text))
        return found

    def _switch(self, step: int) -> None:
        self._tab = (self._tab + step) % len(TABS)
        self._show_tab()

    def _choose(self) -> None:
        message = self._selected()
        if message is not None:
            self.dismiss(message)

    def _preview(self) -> None:
        shown = [m for m in self._messages if m.media and m.media.picture and m.media.id]
        selected = self._selected()
        if selected is None or selected not in shown:
            self._note = "There is no picture in this message."
            self._describe()
            return
        if not self._gallery.graphics.on:
            self._note = "Pictures are turned off in config.toml."
            self._describe()
            return
        self.app.push_screen(
            ViewerScreen(
                self._gallery, self._options, shown, shown.index(selected), self._keys
            ),
            lambda message: self._open_media(message) if message else None,
        )

    @on(MediaGrid.Moved)
    def _selection_changed(self) -> None:
        if self._selected() is not None:
            self._note = ""
        self._describe()

    @on(MediaGrid.Chosen)
    @on(ResultList.Chosen)
    def _item_chosen(self) -> None:
        self._choose()

    @on(MediaGrid.NearEnd)
    @on(ResultList.NearEnd)
    def _near_end(self) -> None:
        if self._more and not self._loading:
            self.run_worker(self._load(), group="shared-media", exclusive=True)

    def on_key(self, event: events.Key) -> None:
        key = pressed(event)
        event.stop()
        event.prevent_default()
        if key in ("escape", "q"):
            self.dismiss(None)
            return
        if key in ("enter", " "):
            self._choose()
            return
        if key == "tab":
            self._switch(1)
            return
        if key == "shift+tab":
            self._switch(-1)
            return
        match action_for(event, self._keys):
            case "next_tab":
                self._switch(1)
            case "previous_tab":
                self._switch(-1)
            case "shared_media" | "deselect":
                self.dismiss(None)
            case "open":
                self._choose()
            case "open_media":
                message = self._selected()
                if message is not None:
                    self._open_media(message)
                    self._describe()
            case "preview":
                self._preview()
            case "focus_list":
                if self._is_grid():
                    self.grid.move(-1)
            case "focus_chat":
                if self._is_grid():
                    self.grid.move(1)
            case "down":
                if self._is_grid():
                    self.grid.move(0, rows=1)
                else:
                    self.listing.move(1)
                    self._describe()
            case "up":
                if self._is_grid():
                    self.grid.move(0, rows=-1)
                else:
                    self.listing.move(-1)
                    self._describe()
            case "page_down":
                if self._is_grid():
                    self.grid.page(1)
                else:
                    self.listing.move(self.listing.page)
                    self._describe()
            case "page_up":
                if self._is_grid():
                    self.grid.page(-1)
                else:
                    self.listing.move(-self.listing.page)
                    self._describe()
