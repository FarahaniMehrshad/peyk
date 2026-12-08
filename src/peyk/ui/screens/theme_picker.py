"""Choosing a colour theme."""

from __future__ import annotations

from textual import events
from textual.app import ComposeResult
from textual.containers import Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Static

from peyk.ui.keymap import pressed
from peyk.ui.widgets.hints import Hints


class ThemePicker(ModalScreen[str | None]):
    """j/k move, Enter picks, digits jump, Esc cancels."""

    def __init__(self, names: list[str], current: str) -> None:
        super().__init__()
        self._names = names
        self._current = current
        self._index = names.index(current) if current in names else 0

    def compose(self) -> ComposeResult:
        with Vertical(classes="frame small"), Vertical(classes="dialog"):
            yield Static("Theme", markup=False, classes="title")
            # Not focused: j/k move the choice, and the list follows it.
            with VerticalScroll(id="theme-list", can_focus=False):
                for i, name in enumerate(self._names):
                    mark = "•" if name == self._current else " "
                    digit = str(i + 1) if i < 9 else ("0" if i == 9 else " ")
                    yield Static(
                        f" {digit} {mark} {name}",
                        markup=False,
                        classes="theme-row",
                        id=f"theme-{i}",
                    )
            yield Hints("j/k move  Enter choose  Esc cancel", markup=False, classes="hints")

    def on_mount(self) -> None:
        self._paint()

    def _paint(self) -> None:
        for i in range(len(self._names)):
            row = self.query_one(f"#theme-{i}", Static)
            row.set_class(i == self._index, "selected")
            if i == self._index:
                row.scroll_visible(animate=False)

    def _move(self, step: int) -> None:
        if not self._names:
            return
        self._index = max(0, min(len(self._names) - 1, self._index + step))
        self._paint()

    def on_key(self, event: events.Key) -> None:
        key = pressed(event)
        if key in ("j", "down"):
            event.stop()
            self._move(1)
        elif key in ("k", "up"):
            event.stop()
            self._move(-1)
        elif key in ("G", "end"):
            event.stop()
            self._index = max(0, len(self._names) - 1)
            self._paint()
        elif key in ("g", "home"):
            event.stop()
            self._index = 0
            self._paint()
        elif key in ("enter", "l"):
            event.stop()
            if self._names:
                self.dismiss(self._names[self._index])
        elif key in ("escape", "q", "h"):
            event.stop()
            self.dismiss(None)
        elif key.isdigit():
            event.stop()
            n = 9 if key == "0" else int(key) - 1
            if 0 <= n < len(self._names):
                self.dismiss(self._names[n])
