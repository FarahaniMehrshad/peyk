"""Windows clipboard: put text on it, and take a picture off it."""

from __future__ import annotations

import io
import struct
import sys
import time

_UNICODE_TEXT = 13
_DIB = 8
_MOVEABLE = 2


def copy(text: str) -> bool:
    """False if another program holds the clipboard, or this is not Windows."""
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32")
    kernel32 = ctypes.WinDLL("kernel32")
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    user32.SetClipboardData.restype = wintypes.HANDLE
    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = wintypes.LPVOID
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalFree.argtypes = [wintypes.HGLOBAL]

    data = text.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-16-le") + b"\0\0"
    for _ in range(5):
        if user32.OpenClipboard(None):
            break
        time.sleep(0.02)
    else:
        return False
    try:
        handle = kernel32.GlobalAlloc(_MOVEABLE, len(data))
        if not handle:
            return False
        ctypes.memmove(kernel32.GlobalLock(handle), data, len(data))
        kernel32.GlobalUnlock(handle)
        user32.EmptyClipboard()
        if not user32.SetClipboardData(_UNICODE_TEXT, handle):
            kernel32.GlobalFree(handle)  # on success Windows owns it
            return False
        return True
    finally:
        user32.CloseClipboard()


def paste_image() -> bytes | None:
    """A PNG from the clipboard, or None if there is no picture (or not Windows)."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32")
    kernel32 = ctypes.WinDLL("kernel32")
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
    user32.GetClipboardData.argtypes = [wintypes.UINT]
    user32.GetClipboardData.restype = wintypes.HANDLE
    user32.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]
    user32.RegisterClipboardFormatW.restype = wintypes.UINT
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = wintypes.LPVOID
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalSize.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalSize.restype = ctypes.c_size_t

    png_format = user32.RegisterClipboardFormatW("PNG")
    for _ in range(5):
        if user32.OpenClipboard(None):
            break
        time.sleep(0.02)
    else:
        return None
    try:
        for fmt in (png_format, _DIB):
            if not user32.IsClipboardFormatAvailable(fmt):
                continue
            handle = user32.GetClipboardData(fmt)
            if not handle:
                continue
            pointer = kernel32.GlobalLock(handle)
            if not pointer:
                continue
            try:
                raw = ctypes.string_at(pointer, kernel32.GlobalSize(handle))
            finally:
                kernel32.GlobalUnlock(handle)
            if fmt == png_format and raw[:8] == b"\x89PNG\r\n\x1a\n":
                return raw
            if fmt == _DIB:
                return _dib_to_png(raw)
        return None
    finally:
        user32.CloseClipboard()


def _dib_to_png(dib: bytes) -> bytes | None:
    """CF_DIB is a BITMAPINFO plus pixels; wrap it as a BMP for Pillow."""
    if len(dib) < 40:
        return None
    header = struct.unpack_from("<IiiHHIIiiII", dib)
    info_size, width, height, planes, bits, compression = header[:6]
    if info_size < 40 or planes != 1 or width == 0 or height == 0:
        return None
    # BITFIELDS stores three masks after the info header.
    masks = 12 if compression == 3 and info_size == 40 else 0
    offset = 14 + info_size + masks
    bmp = struct.pack("<2sIHHI", b"BM", 14 + len(dib), 0, 0, offset) + dib
    try:
        from PIL import Image

        out = io.BytesIO()
        with Image.open(io.BytesIO(bmp)) as image:
            image.save(out, "PNG")
        return out.getvalue()
    except Exception:
        return None
