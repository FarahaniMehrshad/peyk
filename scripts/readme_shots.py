"""Capture the four README images from the English showcase.

Run from the repo root:

    uv run python scripts/readme_shots.py

The app screenshots use GitHub Dark. Photos and stickers are drawn from the
same bytes the app shows. The theme grid is that chat once per bundled theme.
"""

from __future__ import annotations

import asyncio
import os
import sys

# The shell that launches this script often has NO_COLOR set. Textual then
# strips every theme colour, and the pictures come out grey.
os.environ.pop("NO_COLOR", None)
os.environ["COLORTERM"] = "truecolor"
os.environ["TERM"] = "xterm-256color"

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
SCRIPTS = Path(__file__).resolve().parent

# Dark themes, then light. github-dark-terminal is left out: a flat picture
# cannot show the desktop through it.
THEMES = (
    "catppuccin-mocha",
    "catppuccin-macchiato",
    "catppuccin-frappe",
    "tokyo-night",
    "tokyo-night-storm",
    "rose-pine",
    "rose-pine-moon",
    "gruvbox",
    "nord",
    "dracula",
    "one-dark-pro",
    "solarized-dark",
    "kanagawa-wave",
    "everforest-dark",
    "ayu-mirage",
    "github-dark",
    "monokai",
    "joey",
    "cyberdream",
    "catppuccin-latte",
    "tokyo-night-day",
    "rose-pine-dawn",
    "gruvbox-light",
    "solarized-light",
    "github-light",
)

# (columns, rows). The three app shots share one window; theme cells are smaller.
SIZES = {
    "chat": (148, 46, 0),
    "pictures": (148, 46, 0),
    "stickers": (148, 46, 0),
    "themes": (104, 32, 0),
}


def _stitch(cells: list[Image.Image], dest: Path) -> None:
    width = min(im.width for im in cells)
    height = min(im.height for im in cells)
    cells = [im.crop((0, 0, width, height)) for im in cells]
    label_h = 32
    gap = 16
    columns = 5
    rows = (len(cells) + columns - 1) // columns
    canvas = Image.new(
        "RGB",
        (columns * width + (columns + 1) * gap, rows * (height + label_h) + (rows + 1) * gap),
        (14, 14, 16),
    )
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.truetype(r"C:\Windows\Fonts\CascadiaMono.ttf", 20)
    for i, (name, im) in enumerate(zip(THEMES, cells, strict=True)):
        row, col = divmod(i, columns)
        x = gap + col * (width + gap)
        y = gap + row * (height + label_h + gap)
        canvas.paste(im, (x, y))
        draw.text((x, y + height + 6), name, fill=(230, 230, 230), font=font)
    dest.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(dest, optimize=True)


# The classic ANSI colours the shots use for the terminal theme, as RGB.
_ANSI = (
    (0, 0, 0), (205, 49, 49), (13, 188, 121), (229, 229, 16),
    (36, 114, 200), (188, 63, 188), (17, 168, 205), (229, 229, 229),
    (102, 102, 102), (241, 76, 76), (35, 209, 139), (245, 245, 67),
    (59, 142, 234), (214, 112, 214), (41, 184, 219), (255, 255, 255),
)
CELL = (10, 20)
_MONO = r"C:\Windows\Fonts\CascadiaMono.ttf"
_EMOJI = r"C:\Windows\Fonts\seguiemj.ttf"


def _css_rgb(value: str, fallback: tuple[int, int, int]) -> tuple[int, int, int]:
    text = value.strip()
    if text.startswith("#") and len(text) >= 7:
        hexes = text[1:7]
        return tuple(int(hexes[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]
    return fallback


def _colour(colour, fallback: tuple[int, int, int]) -> tuple[int, int, int]:
    if colour is None or getattr(colour, "is_default", False):
        return fallback
    triplet = getattr(colour, "triplet", None)
    return tuple(triplet) if triplet else fallback  # type: ignore[return-value]


# Box-drawing glyphs do not meet across a 10×20 cell, so the rules are drawn
# as lines that run to the cell edge and join the next one.
_RULES = {
    "─": "h",
    "│": "v",
    "╭": "tl",
    "╮": "tr",
    "╯": "br",
    "╰": "bl",
    "┌": "tl",
    "┐": "tr",
    "┘": "br",
    "└": "bl",
}


def _draw_rule(
    draw: ImageDraw.ImageDraw, kind: str, x: int, y: int, ink: tuple[int, int, int]
) -> None:
    x0, y0 = x * CELL[0], y * CELL[1]
    x1, y1 = x0 + CELL[0], y0 + CELL[1]
    mx, my = x0 + CELL[0] // 2, y0 + CELL[1] // 2
    if kind == "h":
        draw.line((x0, my, x1, my), fill=ink, width=2)
        return
    if kind == "v":
        draw.line((mx, y0, mx, y1), fill=ink, width=2)
        return
    arms = {
        "tl": ((mx, my, x1, my), (mx, my, mx, y1)),
        "tr": ((x0, my, mx, my), (mx, my, mx, y1)),
        "br": ((x0, my, mx, my), (mx, y0, mx, my)),
        "bl": ((mx, my, x1, my), (mx, y0, mx, my)),
    }[kind]
    for arm in arms:
        draw.line(arm, fill=ink, width=2)


def _is_emoji(text: str) -> bool:
    return any(
        0x1F000 <= code <= 0x1FAFF or 0x2600 <= code <= 0x27BF or 0x2B00 <= code <= 0x2BFF
        for code in map(ord, text)
    )


def paint(app) -> Image.Image:
    """The screen as a picture: themed text, and the real photos and stickers on top."""
    variables = app.get_css_variables()
    background = _css_rgb(variables.get("background", "#000000"), (0, 0, 0))
    foreground = _css_rgb(variables.get("foreground", "#d0d0d0"), (208, 208, 208))
    width, height = app.size
    image = Image.new("RGB", (width * CELL[0], height * CELL[1]), background)
    draw = ImageDraw.Draw(image)
    mono = ImageFont.truetype(_MONO, 15)
    emoji = ImageFont.truetype(_EMOJI, 16)
    strips = app.screen._compositor.render_strips()
    for y, strip in enumerate(strips[:height]):
        x = 0
        for segment in strip:
            cells = segment.cell_length
            if cells <= 0:
                continue
            ink = _colour(segment.style.color, foreground)
            paper = _colour(segment.style.bgcolor, background)
            draw.rectangle(
                (x * CELL[0], y * CELL[1], (x + cells) * CELL[0], (y + 1) * CELL[1]),
                fill=paper,
            )
            text = segment.text
            if text and any(ch in _RULES for ch in text):
                for ch in text:
                    kind = _RULES.get(ch)
                    if kind:
                        _draw_rule(draw, kind, x, y, ink)
                    elif ch.strip():
                        draw.text((x * CELL[0], y * CELL[1] + 2), ch, font=mono, fill=ink)
                    x += 1
            elif text and text.strip():
                if _is_emoji(text):
                    draw.text(
                        (x * CELL[0], y * CELL[1] + 1), text, font=emoji, embedded_color=True
                    )
                else:
                    draw.text((x * CELL[0], y * CELL[1] + 2), text, font=mono, fill=ink)
                    if segment.style.strike:
                        mid = y * CELL[1] + CELL[1] // 2
                        draw.line(
                            (x * CELL[0], mid, (x + cells) * CELL[0], mid), fill=ink, width=1
                        )
                x += cells
            else:
                x += cells
    _paste_pictures(image, app)
    return image


def _paste_pictures(image: Image.Image, app) -> None:
    from peyk.ui.screens.main import MainScreen
    from peyk.ui.screens.stickers import StickerPicker

    screen = app.screen
    if isinstance(screen, MainScreen):
        _paste_conversation(image, screen.conversation)
    elif isinstance(screen, StickerPicker):
        _paste_grid(image, screen.grid)


def _paste_fit(
    image: Image.Image,
    picture: Image.Image,
    x: int,
    y: int,
    cols: int,
    rows: int,
    paper: tuple[int, int, int] | None,
):
    """Draw a picture over its cells.

    Stickers are transparent. The cells underneath already hold the block
    approximation, and that would show through. Blend onto the solid colour
    behind the picture instead.
    """
    if cols <= 0 or rows <= 0:
        return
    left, top = x * CELL[0], y * CELL[1]
    fitted = picture.convert("RGBA").resize(
        (cols * CELL[0], rows * CELL[1]), Image.Resampling.LANCZOS
    )
    if paper is None:
        paper = _paper_near(image, left, top)
    flat = Image.new("RGB", fitted.size, paper)
    flat.paste(fitted, mask=fitted.getchannel("A"))
    image.paste(flat, (left, top))


def _paper_near(image: Image.Image, left: int, top: int) -> tuple[int, int, int]:
    """A pixel of the cell around a picture, not one of its block characters."""
    for px, py in ((left - 1, top + CELL[1] // 2), (left + 2, top - 1)):
        if 0 <= px < image.width and 0 <= py < image.height:
            red, green, blue = image.getpixel((px, py))[:3]
            return red, green, blue
    return 0, 0, 0


def _paste_conversation(image: Image.Image, talk) -> None:
    top, _end = talk._view
    origin_x, origin_y = talk.content_region.x, talk.content_region.y
    for block in talk._blocks:
        place = block.picture
        if place is None or place.hidden:
            continue
        sharp = talk._gallery.sharp(place.media) if talk._gallery else None
        if sharp is None:
            continue
        row = origin_y + block.start + place.line - top
        col = origin_x + 2 + place.indent
        _paste_fit(image, sharp, col, row, place.box.cols, place.box.rows, place.background)


def _paste_grid(image: Image.Image, grid) -> None:
    gallery = grid._gallery
    if gallery is None:
        return
    cols, rows = grid._cell
    for index, column, shown in grid._in_view():
        media = grid.items[index]
        sharp = gallery.sharp(media)
        box = grid._box(media)
        if sharp is None or box is None:
            continue
        left = (cols - box.cols) // 2
        top = (rows - 1 - box.rows) // 2
        col = grid.content_region.x + column * cols + left
        row = grid.content_region.y + shown * rows + top
        _paste_fit(
            image, sharp, col, row, box.cols, box.rows, grid._background(index == grid.index)
        )


async def _stage(pilot, app, shot: str) -> None:
    """Open the view this shot needs. The test driver pumps the app between pauses."""
    sys.path.insert(0, str(SCRIPTS))
    from showcase import FACES, GIF, GROUP, PHOTO, PHOTOS, SARA, STICKER

    from peyk.backend.base import Typing
    from peyk.ui.screens.main import MainScreen
    from peyk.ui.screens.stickers import StickerPicker
    from peyk.ui.widgets.pin_bar import PinBar

    main: MainScreen | None = None
    for _ in range(100):
        if isinstance(app.screen, MainScreen) and app.screen._loaded_once:
            main = app.screen
            break
        await pilot.pause(0.1)
    if main is None:
        raise RuntimeError("the main screen did not open")
    main._read_now = lambda: None  # type: ignore[method-assign]

    async def history(chat_id: int) -> None:
        for _ in range(50):
            if main.store.history(chat_id).loaded:
                return
            await pilot.pause(0.1)

    async def pin() -> None:
        bar = main.query_one(PinBar)
        for _ in range(50):
            if bar.message is not None:
                return
            await pilot.pause(0.1)

    def typing() -> None:
        app._backend.emit(Typing(GROUP, 52, "typing", "Mina K."))
        main._show_typing()

    async def chat() -> None:
        main.open_chat(SARA)
        await history(SARA)
        main.open_chat(GROUP)
        await history(GROUP)
        await pin()
        typing()
        await pilot.pause(0.2)

    if shot in ("chat", "themes", "stickers"):
        await chat()
    if shot == "pictures":
        main.open_chat(PHOTOS)
        await history(PHOTOS)
        want = {PHOTO, STICKER, GIF.id}
        for _ in range(100):
            if want <= set(main.gallery._sharp):
                break
            await pilot.pause(0.1)
        main.progress[(PHOTOS, app._backend.voice_id)] = "▶ 0:02 / 0:06"
        main.conversation.content_changed()
        await pilot.pause(0.3)
    elif shot == "stickers":
        main._file_memory["stickers"] = "set:1"
        await pilot.press("s")
        await pilot.pause(0.4)
        picker = app.screen
        if not isinstance(picker, StickerPicker):
            raise RuntimeError("the sticker picker did not open")
        want = {media.id for media in FACES}
        for _ in range(150):
            if want <= set(main.gallery._sharp):
                break
            await pilot.pause(0.1)
        picker.grid.index = 1
        picker.grid.refresh()
        picker._describe()
        await pilot.pause(0.3)


async def _shoot(shot: str, theme: str | None = None) -> Image.Image:
    sys.path.insert(0, str(SCRIPTS))
    from showcase import ShowcaseBackend

    from peyk.config import Config
    from peyk.platform.graphics import Graphics
    from peyk.platform.palette import Palette
    from peyk.ui.app import PeykApp

    cols, rows, _font = SIZES["themes" if shot == "themes" else shot]
    backend = ShowcaseBackend()
    config = Config(notifications=False, animate=False, theme=theme or "github-dark")
    palette = Palette((208, 208, 208), (0, 0, 0), _ANSI)
    graphics = Graphics(on=True, half=True, cell=CELL)
    app = PeykApp(config, None, backend=backend, graphics=graphics, palette=palette)
    async with app.run_test(size=(cols, rows)) as pilot:
        await _stage(pilot, app, shot)
        return paint(app)


async def _shoot_themes() -> list[Image.Image]:
    sys.path.insert(0, str(SCRIPTS))
    from showcase import ShowcaseBackend

    from peyk.config import Config
    from peyk.platform.graphics import Graphics
    from peyk.platform.palette import Palette
    from peyk.ui.app import PeykApp

    cols, rows, _font = SIZES["themes"]
    backend = ShowcaseBackend()
    config = Config(notifications=False, animate=False, theme=THEMES[0])
    palette = Palette((208, 208, 208), (0, 0, 0), _ANSI)
    app = PeykApp(
        config, None, backend=backend, graphics=Graphics(on=True, cell=CELL), palette=palette
    )
    cells: list[Image.Image] = []
    async with app.run_test(size=(cols, rows)) as pilot:
        await _stage(pilot, app, "themes")
        for name in THEMES:
            app.theme = name
            app.screen.refresh(layout=True)
            await pilot.pause(0.15)
            cells.append(paint(app))
            print(f"theme {name}")
    return cells


def _render() -> None:
    DOCS.mkdir(parents=True, exist_ok=True)

    async def run() -> None:
        for shot in ("chat", "pictures", "stickers"):
            image = await _shoot(shot)
            path = DOCS / f"{shot}.png"
            image.save(path, optimize=True)
            print(f"{path.name}: {image.size[0]}x{image.size[1]}")
        _stitch(await _shoot_themes(), DOCS / "themes.png")
        print("themes.png written")

    asyncio.run(run())


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "one":

        async def _one() -> None:
            name = sys.argv[2]
            if name == "themes":
                _stitch(await _shoot_themes(), DOCS / "themes.png")
                print("themes.png written")
                return
            image = await _shoot(name)
            path = DOCS / f"{name}.png"
            image.save(path, optimize=True)
            print(f"{path.name}: {image.size[0]}x{image.size[1]}")

        asyncio.run(_one())
    else:
        _render()
