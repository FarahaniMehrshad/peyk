"""Which animated format WezTerm plays cleanly over a transparent background.

Run inside WezTerm:  uv run python spikes/animation_formats.py
Shows the same ball moving across a transparent picture as animated WebP, GIF (each frame
disposed to the background) and APNG, then the same three flattened onto black. A format that
leaves a trail of earlier balls is no good for stickers.
"""

import base64
import io
import sys

from PIL import Image, ImageDraw

COLS, ROWS = 20, 5
SIZE = (200, 100)
FRAMES = 24


def frames(background: tuple[int, int, int, int]) -> list[Image.Image]:
    found = []
    for i in range(FRAMES):
        frame = Image.new("RGBA", SIZE, background)
        draw = ImageDraw.Draw(frame)
        x = (SIZE[0] - SIZE[1] // 2) * i // (FRAMES - 1)
        draw.ellipse((x, SIZE[1] // 4, x + SIZE[1] // 2, SIZE[1] * 3 // 4), fill=(240, 120, 40, 255))
        found.append(frame)
    return found


def encoded(kind: str, pictures: list[Image.Image]) -> bytes:
    out = io.BytesIO()
    first, rest = pictures[0], pictures[1:]
    if kind == "WEBP":
        first.save(out, "WEBP", save_all=True, append_images=rest, duration=60, loop=0,
                   lossless=True)
    elif kind == "GIF":
        first.save(out, "GIF", save_all=True, append_images=rest, duration=60, loop=0,
                   disposal=2, transparency=0, optimize=False)
    else:
        first.save(out, "PNG", save_all=True, append_images=rest, duration=60, loop=0,
                   disposal=1, blend=0)
    return out.getvalue()


def osc1337(data: bytes) -> str:
    args = f"inline=1;size={len(data)};width={COLS};height={ROWS};preserveAspectRatio=0"
    return f"\x1b]1337;File={args}:{base64.b64encode(data).decode()}\x07"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    out = ["\x1b[2J\x1b[H"]
    for row, background in ((1, (0, 0, 0, 0)), (ROWS + 3, (0, 0, 0, 255))):
        pictures = frames(background)
        for col, kind in ((1, "WEBP"), (COLS + 3, "GIF"), (2 * COLS + 5, "APNG")):
            data = encoded(kind, pictures)
            label = f"{kind} {'clear' if background[3] == 0 else 'black'} {len(data)} B"
            out.append(f"\x1b[{row};{col}H{label}\x1b[{row + 1};{col}H{osc1337(data)}")
    out.append(f"\x1b[{2 * ROWS + 6};1H")
    sys.stdout.write("".join(out))
    sys.stdout.flush()
    input()


if __name__ == "__main__":
    main()
