"""Questions. Anything but an explicit answer means no."""

from __future__ import annotations

from dataclasses import dataclass

from textual import events, on
from textual.app import ComposeResult
from textual.containers import Vertical, VerticalScroll
from textual.screen import ModalScreen

from peyk.ui.keymap import action_for, pressed
from peyk.ui.widgets.bidi_label import BidiLabel
from peyk.ui.widgets.edit_box import EditBox
from peyk.ui.widgets.hints import Hints
from peyk.ui.widgets.strips import TextOptions


@dataclass(frozen=True, slots=True)
class Answer:
    key: str
    label: str
    value: str


class ChoiceScreen(ModalScreen[str | None]):
    def __init__(
        self,
        question: str,
        answers: list[Answer],
        quote: str = "",
        options: TextOptions | None = None,
        stacked: bool = False,
        lines: tuple[str, ...] = (),
        keys: dict[str, str] | None = None,
        scroll: str = "",
    ) -> None:
        """`stacked`: one answer per line. `lines`: a list to read through before answering."""
        super().__init__()
        self._stacked = stacked
        self._question = question
        self._answers = answers
        self._quote = quote
        self._lines = lines
        self._keys = keys
        self._scroll = scroll
        self._options = options or TextOptions()
        if lines:
            self.add_class("listing")

    def compose(self) -> ComposeResult:
        hints = ""
        with Vertical(classes="frame small"), Vertical(classes="dialog"):
            yield BidiLabel(self._question)
            if self._quote:
                yield BidiLabel(
                    self._quote,
                    mode=self._options.mode,
                    lam_alef=self._options.lam_alef,
                    classes="quote",
                )
            if self._lines:
                with VerticalScroll(id="confirm-list", can_focus=False):
                    for line in self._lines:
                        yield BidiLabel(
                            line, mode=self._options.mode, lam_alef=self._options.lam_alef
                        )
            if self._stacked:
                for answer in self._answers:
                    yield BidiLabel(f"{answer.key}: {answer.label}", classes="answer")
            else:
                hints = "    ".join(f"{a.key}: {a.label}" for a in self._answers) + "    "
            tail = f"    {self._scroll}" if self._scroll else ""
            yield Hints(f"{hints}n or Esc: cancel{tail}", markup=False, classes="hints")

    def on_key(self, event: events.Key) -> None:
        if self._moved(event):
            return
        key = pressed(event)
        answer = next((a for a in self._answers if a.key == key.lower()), None)
        if answer:
            event.stop()
            self.answered(answer.value)
        elif key in ("n", "N", "q", "escape"):
            event.stop()
            self.answered(None)

    def _moved(self, event: events.Key) -> bool:
        if not self._lines or self._keys is None:
            return False
        page = self.query_one("#confirm-list", VerticalScroll)
        match action_for(event, self._keys):
            case "down":
                page.scroll_relative(y=1, animate=False)
            case "up":
                page.scroll_relative(y=-1, animate=False)
            case "page_down":
                page.scroll_relative(y=10, animate=False)
            case "page_up":
                page.scroll_relative(y=-10, animate=False)
            case "newest":
                page.scroll_end(animate=False)
            case _:
                return False
        event.stop()
        return True

    def answered(self, value: str | None) -> None:
        self.dismiss(value)


class ConfirmScreen(ChoiceScreen):
    """Dismissed with True or False."""

    def __init__(
        self,
        question: str,
        yes: str,
        quote: str = "",
        options: TextOptions | None = None,
        lines: tuple[str, ...] = (),
        keys: dict[str, str] | None = None,
        scroll: str = "",
    ) -> None:
        super().__init__(
            question,
            [Answer("y", yes, "yes")],
            quote,
            options,
            lines=lines,
            keys=keys,
            scroll=scroll,
        )

    def answered(self, value: str | None) -> None:
        self.dismiss(value == "yes")  # type: ignore[arg-type]


class YearsScreen(ModalScreen[int | None]):
    """A whole number of years, or nothing if cancelled."""

    def __init__(self, options: TextOptions) -> None:
        super().__init__()
        self._options = options

    def compose(self) -> ComposeResult:
        with Vertical(classes="frame small"), Vertical(classes="dialog"):
            yield BidiLabel("How many years?", id="years-question")
            yield EditBox(self._options, id="years", maps=False)
            yield Hints("Enter: ok    Esc: cancel", markup=False, classes="hints")

    def on_mount(self) -> None:
        self.query_one(EditBox).focus()

    @on(EditBox.Submitted)
    def _done(self) -> None:
        text = self.query_one(EditBox).text.strip()
        if text.isdigit() and int(text) >= 1:
            self.dismiss(int(text))
            return
        self.query_one("#years-question", BidiLabel).update("Give a whole number of years.")

    @on(EditBox.Left)
    def _left(self) -> None:
        self.dismiss(None)
