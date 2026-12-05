"""Repairs to how Textual reads the Windows console."""

from __future__ import annotations

import sys
from ctypes import byref, sizeof
from typing import Any

_KEY_EVENT = 1
_SPARE = 8  # records kept free for completing a pair
_WAIT = 20  # milliseconds
_CTRL = 0x000C  # LEFT_CTRL | RIGHT_CTRL
_ALT = 0x0003  # LEFT_ALT | RIGHT_ALT
_TITLE_MAX = 1024


def get_title() -> str:
    """The console window / tab title, or empty when it cannot be read."""
    if sys.platform != "win32":
        return ""
    from ctypes import create_unicode_buffer, windll

    buf = create_unicode_buffer(_TITLE_MAX)
    if not windll.kernel32.GetConsoleTitleW(buf, _TITLE_MAX):
        return ""
    return buf.value


def set_title(title: str) -> str:
    """Set the tab title to `title`; return what it was (best effort)."""
    previous = get_title()
    if sys.platform == "win32":
        from ctypes import windll

        windll.kernel32.SetConsoleTitleW(title)
    elif sys.stdout.isatty():
        # OSC 0: most terminals; Windows uses SetConsoleTitleW above.
        sys.stdout.write(f"\x1b]0;{title}\x07")
        sys.stdout.flush()
    return previous


def fix_input() -> None:
    if sys.platform != "win32":
        return
    from textual.drivers import win32

    if isinstance(win32.KERNEL32, _Kernel32):
        return
    wait = win32.wait_for_handles

    def wait_briefly(handles: list[Any], timeout: int = -1) -> Any:
        # Textual only notices that a lone Esc is over between waits. With its 100 ms,
        # Esc and then a quick j would be taken for Alt+J.
        return wait(handles, min(timeout, _WAIT) if timeout > 0 else timeout)

    win32.wait_for_handles = wait_briefly
    win32.KERNEL32 = _Kernel32(win32.KERNEL32)


class _Kernel32:
    """Fixes Textual's console reads: emoji halves, and Ctrl+letter on any layout."""

    def __init__(self, real: Any) -> None:
        self._real = real

    def __getattr__(self, name: str) -> Any:
        return getattr(self._real, name)

    def ReadConsoleInputW(self, handle: Any, records: Any, size: int, count: Any) -> int:
        array, read = records._obj, count._obj
        done = self._real.ReadConsoleInputW(handle, records, size - _SPARE, count)
        while done and read.value < size and _ends_in_half(array, read.value):
            more = type(read)(0)
            rest = byref(array, read.value * sizeof(array[0]))
            if not self._real.ReadConsoleInputW(handle, rest, 1, byref(more)):
                break
            read.value += more.value
        if done and read.value:
            _ctrl_letters_from_physical_keys(array, read.value)
        return done


def _ends_in_half(array: Any, length: int) -> bool:
    """The last key pressed is the first half of a surrogate pair."""
    for i in range(length - 1, -1, -1):
        record = array[i]
        if record.EventType == _KEY_EVENT and record.Event.KeyEvent.bKeyDown:
            char = record.Event.KeyEvent.uChar.UnicodeChar
            return "\ud800" <= char <= "\udbff"
    return False


def _ctrl_letters_from_physical_keys(array: Any, length: int) -> None:
    """Ctrl+A-Z from the virtual key, not the layout's letter.

    With Persian active, Ctrl+D often arrives as ی or as nothing. Textual only
    looks at UnicodeChar, so normal-mode Ctrl+D / Ctrl+U would do nothing.
    Windows Terminal itself falls back to the virtual key for the same reason.
    """
    for i in range(length):
        record = array[i]
        if record.EventType != _KEY_EVENT:
            continue
        event = record.Event.KeyEvent
        if not event.bKeyDown:
            continue
        state = event.dwControlKeyState
        if not state & _CTRL:
            continue
        vk = event.wVirtualKeyCode
        if not (0x41 <= vk <= 0x5A):  # A-Z, same codes on Persian as on US
            continue
        char = event.uChar.UnicodeChar
        # AltGr is Ctrl+Alt and already produced a character: leave it alone.
        if state & _ALT and char and ord(char) >= 32:
            continue
        want = chr(vk & 0x1F)
        if char != want:
            event.uChar.UnicodeChar = want
