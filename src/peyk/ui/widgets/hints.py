"""Key hints, such as "j/k move  Enter choose", with the keys in the theme's accent colour."""

from __future__ import annotations

import re

from textual.content import Content
from textual.widgets import Static

KEY_STYLE = "bold $accent"
_ONE = (
    r"(?:Ctrl\+|Alt\+|Shift\+)*"
    r"(?:Enter|Esc|Tab|Space|PgUp|PgDn|Home|End|Up|Down|Left|Right|Backspace|Delete|F\d{1,2}"
    r"|[A-Za-z0-9]|[^\w\s])"
)
# A segment starts with its keys: "j/k move", "n or Esc: cancel", "Up, Down: move", "/ find".
_KEYS = re.compile(rf"{_ONE}(?:/{_ONE})*(?:(?: or |, ){_ONE}(?:/{_ONE})*)*(?=:? \S)")
_SEGMENTS = re.compile(r"( {2,})")


def keyed(hints: str) -> Content:
    """The hints, with each segment's leading keys picked out; the rest as it is."""
    parts: list[str | tuple[str, str]] = []
    for piece in _SEGMENTS.split(hints):
        found = None if piece.startswith(" ") else _KEYS.match(piece)
        if found:
            parts += _keys(found.group()), piece[found.end() :]
        else:
            parts.append(piece)
    return Content.assemble(*parts)


def _keys(keys: str) -> Content:
    # "or" and commas between keys are not keys.
    return Content.assemble(
        *(
            (word, "") if word in (" or ", ", ") else (word, KEY_STYLE)
            for word in re.split(r"( or |, )", keys)
        )
    )


class Hints(Static):
    """A line of key hints. Text given to it is never read as markup."""

    def __init__(self, hints: str = "", **options) -> None:  # type: ignore[no-untyped-def]
        options.setdefault("markup", False)
        super().__init__(keyed(hints), **options)

    def update(self, content="", *, layout: bool = True) -> None:  # type: ignore[no-untyped-def]
        super().update(keyed(content) if isinstance(content, str) else content, layout=layout)
