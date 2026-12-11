"""Helpers for widgets that draw line by line."""

from __future__ import annotations

from rich.cells import split_graphemes
from rich.segment import Segment
from rich.style import Style
from textual.strip import Strip
from textual.widget import Widget

from peyk.images import Backdrop
from peyk.text.bidi import LamAlef, Mode, fit

SENDER_COLOURS = 6  # $sender-0 to $sender-5


def person_colour(person_id: int) -> str:
    """A person's colour, the same in the chat list and in group chats: sender-0 to sender-5."""
    return f"sender-{person_id % SENDER_COLOURS}"


def ink(widget: Widget, name: str) -> Style:
    """A component's text style without its background.

    Theme colours such as $text-muted are transparent; only the full style has
    them blended, while a partial one would come out bright.
    """
    full = widget.get_component_rich_style(name)
    return Style(
        color=full.color,
        bold=full.bold,
        italic=full.italic,
        underline=full.underline,
        strike=full.strike,
    )


def _is_emoji(cluster: str, width: int) -> bool:
    """Drawn from a colour font: emoji presentation, not CJK or block pixels."""
    first = ord(cluster[0])
    return "\ufe0f" in cluster or first >= 0x1F000 or (0x2300 <= first < 0x2C00 and width == 2)


def _faint(style: Style | None) -> Style:
    # No colour of its own, or Textual would turn the faint attribute into one.
    faint = Style(bgcolor=style.bgcolor if style else None, dim=True)
    return faint + Style.from_meta(style.meta) if style and style.meta else faint


def fade_emoji(strip: Strip) -> Strip:
    """Colour emoji ignore the text colour that opacity blends; the faint attribute dims them.

    WezTerm dims them only when the emoji font is named in its font list.
    """
    if not any(segment.text and max(segment.text) >= "\u2300" for segment in strip):
        return strip
    pieces: list[Segment] = []
    for segment in strip:
        text, style = segment.text, segment.style
        if segment.control or not text or max(text) < "\u2300":
            pieces.append(segment)
            continue
        start = 0
        for begin, end, width in split_graphemes(text)[0]:
            if _is_emoji(text[begin:end], width):
                if start < begin:
                    pieces.append(Segment(text[start:begin], style))
                pieces.append(Segment(text[begin:end], _faint(style)))
                start = end
        if start < len(text):
            pieces.append(Segment(text[start:], style))
    return Strip(pieces, strip.cell_length)


class FadesEmoji(Widget):
    """A widget whose emoji fade with it when its side of the screen sits back."""

    def render_lines(self, crop) -> list[Strip]:
        strips = super().render_lines(crop)
        return [fade_emoji(strip) for strip in strips] if self.opacity < 1 else strips


def backdrop(widget: Widget) -> Backdrop:
    """The colour behind a widget."""
    colour = widget.background_colors[1]
    return colour.rgb if colour.ansi is None and colour.a == 1 else None


class TextOptions:
    """How to draw right-to-left text, and what typed letters stand for; shared by all widgets."""

    __slots__ = ("lam_alef", "maps", "mode")

    def __init__(
        self,
        mode: Mode = "reorder",
        lam_alef: LamAlef = "stretch",
        maps: dict[str, str] | None = None,
    ) -> None:
        self.mode: Mode = mode
        self.lam_alef: LamAlef = lam_alef
        self.maps = dict(maps or {})  # letters typed in a row -> the key they press

    def fit(self, text: str, width: int) -> tuple[str, int]:
        """(text in visual order, its width), cut to `width` cells."""
        line = fit(text, width, self.mode, self.lam_alef)
        return line.text, line.width


class Row:
    """Collects the pieces of one screen line and tracks how wide it is."""

    def __init__(self, width: int, base: Style) -> None:
        self.width = width
        self.base = base
        self.used = 0
        self._segments: list[Segment] = []

    @property
    def left(self) -> int:
        return self.width - self.used

    def add(self, text: str, cells: int, style: Style | None = None) -> Row:
        if text and cells <= self.left:
            self._segments.append(Segment(text, self.base + style if style else self.base))
            self.used += cells
        return self

    def space(self, cells: int) -> Row:
        return self.add(" " * cells, cells) if cells > 0 else self

    def strip(self) -> Strip:
        self.space(self.left)
        return Strip(self._segments, self.width)
