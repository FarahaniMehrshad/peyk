"""Themes: the terminal's colours, and others loaded from JSON files."""

from __future__ import annotations

import json
import logging
from importlib import resources
from pathlib import Path
from typing import Any

from textual.theme import BUILTIN_THEMES, Theme

from peyk.platform.palette import RGB, Palette, contrast, mix, readable

log = logging.getLogger(__name__)

TERMINAL = "terminal"
RED, GREEN, YELLOW, BLUE, MAGENTA, CYAN = range(1, 7)  # normal; the bright ones are 8 further
GREY = 8
SENDERS = (GREEN, CYAN, YELLOW, MAGENTA, BLUE)
# Our own variables, and what they fall back to when a theme omits them.
DEFAULTS = {
    "on-primary": "background",
    "bar": "panel",
    "edge": "primary",
    "sender-0": "success",
    "sender-1": "secondary",
    "sender-2": "warning",
    "sender-3": "accent",
    "sender-4": "error",
    "sender-5": "text",
}

_BASE = (
    "primary",
    "secondary",
    "accent",
    "warning",
    "error",
    "success",
    "foreground",
    "background",
    "surface",
    "panel",
)
_PEYK = ("muted", "on_primary", "edge", "bar")
# "background": "terminal" in a theme file: the terminal's own, so that a see-through window
# stays see-through.
OWN_BACKGROUND = "terminal"
_SEE_THROUGH = {
    "scrollbar-background": "ansi_default",
    "scrollbar-background-hover": "ansi_default",
    "scrollbar-background-active": "ansi_default",
}


class ThemeError(Exception):
    """A theme file cannot be used; the message says why."""


def terminal_theme(palette: Palette | None) -> Theme:
    """Without a palette, the colours are named and the terminal fills them in."""
    if palette is None:
        return _terminal(
            primary="ansi_bright_cyan",
            secondary="ansi_cyan",
            accent="ansi_bright_blue",
            warning="ansi_bright_yellow",
            error="ansi_bright_red",
            success="ansi_bright_green",
            muted="ansi_bright_black",
            line="ansi_bright_black",
            raised="#333333",
            on_primary="ansi_black",
            text="ansi_default",
            edge="ansi_cyan",
            senders=("ansi_green", "ansi_cyan", "ansi_yellow", "ansi_magenta", "ansi_bright_blue"),
            dark=True,
        )
    base, text = palette.base, palette.foreground
    # As PowerShell does it: the bright ones on a dark background.
    step = 8 if palette.dark else 0

    def colour(number: int) -> str:
        return _hex(readable(palette.colours[number + step], base))

    grey = palette.colours[GREY]
    primary = readable(palette.colours[CYAN + step], base)
    return _terminal(
        primary=_hex(primary),
        secondary=_hex(readable(palette.colours[CYAN], base)),
        accent=_hex(readable(palette.colours[CYAN], base)),
        warning=colour(YELLOW),
        error=colour(RED),
        success=colour(GREEN),
        muted=_hex(readable(grey if contrast(grey, text) > 1.3 else mix(text, base, 0.4), base)),
        line=_hex(mix(base, text, 0.4)),
        raised=_hex(mix(base, text, 0.18)),
        on_primary=_hex(base if contrast(base, primary) > 4 else text),
        # The terminal's own colour, given as itself so that the quiet side can dim it.
        text=_hex(text),
        edge=_hex(readable(palette.colours[CYAN], base, 3)),
        # Not the bright ones: a name is not a warning.
        senders=tuple(_hex(readable(palette.colours[number], base)) for number in SENDERS),
        dark=palette.dark,
    )


def load_themes(user_dir: Path | None = None) -> dict[str, Theme]:
    """Bundled JSON first, then files in `user_dir` (same name wins). Skips bad files."""
    found: dict[str, Theme] = {}
    for path in _bundled_files():
        _add(found, path, bundled=True)
    if user_dir is not None and user_dir.is_dir():
        for path in sorted(user_dir.glob("*.json")):
            _add(found, path, bundled=False)
    return found


def theme_from_json(data: dict[str, Any]) -> Theme:
    """Build a Textual theme from a JSON object. Raises ThemeError if incomplete."""
    if not isinstance(data, dict):
        raise ThemeError("must be a JSON object")
    name = data.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ThemeError("name must be a non-empty string")
    name = name.strip()
    if name == TERMINAL:
        raise ThemeError(f"name '{TERMINAL}' is reserved")
    dark = data.get("dark", True)
    if not isinstance(dark, bool):
        raise ThemeError("dark must be true or false")
    primary = data.get("primary")
    if not isinstance(primary, str) or not primary.strip():
        raise ThemeError("primary must be a non-empty string")

    kwargs: dict[str, Any] = {"name": name, "primary": primary.strip(), "dark": dark}
    for key in _BASE:
        if key == "primary":
            continue
        value = data.get(key)
        if value is None:
            continue
        if not isinstance(value, str) or not value.strip():
            raise ThemeError(f"{key} must be a colour string")
        kwargs[key] = value.strip()

    variables: dict[str, str] = {}
    for key in _PEYK:
        value = data.get(key)
        if value is None:
            continue
        if not isinstance(value, str) or not value.strip():
            raise ThemeError(f"{key} must be a colour string")
        css = "text-muted" if key == "muted" else key.replace("_", "-")
        variables[css] = value.strip()

    senders = data.get("senders")
    if senders is not None:
        if not isinstance(senders, list) or len(senders) != 5:
            raise ThemeError("senders must be a list of 5 colour strings")
        for i, colour in enumerate(senders):
            if not isinstance(colour, str) or not colour.strip():
                raise ThemeError("senders must be a list of 5 colour strings")
            variables[f"sender-{i}"] = colour.strip()

    if kwargs.get("background", "").lower() == OWN_BACKGROUND:
        # Only the terminal's own colours are left alone by Textual, not turned into others.
        kwargs["background"], kwargs["ansi"] = "ansi_default", True
        variables.update(_SEE_THROUGH)
        # Textual's own widgets need these in a theme of terminal colours.
        variables.update({"ansi-background": "ansi_default", "ansi-foreground": "ansi_default"})
        # Textual would draw text in the terminal's own colour, which cannot be dimmed: the quiet
        # side would keep it sharp. The theme's foreground dims.
        if "foreground" in kwargs:
            variables.setdefault("text", kwargs["foreground"])
        # In one, Textual makes the surface and panel see-through too: given again, they stay.
        for key in ("surface", "panel"):
            if key in kwargs:
                variables.setdefault(key, kwargs[key])
        if "panel" in kwargs:
            variables.setdefault("border-blurred", kwargs["panel"])
            variables.setdefault("scrollbar", kwargs["panel"])

    if variables:
        kwargs["variables"] = variables
    return Theme(**kwargs)


def _add(found: dict[str, Theme], path: Path | Any, *, bundled: bool) -> None:
    label = path.name if hasattr(path, "name") else str(path)
    try:
        text = path.read_text(encoding="utf-8")
        data = json.loads(text)
        theme = theme_from_json(data)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ThemeError) as error:
        where = "bundled" if bundled else "user"
        log.warning("Skipping %s theme %s: %s", where, label, error)
        return
    found[theme.name] = theme


def _bundled_files() -> list[Any]:
    root = resources.files(__package__)
    return sorted(p for p in root.iterdir() if p.name.endswith(".json"))


def _terminal(
    *,
    primary: str,
    secondary: str,
    accent: str,
    warning: str,
    error: str,
    success: str,
    muted: str,
    line: str,
    raised: str,
    on_primary: str,
    text: str,
    edge: str,
    senders: tuple[str, ...],
    dark: bool,
) -> Theme:
    return Theme(
        TERMINAL,
        primary=primary,
        secondary=secondary,
        accent=accent,
        warning=warning,
        error=error,
        success=success,
        # The terminal's own, so that a see-through window stays see-through.
        background="ansi_default",
        foreground="ansi_default",
        dark=dark,
        ansi=True,
        variables={
            **BUILTIN_THEMES["ansi-dark" if dark else "ansi-light"].variables,
            "text-muted": muted,
            "surface": raised,
            "panel": line,
            "bar": raised,
            "on-primary": on_primary,
            "edge": edge,
            "text": text,
            "sender-5": text,
            **{f"sender-{i}": colour for i, colour in enumerate(senders)},
            "border": primary,
            "border-blurred": line,
            "scrollbar": line,
            **_SEE_THROUGH,
        },
    )


def _hex(colour: RGB) -> str:
    return "#{:02x}{:02x}{:02x}".format(*colour)
