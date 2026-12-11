"""The custom reply keyboard above the compose box in bot chats."""

from rich.style import Style
from rich.text import Text
from textual import events
from textual.message import Message as UiMessage
from textual.widgets import Static

from peyk.models import Message
from peyk.ui.widgets.strips import FadesEmoji, TextOptions


class BotKeyboard(FadesEmoji, Static):
    DEFAULT_CSS = """
    BotKeyboard {
        display: none;
        height: auto;
        max-height: 25%;
        overflow-y: auto;
        padding: 0 1;
        color: $accent;
    }
    """

    class Chosen(UiMessage):
        def __init__(self, source: Message, position: tuple[int, int] | None) -> None:
            super().__init__()
            self.source = source
            self.position = position

    def __init__(self, options: TextOptions) -> None:
        super().__init__(markup=False)
        self._options = options
        self.source: Message | None = None
        self.collapsed = False

    def show(self, source: Message | None, collapsed: bool = False) -> None:
        if source and self.source:
            if (
                source.chat_id == self.source.chat_id
                and source.id == self.source.id
                and source.reply_keyboard == self.source.reply_keyboard
                and collapsed == self.collapsed
            ):
                return
        elif source is self.source:
            return
        self.source, self.collapsed = source, collapsed
        self.display = source is not None
        self.scroll_home(animate=False)
        self._draw()

    def on_resize(self) -> None:
        self._draw()

    def _draw(self) -> None:
        if self.source is None or self.source.reply_keyboard is None:
            self.update("")
            return
        if self.collapsed:
            self.update(Text("[Bot keyboard]", Style(reverse=True, meta={"bot_keyboard": True})))
            return
        text = Text()
        width = max(3, self.content_size.width)
        for row_index, row in enumerate(self.source.reply_keyboard.rows):
            if row_index:
                text.append("\n")
            used = 0
            for col_index, button in enumerate(row):
                label, cells = self._options.fit(button.text, width - 2)
                cells += 2
                if used:
                    separator = " " if used + cells + 1 <= width else "\n"
                    text.append(separator)
                    used = used + 1 if separator == " " else 0
                style = Style(reverse=True, meta={"bot_key": (row_index, col_index)})
                text.append(f"[{label}]", style)
                used += cells
        self.update(text)

    def on_click(self, event: events.Click) -> None:
        meta = event.style.meta
        if event.button == 1 and self.source is not None and (
            "bot_key" in meta or "bot_keyboard" in meta
        ):
            event.stop()
            self.post_message(self.Chosen(self.source, meta.get("bot_key")))
