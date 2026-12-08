"""How pictures can be shown in this terminal."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass

from peyk.platform.terminal import wezterm, wezterm_cell

log = logging.getLogger(__name__)
CELL = (10, 20)  # a guess, when nobody says


@dataclass(frozen=True, slots=True)
class Graphics:
    on: bool = True
    sixel: bool = False
    # iTerm2 inline images (WezTerm): all colours and real transparency, scaled by the terminal.
    iterm: bool = False
    cell: tuple[int, int] = CELL  # pixels per character cell
    # Two pixels per cell. Windows Terminal can be set to adjust text colours that are
    # close to their background, which ruins that, so there it is one.
    half: bool = True

    @property
    def sharp(self) -> bool:
        """Pictures are drawn over their blocks, past Textual."""
        return self.sixel or self.iterm


def detect(setting: str) -> Graphics:
    """Asks the terminal, so only before the app takes over the console."""
    if setting == "off":
        return Graphics(on=False)
    # WezTerm started from a Windows Terminal tab inherits WT_SESSION.
    half = wezterm() or "WT_SESSION" not in os.environ
    if setting == "blocks":
        return Graphics(half=half)
    iterm = setting == "iterm" or (setting == "auto" and wezterm())
    known = wezterm_cell() if wezterm() else None
    try:
        from textual_image._sixel import image_to_sixels  # noqa: F401
        from textual_image._terminal import probe_terminal

        found = probe_terminal()
    except Exception as error:
        log.info("no terminal graphics: %s", type(error).__name__)
        if not iterm:
            return Graphics(half=half)
        # The iTerm2 protocol needs no answer.
        return Graphics(iterm=True, cell=known or CELL, half=False)
    width, height = found.cell_size
    cell = known or (width, height)
    sixel = not iterm and (found.sixel or setting == "sixel")
    sharp = sixel or iterm
    return Graphics(sixel=sixel, iterm=iterm, cell=cell, half=half and not sharp)
