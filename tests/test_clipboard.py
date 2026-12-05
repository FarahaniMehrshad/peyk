"""Clipboard helpers: text copy is stubbed in conftest; image paste is unit-tested here."""

import io
import struct

from PIL import Image

from peyk.platform import clipboard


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
