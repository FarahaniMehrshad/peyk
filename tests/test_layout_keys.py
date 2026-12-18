import sys

import pytest
from textual.events import Key

from peyk.keys import ALIASES, resolve
from peyk.text.layout_keys import (
    SCAN_TO_US,
    _glyph,
    _installed_layouts,
    _lookup,
    _user32,
    to_us_key,
)
from peyk.ui.keymap import action_for, pressed


def test_scan_table():
    assert SCAN_TO_US[0x24] == ("j", "J")
    assert SCAN_TO_US[0x25] == ("k", "K")
    assert SCAN_TO_US[0x35] == ("/", "?")
    assert SCAN_TO_US[0x29] == ("`", "~")


def test_ascii_emoji_and_unknown_characters_pass_through():
    for char in ("j", "?", ":", "👍", "ctrl+a", "", "中"):
        assert to_us_key(char) == char


def test_ctrl_d_and_ctrl_u_are_always_page_keys():
    assert ALIASES["ctrl+d"] == "page_down"
    assert ALIASES["ctrl+u"] == "page_up"
    keys = resolve({})
    assert action_for(Key("ctrl+d", None), keys) == "page_down"
    assert action_for(Key("ctrl+u", None), keys) == "page_up"


def test_shifted_punctuation_is_the_character_it_types():
    """Shift+/ is the find key, and also the question mark when a terminal omits the character."""
    assert pressed(Key("question_mark", "?")) == "?"
    assert pressed(Key("question_mark", None)) == "?"
    assert pressed(Key("shift+slash", None)) == "?"
    assert pressed(Key("shift+question_mark", None)) == "?"
    assert pressed(Key("shift+/", None)) == "?"
    assert pressed(Key("shift+semicolon", None)) == ":"
    assert pressed(Key("shift+2", None)) == "@"
    assert pressed(Key("shift+j", None)) == "J"
    assert pressed(Key("shift+tab", None)) == "shift+tab"
    assert pressed(Key("enter", None)) == "enter"
    # Persian Shift+/ types ؟, and that key is still find-messages.
    assert pressed(Key("arabic_question_mark", None)) == "?"
    assert pressed(Key("shift+arabic_question_mark", None)) == "?"
    assert pressed(Key("arabic_question_mark", "\u061f")) == "?"


def test_modifier_keys_are_read_as_us_labels(monkeypatch):
    monkeypatch.setattr("peyk.ui.keymap.to_us_key", lambda c: {"ب": "f", "ع": "u"}.get(c, c))
    assert pressed(Key("alt+ب", "ب")) == "alt+f"
    assert pressed(Key("ctrl+ع", None)) == "ctrl+u"
    assert pressed(Key("ctrl+u", None)) == "ctrl+u"
    assert pressed(Key("ctrl+left", None)) == "ctrl+left"


@pytest.mark.skipif(sys.platform != "win32", reason="asks Windows about its keyboard layouts")
def test_every_installed_layout_maps_back_to_its_own_keys():
    """Layouts can share characters on different keys: the active one decides."""
    import ctypes
    from ctypes import wintypes

    user32 = _user32()
    user32.ToUnicodeEx.argtypes = [
        wintypes.UINT, wintypes.UINT, ctypes.c_char_p, wintypes.LPWSTR,
        ctypes.c_int, wintypes.UINT, wintypes.HKL,
    ]
    installed = _installed_layouts(user32)
    wrong = []
    for layout in installed:
        keys_for: dict[str, list[str]] = {}
        for scan, keys in SCAN_TO_US.items():
            virtual_key = user32.MapVirtualKeyExW(scan, 1, layout)
            for shift, key in enumerate(keys):
                state = bytearray(256)
                state[0x10] = 0x80 if shift else 0
                out = ctypes.create_unicode_buffer(8)
                # Flag 4: leave the layout's dead-key state alone.
                typed = user32.ToUnicodeEx(virtual_key, scan, bytes(state), out, 8, 4, layout)
                if typed == 1 and len(out.value) == 1 and not out.value.isascii():
                    keys_for.setdefault(out.value, []).append(key)
        for char, keys in keys_for.items():
            if len(keys) > 1:  # typed by two keys: nothing tells them apart
                continue
            got = _lookup(char, layout, installed)
            if got != keys[0]:
                wrong.append((hex(layout), char, keys[0], got))
    assert not wrong


@pytest.mark.skipif(sys.platform != "win32", reason="asks Windows about its keyboard layouts")
def test_persian_shift_types_jeh_and_yeh_with_hamza():
    persian = [layout for layout in _installed_layouts(_user32()) if layout & 0xFFFF == 0x0429]
    if not persian:
        pytest.skip("no Persian layout installed")
    for layout in persian:
        assert _glyph(0x2E, True, int(layout)) == "ژ"  # Shift+C
    # The older layout types ئ on M. The standard one types it on Shift+S.
    yeh = {_glyph(0x32, False, int(layout)) for layout in persian}
    yeh |= {_glyph(0x1F, True, int(layout)) for layout in persian}
    assert "ئ" in yeh
