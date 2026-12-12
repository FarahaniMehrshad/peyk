"""Hand files and links to the desktop."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

from peyk.files import can_open


class CannotOpen(Exception):
    """The message is ready to show."""


def open_file(path: Path) -> None:
    """Only types that show something; `show` is for the rest."""
    if not can_open(path):
        raise CannotOpen("Peyk does not run programs.")
    target = path if sys.platform == "win32" else path.absolute()
    _start(str(target), "The file could not be opened.")


def show(path: Path) -> None:
    """Show a file in its folder, or a folder."""
    trouble = "The folder could not be shown."
    if sys.platform != "win32":
        folder = path if path.is_dir() else path.parent
        _start(str(folder.absolute()), trouble)
        return
    # Explorer wants exactly this quoting; names cannot contain quotes.
    command = f'explorer.exe "{path}"' if path.is_dir() else f'explorer.exe /select,"{path}"'
    try:
        subprocess.Popen(command)
    except OSError as error:
        raise CannotOpen(trouble) from error


def is_web_link(url: str) -> bool:
    try:
        parts = urlsplit(url)
        good = parts.scheme.lower() in ("http", "https") and bool(parts.hostname)
    except ValueError:
        return False
    return good and not any(c <= " " or c in '"<>' for c in url)


def open_link(url: str) -> None:
    if not is_web_link(url):
        raise CannotOpen("Only web links can be opened.")
    _start(url, "The link could not be opened.")


def _start(what: str, trouble: str) -> None:
    try:
        if sys.platform == "win32":
            os.startfile(what)
        else:
            subprocess.Popen(
                ["xdg-open", what],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
    except OSError as error:
        raise CannotOpen(trouble) from error
