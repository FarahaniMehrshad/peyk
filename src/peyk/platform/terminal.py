"""Which terminal Peyk runs in, for what differs between them."""

from __future__ import annotations

import functools
import json
import logging
import os
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from rich.cells import CellTable

log = logging.getLogger(__name__)


def wezterm() -> bool:
    return os.environ.get("TERM_PROGRAM") == "WezTerm"


def vte() -> bool:
    term = os.environ.get("TERM", "")
    return bool(os.environ.get("VTE_VERSION")) and not term.startswith(("screen", "tmux"))


def rtl_mode(setting: str) -> str:
    if setting != "auto":
        return setting
    return "shape" if vte() else "reorder"


WEZTERM_TITLE = "wezterm"  # WezTerm's own: while a pane has it, the tab shows the program's name


def tab_title(title: str | None) -> str:
    """WezTerm's tab title. None gives the tab back to the name of the program running in it.

    The console between Peyk and WezTerm (ConPTY) keeps the title API and OSC 0 to itself, and
    WezTerm goes on showing python.exe; only OSC 2 gets through.
    """
    return f"\x1b]2;{title or WEZTERM_TITLE}\x1b\\"


def wezterm_cell() -> tuple[int, int] | None:
    """Pixels per cell, from WezTerm itself.

    Asking the terminal does not always work: the console in between (ConPTY) may answer
    for it. WezTerm tells its panes how to reach it, so ask it directly.
    """
    pane = os.environ.get("WEZTERM_PANE")
    folder = os.environ.get("WEZTERM_EXECUTABLE_DIR")
    if not pane or not folder:
        return None
    program = Path(folder) / ("wezterm.exe" if sys.platform == "win32" else "wezterm")
    try:
        found = subprocess.run(
            [program, "cli", "--no-auto-start", "list", "--format", "json"],
            capture_output=True,
            timeout=3,
            check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        for entry in json.loads(found.stdout):
            if str(entry.get("pane_id")) == pane:
                size = entry["size"]
                width = size["pixel_width"] // size["cols"]
                height = size["pixel_height"] // size["rows"]
                return (width, height) if width > 0 and height > 0 else None
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError,
            ZeroDivisionError) as error:  # fmt: skip
        log.info("WezTerm cell size unknown: %s", type(error).__name__)
    return None


def lam_alef(setting: str) -> str:
    """WezTerm draws the lam-alef ligature across two cells; Windows Terminal breaks it."""
    if setting != "auto":
        return setting
    return "font" if wezterm() else "stretch"


# An emoji made of a narrow character and U+FE0F (☀️, ❤️, 1️⃣): WezTerm draws it in one cell,
# the console in between (ConPTY) counts two, and the rest of the row moves. Without U+FE0F
# all of them count one. Messages keep it; only what is drawn goes without.
_VS16 = "️"


def narrow_emoji() -> None:
    """In WezTerm, measure such emoji as one cell and draw them without U+FE0F."""
    if not wezterm() or sys.platform != "win32":
        return
    import rich.cells
    from textual.drivers.windows_driver import WindowsDriver

    real = rich.cells.load_cell_table
    if getattr(real, "narrow", False):
        return
    rich.cells.load_cell_table = narrow_table(real)
    rich.cells.cached_cell_len.cache_clear()
    write = WindowsDriver.write
    widened = real().narrow_to_wide

    def write_narrow(self: WindowsDriver, data: str) -> None:
        write(self, without_vs16(data, widened))

    WindowsDriver.write = write_narrow  # type: ignore[method-assign]


def narrow_table(real: Callable[[str], CellTable]) -> Callable[[str], CellTable]:
    """rich's Unicode tables, with nothing widened by U+FE0F."""

    @functools.cache
    def load(unicode_version: str = "auto") -> CellTable:
        return real(unicode_version)._replace(narrow_to_wide=frozenset())

    load.narrow = True  # type: ignore[attr-defined]
    return load


def without_vs16(data: str, widened: frozenset[str]) -> str:
    return _after(widened).sub("", data) if _VS16 in data else data


@functools.cache
def _after(widened: frozenset[str]) -> re.Pattern[str]:
    return re.compile(f"(?<=[{re.escape(''.join(sorted(widened)))}]){_VS16}")
