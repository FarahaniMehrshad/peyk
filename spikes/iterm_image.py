"""Pictures in this terminal: Sixel as Peyk draws it now, next to the iTerm2 protocol.

Run inside WezTerm (and Windows Terminal, to compare):  uv run python spikes/iterm_image.py
Shows: a gradient with soft transparent edges as Sixel and as OSC 1337, then an animated WebP.
"""

import base64
import io
import sys

from PIL import Image, ImageDraw

from peyk import images
from peyk.platform import graphics

COLS, ROWS = 24, 8


def enable_vt() -> None:
    if sys.platform == "win32":
        from ctypes import byref, c_ulong, windll

        handle = windll.kernel32.GetStdHandle(-11)
        mode = c_ulong()
        windll.kernel32.GetConsoleMode(handle, byref(mode))
        windll.kernel32.SetConsoleMode(handle, mode.value | 0x0004)  # VT processing


def test_picture(size: tuple[int, int]) -> Image.Image:
    """Smooth colour gradient (shows banding and dither) with a soft-edged transparent hole."""
    width, height = size
    radius, soft = height / 4, height / 4  # hole, then alpha rises over `soft` pixels
    picture = Image.new("RGBA", size)
    pixels = picture.load()
    for x in range(width):
        for y in range(height):
            distance = ((x - width / 2) ** 2 + (y - height / 2) ** 2) ** 0.5
            alpha = round(255 * min(1.0, max(0.0, (distance - radius) / soft)))
            pixels[x, y] = (255 * x // width, 255 * y // height, 160, alpha)
    return picture


def osc1337(data: bytes, cols: int, rows: int) -> str:
    args = f"inline=1;size={len(data)};width={cols};height={rows};preserveAspectRatio=0"
    return f"\x1b]1337;File={args}:{base64.b64encode(data).decode()}\x07"


def png(picture: Image.Image) -> bytes:
    out = io.BytesIO()
    picture.save(out, "PNG")
    return out.getvalue()


def animated_webp(size: tuple[int, int]) -> bytes:
    frames = []
    for i in range(24):
        frame = Image.new("RGBA", size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(frame)
        x = (size[0] - size[1] // 2) * i // 23
        draw.ellipse((x, size[1] // 4, x + size[1] // 2, size[1] * 3 // 4), fill=(240, 120, 40, 255))
        frames.append(frame)
    out = io.BytesIO()
    frames[0].save(out, "WEBP", save_all=True, append_images=frames[1:], duration=60, loop=0)
    return out.getvalue()


def main() -> None:
    found = graphics.detect("auto")
    enable_vt()
    cell = found.cell
    size = (COLS * cell[0], ROWS * cell[1])
    picture = test_picture(size)
    box = images.Box(COLS, ROWS)

    print("\x1b[2J\x1b[H", end="")
    print(f"Terminal says Sixel: {found.sixel}, cell {cell[0]}x{cell[1]} px\n")
    print("1. Sixel, as Peyk draws it today (256 colours, alpha cut at 127):")
    print(images.sixel(picture, box, cell, None, 0, ROWS), end="")
    print("\n" * (ROWS - 1))
    print("2. iTerm2 protocol, PNG with real alpha (blank here = not supported):")
    sys.stdout.write(osc1337(png(picture), COLS, ROWS))
    print("\n")
    print("3. iTerm2 protocol, animated WebP (the dot should move):")
    sys.stdout.write(osc1337(animated_webp((COLS * cell[0], 2 * cell[1])), COLS, 2))
    print("\n")
    sys.stdout.flush()
    input("Enter to close")


if __name__ == "__main__":
    main()
