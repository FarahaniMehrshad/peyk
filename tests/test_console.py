"""The repairs to reading the Windows console."""

import sys

import pytest

if sys.platform != "win32":
    pytest.skip("Windows only", allow_module_level=True)

from ctypes import byref, sizeof, wintypes

from textual.drivers import win32

from peyk.platform import console
from peyk.platform.console import _Kernel32

HIGH, LOW = chr(0xD83D), chr(0xDC4D)  # a thumb, in two halves
LEFT_CTRL, RIGHT_ALT = 0x0008, 0x0001


class FakeKernel:
    def __init__(self, keys):
        self.queue = list(keys)

    def ReadConsoleInputW(self, handle, records, size, count):
        n = min(size, len(self.queue))
        offset = self.offset
        for i in range(n):
            item = self.queue.pop(0)
            char, down = item[0], item[1]
            record = self.array[offset + i]
            record.EventType = 1
            event = record.Event.KeyEvent
            event.bKeyDown = down
            event.uChar.UnicodeChar = char
            event.wVirtualKeyCode = item[2] if len(item) > 2 else 0
            event.dwControlKeyState = item[3] if len(item) > 3 else 0
        self.offset += n
        count._obj.value = n
        return 1


def read(keys, size=20):
    array = (win32.INPUT_RECORD * size)()
    fake = FakeKernel(keys)
    fake.array, fake.offset = array, 0
    count = wintypes.DWORD(0)
    _Kernel32(fake).ReadConsoleInputW(None, byref(array), size, byref(count))
    chars = [array[i].Event.KeyEvent.uChar.UnicodeChar for i in range(count.value)
             if array[i].Event.KeyEvent.bKeyDown]  # fmt: skip
    return "".join(chars), len(fake.queue)


def test_an_emoji_at_the_end_of_a_read_is_completed():
    text, left = read([("x", True)] * 11 + [(HIGH, True), (LOW, True), ("y", True)])
    assert text == "x" * 11 + HIGH + LOW and left == 1
    text, left = read([("x", True)] * 10 + [(HIGH, True), (HIGH, False), (LOW, True), ("y", True)])
    assert text == "x" * 10 + HIGH + LOW and left == 1


def test_other_reads_are_untouched():
    text, left = read([("x", True)] * 30)
    assert text == "x" * 12 and left == 18
    assert read([("a", True)])[0] == "a"
    assert sizeof(win32.INPUT_RECORD) == 20


@pytest.mark.parametrize(("char", "vk", "want"), [
    ("ی", 0x44, "\x04"),  # Ctrl+D with Persian: letter ی, physical D
    ("\x00", 0x44, "\x04"),  # console sometimes delivers nothing
    ("ع", 0x55, "\x15"),  # Ctrl+U
    ("\x04", 0x44, "\x04"),  # already a control char
])
def test_ctrl_letter_comes_from_the_physical_key(char, vk, want):
    text, _ = read([(char, True, vk, LEFT_CTRL)])
    assert text == want


def test_altgr_characters_are_left_alone():
    text, _ = read([("@", True, 0x51, LEFT_CTRL | RIGHT_ALT)])
    assert text == "@"


def test_the_console_title_can_be_set_and_restored(monkeypatch):
    import ctypes

    state = {"title": "Windows PowerShell"}

    class Fake:
        def GetConsoleTitleW(self, buf, size):
            buf.value = state["title"]
            return len(state["title"]) + 1

        def SetConsoleTitleW(self, title):
            state["title"] = title
            return 1

    monkeypatch.setattr(ctypes, "windll", type("W", (), {"kernel32": Fake()})())
    assert console.get_title() == "Windows PowerShell"
    assert console.set_title("Peyk") == "Windows PowerShell"
    assert state["title"] == "Peyk"
    console.set_title("Windows PowerShell")
    assert state["title"] == "Windows PowerShell"


async def test_peyk_sets_the_tab_title(monkeypatch):
    from driver import run

    titles = []

    def fake_set(title):
        titles.append(title)
        return "Windows PowerShell"

    monkeypatch.setattr(console, "set_title", fake_set)
    async with run() as d:
        assert titles == ["Peyk"]
        assert d.app._saved_title == "Windows PowerShell"
    assert titles[-1] == "Windows PowerShell"


async def test_in_wezterm_the_tab_is_named_and_given_back(monkeypatch):
    """There the console keeps its title to itself, and the tab showed python.exe."""
    from driver import run
    from peyk.ui.app import PeykApp

    sent = []
    monkeypatch.setenv("TERM_PROGRAM", "WezTerm")
    monkeypatch.setattr(PeykApp, "_send", lambda app, data: sent.append(data))
    monkeypatch.setattr(console, "set_title", lambda title: pytest.fail("console title"))
    async with run():
        assert sent == ["\x1b]2;Peyk\x1b\\"]
    assert sent[-1] == "\x1b]2;wezterm\x1b\\"  # the tab shows what runs in it again
