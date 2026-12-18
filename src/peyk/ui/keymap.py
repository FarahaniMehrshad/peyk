"""Normal-mode keys, independent of the active keyboard layout."""

from __future__ import annotations

from unicodedata import category, lookup

from textual.events import Key
from textual.keys import _character_to_key

from peyk.keys import ALIASES
from peyk.text import layout_keys
from peyk.text.layout_keys import US_SHIFT, to_us_key

# "slash" -> "/", "question_mark" -> "?". Letters and digits keep their own names.
_NAME_TO_CHAR = {_character_to_key(chr(code)): chr(code) for code in range(32, 127)}
# Persian Shift+/ types this, on the same key as US "?".
_ARABIC_QUESTION = "\u061f"
_COMMAND_KEY = {_ARABIC_QUESTION: "?"}


def _named_char(name: str) -> str | None:
    """arabic_question_mark -> ؟. Control keys such as tab are not characters."""
    if len(name) <= 1:
        return None
    try:
        char = lookup(name.replace("_", " ").upper())
    except KeyError:
        return None
    if len(char) == 1 and char.isprintable() and category(char) not in ("Cc", "Cs"):
        return char
    return None


def typing_character(key: str) -> str | None:
    """The character `key` types, or None for enter, tab, arrows.

    Shift+/ may arrive as shift+slash, and on a Persian layout as arabic_question_mark,
    often with no character attached.
    """
    if "+" in key:
        if not key.startswith("shift+") or key.count("+") != 1:
            return None
        base = key.removeprefix("shift+")
        char = base if len(base) == 1 else _NAME_TO_CHAR.get(base)
        if char is None:
            return _named_char(base)
        # Windows already translated the key: Shift+C arrives as shift+ژ, with no character.
        if not char.isascii():
            return char
        typed = layout_keys.typed_key(char, shift=True)
        if typed:
            return typed
        if char in US_SHIFT:
            return US_SHIFT[char]
        # question_mark is already "?".
        return None if char.isalnum() else char
    return _NAME_TO_CHAR.get(key) or _named_char(key)


def _command_key(glyph: str) -> str:
    """؟ is the find-messages key, the same physical key as ?."""
    glyph = to_us_key(glyph)
    return _COMMAND_KEY.get(glyph, glyph)


def pressed(event: Key) -> str:
    """The key as labelled on a US keyboard: "j", "?", or a name like "enter"."""
    key = event.key
    if "+" in key:
        mods, _, last = key.rpartition("+")
        if mods == "shift" and (glyph := typing_character(key)) is not None:
            return _command_key(glyph)
        if len(last) == 1:
            # Alt+key can arrive as the layout's letter (alt+ب); Ctrl usually as ctrl+u.
            us = to_us_key(last)
            if us != last:
                return f"{mods}+{us.lower()}"
        return key
    char = event.character
    if char and len(char) == 1 and char.isprintable():
        return _command_key(char)
    return _command_key(glyph) if (glyph := typing_character(key)) else key


def action_for(event: Key, keys: dict[str, str]) -> str | None:
    key = pressed(event)
    for action, bound in keys.items():
        if bound == key:
            return action
    if key in ("down", "up"):  # arrow keys share their names with our actions
        return key
    return ALIASES.get(key)
