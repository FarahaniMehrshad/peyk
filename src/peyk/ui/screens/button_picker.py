"""Choose any inline button on a message."""

from textual import events, on
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.screen import ModalScreen

from peyk.keys import hints
from peyk.models import Button
from peyk.ui.keymap import action_for, pressed
from peyk.ui.widgets.hints import Hints
from peyk.ui.widgets.results import Entry, ResultList
from peyk.ui.widgets.strips import TextOptions


class ButtonPicker(ModalScreen[tuple[int, int] | None]):
    def __init__(
        self, buttons: list[tuple[int, int, Button]], options: TextOptions, keys: dict[str, str]
    ) -> None:
        super().__init__()
        self._buttons = buttons
        self._options = options
        self._keys = keys

    def compose(self) -> ComposeResult:
        move = hints(self._keys, ("down up", "move"), ("page_down page_up", "page"))
        with Vertical(classes="frame"), Vertical(classes="finder"):
            yield ResultList(self._options)
            yield Hints(f"{move}  Enter choose  Esc cancel", markup=False, classes="finder-hints")

    @property
    def results(self) -> ResultList:
        return self.query_one(ResultList)

    def on_mount(self) -> None:
        self.query_one(".frame").styles.max_height = len(self._buttons) + 3
        self.query_one(".finder").border_title = "Which button?"
        self.results.show(
            [
                Entry(button.text, (row, col), right=str(i + 1) if i < 9 else "")
                for i, (row, col, button) in enumerate(self._buttons)
            ]
        )

    def _choose(self, index: int) -> None:
        row, col, _ = self._buttons[index]
        self.dismiss((row, col))

    @on(ResultList.Chosen)
    def _choose_current(self) -> None:
        self._choose(self.results.index)

    def on_key(self, event: events.Key) -> None:
        key = pressed(event)
        action = action_for(event, self._keys)
        results = self.results
        if key in ("escape", "n", "N", "q"):
            self.dismiss(None)
        elif key == "enter":
            self._choose_current()
        elif len(key) == 1 and key in "123456789" and int(key) <= len(self._buttons):
            self._choose(int(key) - 1)
        elif key == "home":
            results.move(-results.index)
        elif key == "end":
            results.move(len(self._buttons) - 1 - results.index)
        else:
            step = {"down": 1, "up": -1, "page_down": results.page, "page_up": -results.page}
            if action not in step:
                return
            results.move(step[action])
        event.stop()
        event.prevent_default()
