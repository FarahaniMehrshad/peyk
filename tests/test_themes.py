"""Taking over the colours of the terminal."""

from dataclasses import replace

import pytest
from PIL import Image
from textual.color import Color

from driver import run
from peyk import config as configuration
from peyk import images
from peyk.backend import sample
from peyk.backend.fake import FakeBackend
from peyk.config import Config, save_setting
from peyk.images import Box
from peyk.platform import palette as palette_module
from peyk.platform.graphics import Graphics
from peyk.platform.palette import Palette, contrast, parse, readable
from peyk.ui.app import PeykApp
from peyk.ui.themes import ThemeError, load_themes, terminal_theme, theme_from_json
from peyk.ui.widgets.status import StatusBar


def rgb(*values):
    return tuple(((v >> 16) & 255, (v >> 8) & 255, v & 255) for v in values)


VINTAGE = Palette((0xC0, 0xC0, 0xC0), None, rgb(
    0x000000, 0x800000, 0x008000, 0x808000, 0x000080, 0x800080, 0x008080, 0xC0C0C0,
    0x808080, 0xFF0000, 0x00FF00, 0xFFFF00, 0x0000FF, 0xFF00FF, 0x00FFFF, 0xFFFFFF,
))  # fmt: skip
CAMPBELL = Palette((0xCC, 0xCC, 0xCC), (0x0C, 0x0C, 0x0C), rgb(
    0x0C0C0C, 0xC50F1F, 0x13A10E, 0xC19C00, 0x0037DA, 0x881798, 0x3A96DD, 0xCCCCCC,
    0x767676, 0xE74856, 0x16C60C, 0xF9F1A5, 0x3B78FF, 0xB4009E, 0x61D6D6, 0xF2F2F2,
))  # fmt: skip
POWERSHELL = replace(CAMPBELL, background=(0x01, 0x24, 0x56))
LIGHT = Palette((0x58, 0x60, 0x69), (0xF6, 0xF8, 0xFA), rgb(
    0x24292E, 0xD73A49, 0x22863A, 0xB08800, 0x0366D6, 0x6F42C1, 0x1B7C83, 0x6A737D,
    0x586069, 0xCB2431, 0x28A745, 0xDBAB09, 0x2188FF, 0x8A63D2, 0x3192AA, 0x959DA5,
))  # fmt: skip
RETROWAVE = Palette((0x46, 0xBD, 0xFF), (0x07, 0x08, 0x25), rgb(
    0x181A1F, 0xFF16B0, 0x929292, 0xFCEE54, 0x46BDFF, 0xFF92DF, 0xDF81FC, 0xFFFFFF,
    0xFF16B0, 0xF85353, 0xFCEE54, 0xFFFFFF, 0x46BDFF, 0xFF92DF, 0xFF901F, 0xFFFFFF,
))  # fmt: skip
SCHEMES = [VINTAGE, CAMPBELL, POWERSHELL, LIGHT, RETROWAVE]


def reply(palette):
    def one(colour):
        return "/".join(f"{v:02x}{v:02x}" for v in colour)

    parts = [f"\x1b]10;rgb:{one(palette.foreground)}\x1b\\"]
    if palette.background:
        parts.append(f"\x1b]11;rgb:{one(palette.background)}\x1b\\")
    parts += [f"\x1b]4;{i};rgb:{one(c)}\x1b\\" for i, c in enumerate(palette.colours)]
    return "".join(parts) + "\x1b[?61;4c"


@pytest.mark.parametrize("palette", SCHEMES)
def test_the_terminals_reply_is_understood(palette):
    assert parse(reply(palette)) == palette


@pytest.mark.parametrize(
    "sequence", ["", "\x1b[?61c", "\x1b]10;rgb:zz/00/00\x1b\\", "\x1b]10;rgb:ffff/ffff\x1b\\"]
)
def test_no_or_odd_replies(sequence):
    assert parse(sequence) is None


def test_short_values_and_other_terminators():
    text = reply(VINTAGE).replace("\x1b\\", "\x07").replace("rgb:c0c0/c0c0/c0c0", "rgb:f/0/80")
    assert parse(text).foreground == (255, 0, 128)


def test_trouble_while_asking_is_not_fatal(monkeypatch):
    monkeypatch.setattr(palette_module.sys, "__stdout__", None)
    assert palette_module.query() is None


def test_light_and_dark():
    assert [p.dark for p in SCHEMES] == [True, True, True, False, True]


def values(palette):
    theme = terminal_theme(palette)
    found = {name: getattr(theme, name) for name in ("primary", "secondary", "accent", "warning",
                                                     "error", "success")}  # fmt: skip
    found |= {k: v for k, v in theme.variables.items() if k in ("text-muted", "surface", "panel")}
    return found | {f"sender-{i}": theme.variables[f"sender-{i}"] for i in range(5)}


@pytest.mark.parametrize("palette", SCHEMES)
def test_everything_is_readable(palette):
    for name, value in values(palette).items():
        if name not in ("surface", "panel"):
            assert contrast(Color.parse(value).rgb, palette.base) >= 4.5, name
    raised = Color.parse(values(palette)["surface"]).rgb
    assert contrast(raised, palette.base) > 1.05  # selected lines stand out
    assert contrast(palette.foreground, raised) > 2.5  # and can be read
    theme = terminal_theme(palette)
    badge = Color.parse(theme.variables["on-primary"]).rgb
    assert contrast(badge, Color.parse(theme.primary).rgb) > 4


def test_colours_that_are_fine_are_left_alone():
    assert readable((0, 255, 255), (0, 0, 0)) == (0, 255, 255)
    assert terminal_theme(VINTAGE).primary == "#00ffff"
    assert terminal_theme(CAMPBELL).warning == "#f9f1a5"


@pytest.mark.parametrize("palette", [None, *SCHEMES])
async def test_the_background_is_the_terminals_own(palette):
    async with run(palette=palette) as d:
        await d.open(sample.BOT)
        strips = d.app.screen._compositor.render_strips()
        painted = {
            s.style.bgcolor
            for strip in strips[:-1]  # the last one is the status bar
            for s in strip
            if s.style and s.style.bgcolor and not s.style.bgcolor.is_default
        }
        # The chosen chat; badges and active tabs, dimmed on the quiet side and not.
        assert len(painted) <= 3
        assert sum(
            s.cell_length
            for strip in strips[:-1]
            for s in strip
            if s.style and s.style.bgcolor and not s.style.bgcolor.is_default
        ) < 200  # fmt: skip


@pytest.mark.parametrize("name", ["github-dark-terminal", "catppuccin-mocha", "terminal"])
async def test_the_quiet_side_dims_all_its_text(name):
    # The terminal's own colour cannot be dimmed, so no text on the quiet side may be in it.
    async with run(config=Config(theme=name), palette=VINTAGE) as d:
        await d.open(sample.BOT)
        for quiet in (d.screen.chat_list, d.talk):
            region = quiet.content_region
            strips = d.app.screen._compositor.render_strips()
            sharp = {
                s.text.strip()
                for strip in strips[region.y : region.bottom]
                for s in strip.crop(region.x, region.right)
                if s.text.strip() and s.style and s.style.color and s.style.color.is_default
            }
            assert not sharp, sharp
            await d.press("h")


@pytest.mark.parametrize("name", ["github-dark-terminal", "catppuccin-mocha"])
async def test_emoji_fade_with_the_quiet_side(name):
    # Colour emoji ignore the text colour; the faint attribute is what dims them.
    def emoji(widget):
        region = widget.content_region
        strips = d.app.screen._compositor.render_strips()
        return {
            mark: s.text == mark and bool(s.style and s.style.dim and s.style.color is None)
            for strip in strips[region.y : region.bottom]
            for s in strip.crop(region.x, region.right)
            for mark in ("\U0001f64f", "\u2600\ufe0f")
            if mark in s.text
        }

    async with run(config=Config(theme=name), palette=VINTAGE) as d:
        await d.open(sample.BOT)
        assert emoji(d.screen.chat_list) == {"\U0001f64f": True, "\u2600\ufe0f": True}
        assert emoji(d.talk) == {"\u2600\ufe0f": False}
        await d.press("h")
        assert emoji(d.screen.chat_list) == {"\U0001f64f": False, "\u2600\ufe0f": False}
        assert emoji(d.talk) == {"\u2600\ufe0f": True}


@pytest.mark.parametrize(
    "name",
    [
        "terminal",
        "catppuccin-mocha",
        "dracula",
        "one-dark-pro",
        "nord",
        "solarized-light",
        "catppuccin-latte",
        "rose-pine",
    ],
)
async def test_every_screen_works_in_every_theme(name):
    async with run(config=Config(theme=name), palette=VINTAGE) as d:
        assert d.app.theme == name
        await d.open(sample.PHOTOS)
        for key in ("f1", "slash", "colon", "p", "a"):
            await d.press(key)
            assert d.text().strip()
            await d.press("escape")
            await d.press("escape")


@pytest.mark.parametrize("key", ["m", "s", "f1", "slash"])
async def test_popups_leave_the_chats_visible_in_the_terminals_colours(key):
    # The terminal's own colours cannot be dimmed, so a popup that tried would blank the screen.
    async with run(config=Config(theme="terminal"), palette=VINTAGE) as d:
        await d.open(sample.PHOTOS)
        name = d.lines()[2][:20]
        assert name.strip("│ ")
        await d.press(key)
        assert d.lines()[2][:20] == name


async def test_an_unknown_theme_falls_back():
    app = PeykApp(Config(theme="nonsense"), None, backend=FakeBackend(), palette=VINTAGE)
    async with app.run_test() as pilot:
        await pilot.pause()
        assert app.theme == "terminal"


async def test_only_peyk_themes_are_registered():
    async with run(palette=VINTAGE) as d:
        names = set(d.app.available_themes)
        assert "terminal" in names and "dracula" in names and "one-dark-pro" in names
        assert "textual-dark" not in names and "ansi-dark" not in names


# -- JSON themes


def test_a_json_theme_is_read():
    theme = theme_from_json({
        "name": "arctic",
        "dark": True,
        "primary": "#88c0d0",
        "secondary": "#81a1c1",
        "muted": "#4c566a",
        "on_primary": "#2e3440",
        "edge": "#88c0d0",
        "bar": "#3b4252",
        "senders": ["#a3be8c", "#8fbcbb", "#ebcb8b", "#b48ead", "#5e81ac"],
    })
    assert theme.name == "arctic" and theme.primary == "#88c0d0"
    assert theme.variables["text-muted"] == "#4c566a"
    assert theme.variables["sender-0"] == "#a3be8c"
    assert theme.variables["on-primary"] == "#2e3440"


@pytest.mark.parametrize(
    ("data", "said"),
    [
        ({}, "name"),
        ({"name": "x", "dark": True}, "primary"),
        ({"name": "terminal", "dark": True, "primary": "#fff"}, "reserved"),
        ({"name": "x", "dark": True, "primary": "#fff", "senders": ["#a"]}, "senders"),
    ],
)
def test_bad_json_themes(data, said):
    with pytest.raises(ThemeError, match=said):
        theme_from_json(data)


def test_bundled_themes_load():
    found = load_themes()
    assert set(found) >= {
        "catppuccin-mocha", "dracula", "one-dark-pro", "nord", "gruvbox",
        "tokyo-night", "monokai", "solarized-dark", "solarized-light", "joey",
        "cyberdream", *PALETTES,
    }


# Palettes as Calinator has them, names and text made readable where they were not.
PALETTES = (
    "catppuccin-macchiato", "catppuccin-frappe", "catppuccin-latte", "tokyo-night-storm",
    "tokyo-night-day", "rose-pine", "rose-pine-moon", "rose-pine-dawn", "gruvbox-light",
    "kanagawa-wave", "everforest-dark", "ayu-mirage", "github-dark", "github-light",
)  # fmt: skip


@pytest.mark.parametrize("name", PALETTES)
def test_palette_themes_can_be_read(name):
    theme = load_themes()[name]
    colour = {key: Color.parse(value).rgb for key, value in theme.variables.items()}
    background = Color.parse(theme.background).rgb
    assert contrast(Color.parse(theme.foreground).rgb, background) >= 4.5
    senders = [colour[f"sender-{i}"] for i in range(5)]
    assert len(set(senders)) == 5
    assert all(contrast(sender, background) >= 4.5 for sender in senders)
    assert contrast(colour["text-muted"], background) >= 3
    assert contrast(colour["on-primary"], Color.parse(theme.primary).rgb) >= 3  # the chosen line


def test_a_user_theme_overrides_a_bundled_one(tmp_path):
    folder = tmp_path / "themes"
    folder.mkdir()
    (folder / "dracula.json").write_text(
        '{"name": "dracula", "dark": true, "primary": "#abcdef"}', encoding="utf-8"
    )
    (folder / "mine.json").write_text(
        '{"name": "mine", "dark": false, "primary": "#112233", "background": "#ffffff"}',
        encoding="utf-8",
    )
    (folder / "broken.json").write_text("{", encoding="utf-8")
    found = load_themes(folder)
    assert found["dracula"].primary == "#abcdef"
    assert found["mine"].name == "mine" and not found["mine"].dark
    assert "broken" not in found


def test_theme_is_saved_in_config(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text('[appearance]\ntheme = "terminal"   # mine\n', encoding="utf-8")
    save_setting(path, "appearance", "theme", "dracula")
    assert path.read_text(encoding="utf-8") == '[appearance]\ntheme = "dracula"   # mine\n'
    assert configuration.load(path).theme == "dracula"


# -- :theme


async def test_theme_command_opens_picker_and_switches(tmp_path):
    from peyk.ui.screens.theme_picker import ThemePicker

    path = tmp_path / "config.toml"
    path.write_text('[appearance]\ntheme = "terminal"\n', encoding="utf-8")
    async with run(config=Config(theme="terminal"), palette=VINTAGE) as d:
        d.screen._config_path = path
        await d.press(":", *"theme", "enter")
        assert isinstance(d.app.screen, ThemePicker)
        assert "dracula" in d.text() and "• terminal" in d.text()
        await d.press("escape")
        assert not isinstance(d.app.screen, ThemePicker)

        await d.press(":", *"theme", "enter")
        names = sorted(d.app.available_themes)
        steps = names.index("dracula") - names.index("terminal")
        for _ in range(abs(steps)):
            await d.press("j" if steps > 0 else "k")
        await d.press("enter")
        assert d.app.theme == "dracula"
        assert d.screen.query_one(StatusBar).notice == "Theme dracula, also next time."
        assert configuration.load(path).theme == "dracula"

        await d.press(":", *"theme dracula", "enter")
        assert d.screen.query_one(StatusBar).notice == "Theme is already dracula."
        await d.press(":", *"theme no-such", "enter")
        assert d.screen.query_one(StatusBar).notice == "No theme 'no-such'."


async def test_theme_picker_digit_shortcut():
    from peyk.ui.screens.theme_picker import ThemePicker

    async with run(config=Config(theme="terminal"), palette=VINTAGE) as d:
        await d.press(":", *"theme", "enter")
        assert isinstance(d.app.screen, ThemePicker)
        names = sorted(d.app.available_themes)
        await d.press(str(names.index("dracula") + 1))
        assert d.app.theme == "dracula"
        assert d.screen.query_one(StatusBar).notice == "Theme dracula until Peyk ends."


async def test_the_theme_list_follows_the_choice():
    """More themes than the list has rows: the chosen one stays in view."""
    from peyk.ui.screens.theme_picker import ThemePicker

    async with run(config=Config(theme="terminal"), palette=VINTAGE) as d:
        await d.press(":", *"theme", "enter")
        picker = d.app.screen
        assert isinstance(picker, ThemePicker)
        shown = picker.query_one("#theme-list")
        assert len(picker._names) > shown.region.height
        await d.press("G")
        last = picker.query_one(f"#theme-{len(picker._names) - 1}")
        assert shown.region.contains_region(last.region)
        await d.press("g")
        assert shown.region.contains_region(picker.query_one("#theme-0").region)
        await d.press("enter")
        assert d.app.theme == sorted(d.app.available_themes)[0]


async def test_theme_without_config_path():
    async with run(config=Config(theme="terminal"), palette=VINTAGE) as d:
        await d.press(":", *"theme nord", "enter")
        assert d.app.theme == "nord"
        assert d.screen.query_one(StatusBar).notice == "Theme nord until Peyk ends."


# -- transparent pictures on a background we do not know


def half_transparent():
    image = Image.new("RGBA", (40, 40), (0, 0, 0, 0))
    image.paste((255, 0, 0, 255), (0, 0, 20, 40))
    return image


@pytest.mark.parametrize("half", [True, False])
def test_transparent_cells_are_left_to_the_terminal(half):
    rows = images.blocks(half_transparent(), Box(4, 2), None, half)
    for row in rows:
        cells = [(c, s.style) for s in row for c in s.text]
        assert len(cells) == 4
        assert cells[0][1].bgcolor and cells[0][1].bgcolor.triplet == (255, 0, 0)
        assert cells[3][1].bgcolor is None and cells[3][0] == " "


def test_transparent_sixels():
    data = images.sixel(half_transparent(), Box(4, 2), (10, 20), None, 0, 2)
    assert data.startswith("\x1bP0;1;")  # leaves what is under transparent pixels
    data = images.sixel(half_transparent(), Box(4, 2), (10, 20), (0, 0, 0), 0, 2)
    assert data.startswith("\x1bP0;0;")


async def test_stickers_with_sixels_have_no_partial_cells_under_them():
    async with run(
        size=(120, 60), palette=VINTAGE, graphics=Graphics(sixel=True, half=False)
    ) as d:
        await d.open(sample.PHOTOS)
        await d.settle(0.5)
        sticker = next(m for m in d.talk.messages if m.media and m.media.id == 24)  # a still one
        rows = d.screen.gallery.blocks(sticker.media, Box(12, 6), None)
        first = rows[0][0]
        assert first.style is None or first.style.bgcolor is None  # its corner


async def test_switching_theme_draws_the_messages_again():
    """They kept the old theme's colours until something else changed in the chat."""
    from peyk.ui.widgets.conversation import Conversation

    async with run(config=Config(theme="catppuccin-latte"), palette=VINTAGE) as d:
        await d.open(sample.PHOTOS)
        shown = d.app.screen.query_one(Conversation)

        def backgrounds():
            return {
                segment.style.bgcolor.triplet.hex
                for y in range(shown.size.height)
                for segment in shown.render_line(y)
                if segment.style and segment.style.bgcolor and segment.style.bgcolor.triplet
            }

        assert "#eff1f5" in backgrounds()
        await d.press(":", *"theme rose-pine", "enter")
        assert d.app.theme == "rose-pine"
        assert "#eff1f5" not in backgrounds()
