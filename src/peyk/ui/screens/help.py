"""All keys, on one page."""

from __future__ import annotations

from textual import events
from textual.app import ComposeResult
from textual.containers import Vertical, VerticalScroll
from textual.content import Content
from textual.screen import ModalScreen
from textual.widgets import Static

from peyk.keys import hints, pretty
from peyk.ui.keymap import action_for, pressed
from peyk.ui.screens.command import COMMANDS
from peyk.ui.widgets.hints import Hints

# (key or keys bound to an action, or fixed text) and what it does. An action name
# in braces is replaced by the key it is bound to.
SECTIONS: tuple[tuple[str, tuple[tuple[str, str], ...]], ...] = (
    ("Moving", (
        ("{down} {up}", "move in the list, or select a message"),
        ("{page_down} {page_up}", "ten chats, or scroll ten lines"),
        ("{newest}", "last chat, or newest message"),
        ("{focus_list} {focus_chat}", "go to the list, or to the conversation"),
        ("{open}", "open the chat, or deselect the message"),
        ("0-9", "folder (in the list) or tab (in a conversation)"),
    )),
    ("Writing", (
        ("{write}", "write a message"),
        ("{reply}", "reply to the selected message, or comment on a channel post"),
        ("{edit}", "edit the selected message, or your last one"),
        ("{delete}", "delete the selected message"),
        ("{copy}", "copy the highlighted text or the selected message"),
        ("Mouse drag, Ctrl+C", "highlight and copy part of a message"),
        ("{react}", "react to the selected message, or take it back"),
        ("{buttons}", "choose a button on the selected message or the bot's reply keyboard"),
        ("{forward}", "forward the selected message"),
        ("{replied_to}", "go to the message the selected reply answers"),
        ("{comments}", "open comments on a channel post"),
        ("{back}", "back to where you were before going to a message"),
        ("{pinned}", "go to the pinned message; again for older ones"),
        ("{chat_menu}", "mute, archive, pin, mark, open settings or leave"),
        ("{profile}", "view the chat profile, or use :sender for a message author"),
        ("{deselect}", "stop writing, then cancel the reply or edit"),
    )),
    ("Files", (
        ("{open_media}", "open the file or link, play a voice message; again stops it"),
        ("{preview}", "show the picture"),
        ("{shared_media}", "shared media in this chat: photos, videos, voice, music, files, links"),
        ("{attach}", "send a file or photo"),
        ("{stickers} {gifs}", "send a sticker, a GIF"),
        ("{voice}", "record a voice message; Enter sends it, Esc throws it away"),
    )),
    ("While writing", (
        ("Enter", "send"),
        ("Ctrl+V", "paste a picture from the clipboard, or text"),
        ("Ctrl+Enter, Ctrl+J", "new line"),
        ("Ctrl+Left, Ctrl+Right", "one word"),
        ("Ctrl+W", "delete a word"),
        ("Ctrl+U, Ctrl+K", "delete to the start, to the end of the line"),
        ("Ctrl+Z, Ctrl+Y", "undo, redo"),
        ("**bold** __italic__ ~~strike~~", ""),
        ("`code` ```block``` ||spoiler||", ""),
        ("[text](https://...)", "link"),
    )),
    ("Finding", (
        ("{find_chat}", "chats and contacts"),
        ("{find_message}", "messages"),
        ("{find_sender}", "people in this chat, and what they wrote"),
    )),
    ("Tabs and the rest", (
        ("{next_tab} {previous_tab}", "next, previous tab"),
        ("{close_tab} {close_others}", "close this tab, close the others"),
        ("{fullscreen}", "fullscreen"),
        ("{command}", "command bar"),
        ("{help}", "this page"),
        ("{logout} {quit}", "log out, quit"),
    )),
)  # fmt: skip


TITLE, KEYS = "bold $primary", "bold $accent"  # in the theme's colours


def help_text(keys: dict[str, str]) -> Content:
    parts: list[str | tuple[str, str]] = []
    for title, rows in SECTIONS:
        parts.append((f"{title}\n", TITLE))
        for shown, meaning in rows:
            for action, key in keys.items():
                shown = shown.replace("{" + action + "}", pretty(key) or "-")
            parts += (f"  {shown:<24}", KEYS), f" {meaning}\n"
        parts.append("\n")
    parts.append(("Commands\n", TITLE))
    for command in COMMANDS:
        names = ", ".join(f":{name}" for name in (command.name, *command.aliases))
        parts += (f"  {names:<24}", KEYS), f" {command.help}\n"
    return Content.assemble(*parts)


class HelpScreen(ModalScreen[None]):
    def __init__(self, keys: dict[str, str]) -> None:
        super().__init__()
        self._keys = keys

    def compose(self) -> ComposeResult:
        with Vertical(classes="frame"), Vertical(classes="finder"):
            with VerticalScroll(id="help"):
                yield Static(help_text(self._keys))
            scroll = hints(self._keys, ("down up", "scroll"))
            yield Hints(
                f"{scroll}  Esc close  Change keys in config.toml, under [keys]".strip(),
                markup=False,
                classes="finder-hints",
            )

    def on_mount(self) -> None:
        self.query_one(".finder").border_title = "Keys"

    def on_key(self, event: events.Key) -> None:
        page = self.query_one("#help", VerticalScroll)
        key = pressed(event)
        if key in ("escape", "q", "enter"):
            self.dismiss(None)
        elif key == " ":
            page.scroll_relative(y=10, animate=False)
        elif key == "home":
            page.scroll_home(animate=False)
        else:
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
                case "help" | "quit" | "deselect":
                    self.dismiss(None)
                case _:
                    return
        event.stop()
        event.prevent_default()
