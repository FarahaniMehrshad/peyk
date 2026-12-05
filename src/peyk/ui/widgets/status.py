"""One-line status bar: connection and notices on the left, key hints on the right."""

from __future__ import annotations

from rich.text import Text
from textual.reactive import reactive
from textual.widget import Widget

from peyk.backend.base import Link

_LOOK = {
    Link.ONLINE: ("●", "online", "green"),
    Link.CONNECTING: ("◌", "connecting", "yellow"),
    Link.OFFLINE: ("○", "offline", "red"),
}


class StatusBar(Widget):
    DEFAULT_CSS = """
    StatusBar { dock: bottom; height: 1; background: $bar; color: $text-muted; padding: 0 1; }
    """
    link: reactive[Link] = reactive(Link.OFFLINE)
    hints: reactive[str] = reactive("")
    notice: reactive[str] = reactive("")
    mode: reactive[str] = reactive("")

    def render(self) -> Text:
        mark, name, colour = _LOOK[self.link]
        width = self.content_size.width
        left = Text.assemble((mark, colour), " ", name, end="", no_wrap=True)
        if self.mode:
            left = Text.assemble(
                (f" {self.mode} ", "reverse"), " ", (mark, colour), " ", name, end="", no_wrap=True
            )
        if self.notice:
            left.append(f"  {self.notice}", "yellow")
        packed = _pack(self.hints, width - left.cell_len - 2)
        if packed:
            gap = width - left.cell_len - Text(packed).cell_len
            left.append(" " * gap + packed)
        left.truncate(width, overflow="ellipsis")
        return left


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
