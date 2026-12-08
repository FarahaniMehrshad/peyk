"""One-line status bar: connection and notices on the left, key hints on the right."""

from __future__ import annotations

from rich.text import Text
from textual.content import Content
from textual.reactive import reactive
from textual.widget import Widget

from peyk.backend.base import Link
from peyk.ui.widgets.hints import keyed

# In the theme's colours.
_LOOK = {
    Link.ONLINE: ("●", "online", "$success"),
    Link.CONNECTING: ("◌", "connecting", "$warning"),
    Link.OFFLINE: ("○", "offline", "$error"),
}


class StatusBar(Widget):
    DEFAULT_CSS = """
    StatusBar { dock: bottom; height: 1; background: $bar; color: $text-muted; padding: 0 1; }
    """
    link: reactive[Link] = reactive(Link.OFFLINE)
    hints: reactive[str] = reactive("")
    notice: reactive[str] = reactive("")
    mode: reactive[str] = reactive("")

    def render(self) -> Content:
        mark, name, colour = _LOOK[self.link]
        width = self.content_size.width
        left = Content.assemble((mark, colour), " ", name)
        if self.mode:
            left = Content.assemble((f" {self.mode} ", "bold $on-primary on $primary"), " ", left)
        if self.notice:
            left = left.append_text(f"  {self.notice}", "$warning")
        packed = _pack(self.hints, width - left.cell_length - 2)
        if packed:
            gap = width - left.cell_length - Text(packed).cell_len
            left = Content.assemble(left, " " * gap, keyed(packed))
        return left.truncate(width, ellipsis=True)


def _pack(hints: str, room: int) -> str:
    """As many hint segments (split on two spaces) as fit in `room`, left first."""
    if room < 1 or not hints:
        return ""
    shown: list[str] = []
    used = 0
    for part in hints.split("  "):
        if not part:
            continue
        need = Text(part).cell_len + (2 if shown else 0)
        if used + need > room:
            break
        shown.append(part)
        used += need
    return "  ".join(shown)
