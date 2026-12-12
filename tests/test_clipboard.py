"""Clipboard helpers: text copy is stubbed in conftest; image paste is unit-tested here."""

import io
import struct
import subprocess
import sys

import pytest
from PIL import Image

from peyk.platform import clipboard
from peyk.platform.clipboard import copy as copy_to_desktop


def _png(width=8, height=6) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (width, height), (20, 40, 60)).save(out, "PNG")
    return out.getvalue()


def _dib(width=8, height=6) -> bytes:
    """A 24-bit bottom-up DIB like CF_DIB."""
    row = ((width * 3 + 3) // 4) * 4
    pixels = bytearray()
    for y in range(height):
        line = bytearray()
        for x in range(width):
            line += bytes((x, y, 100))  # BGR
        line += b"\0" * (row - width * 3)
        pixels = line + pixels  # bottom-up
    header = struct.pack(
        "<IiiHHIIiiII",
        40,
        width,
        height,
        1,
        24,
        0,
        len(pixels),
        0,
        0,
        0,
        0,
    )
    return header + pixels


def test_dib_becomes_a_png():
    png = clipboard._dib_to_png(_dib())
    assert png and png[:8] == b"\x89PNG\r\n\x1a\n"
    with Image.open(io.BytesIO(png)) as image:
        assert image.size == (8, 6)


def test_nonsense_dib_is_refused():
    assert clipboard._dib_to_png(b"short") is None
    assert clipboard._dib_to_png(b"\0" * 40) is None


@pytest.mark.skipif(sys.platform != "linux", reason="Linux clipboard tools")
def test_linux_copy_falls_back_to_x11_with_utf8(monkeypatch):
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
    monkeypatch.setenv("DISPLAY", ":0")
    commands = []

    def run(command, *, input, stdout, stderr, timeout, check):  # noqa: A002
        commands.append(command)
        assert input == "سلام".encode()
        assert stdout == stderr == subprocess.DEVNULL and timeout > 0 and check
        if command[0] == "wl-copy":
            raise FileNotFoundError
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(clipboard.subprocess, "run", run)
    assert copy_to_desktop("سلام")
    assert commands == [
        ["wl-copy", "--type", "text/plain;charset=utf-8"],
        ["xclip", "-selection", "clipboard", "-in", "-target", "UTF8_STRING"],
    ]


@pytest.mark.skipif(sys.platform != "linux", reason="Linux clipboard tools")
def test_linux_paste_prefers_wayland_png(monkeypatch):
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
    monkeypatch.setenv("DISPLAY", ":0")
    data = _png()

    def run(command, **options):
        assert command == ["wl-paste", "--no-newline", "--type", "image/png"]
        assert options["stdout"] == subprocess.PIPE and options["check"]
        return subprocess.CompletedProcess(command, 0, stdout=data)

    monkeypatch.setattr(clipboard.subprocess, "run", run)
    assert clipboard.paste_image() == data
