"""Put text on the desktop clipboard, and take a picture off it."""

from __future__ import annotations

import io
import os
import struct
import subprocess
import sys
import time

_UNICODE_TEXT = 13
_DIB = 8
_MOVEABLE = 2
_PNG = b"\x89PNG\r\n\x1a\n"
COPY_FAILED = "Could not copy to the system clipboard."


def _linux_clipboard(text: str | None = None) -> bytes | None:
    writing = text is not None
    data = text.encode("utf-8") if writing else None
    commands = []
    if os.environ.get("WAYLAND_DISPLAY"):
        commands.append(
            ["wl-copy", "--type", "text/plain;charset=utf-8"]
            if writing
            else ["wl-paste", "--no-newline", "--type", "image/png"]
        )
    if os.environ.get("DISPLAY"):
        commands.append(
            ["xclip", "-selection", "clipboard", "-in" if writing else "-out",
             "-target", "UTF8_STRING" if writing else "image/png"]  # fmt: skip
        )
    for command in commands:
        try:
            result = subprocess.run(
                command,
                input=data,
                stdout=subprocess.DEVNULL if writing else subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=1,
                check=True,
            )
        except (OSError, subprocess.SubprocessError):
            continue
        if writing:
            return b""
        if result.stdout.startswith(_PNG):
            return result.stdout
    return None


def copy(text: str) -> bool:
    """Return whether text was copied to the system clipboard."""
    if sys.platform == "linux":
        return _linux_clipboard(text) is not None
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
    """A PNG from the clipboard, or None if there is no supported picture."""
    if sys.platform == "linux":
        return _linux_clipboard()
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
            if fmt == png_format and raw.startswith(_PNG):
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
