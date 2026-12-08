"""The theme's colours, used across the screen: names, keys, tabs, the status bar."""

import pytest
from textual.color import Color

from driver import run
from peyk.backend.base import Link
from peyk.config import Config
from peyk.ui.screens.help import HelpScreen
from peyk.ui.widgets.hints import KEY_STYLE, keyed
from peyk.ui.widgets.status import StatusBar
from peyk.ui.widgets.strips import person_colour
from peyk.ui.widgets.tabs import TabBar


def keys_in(hints):
    content = keyed(hints)
    return [
        content.plain[span.start : span.end] for span in content.spans if span.style == KEY_STYLE
    ]


@pytest.mark.parametrize(
    ("hints", "keys"),
    [
        ("j/k move  Enter choose  Esc cancel", ["j/k", "Enter", "Esc"]),
        ("n or Esc: cancel", ["n", "Esc"]),
        ("Enter: next / save    Up, Down: move    Ctrl+Q: quit", ["Enter", "Up", "Down", "Ctrl+Q"]),
        ("h/j/k/l move  / find  F1 keys  PgUp/PgDn page", ["h/j/k/l", "/", "F1", "PgUp/PgDn"]),
        ("Change keys in config.toml, under [keys]", []),  # a sentence, not a key
        ("Enter", []),  # nothing said about it
    ],
)
def test_keys_in_hints_are_picked_out(hints, keys):
    assert keys_in(hints) == keys
    assert keyed(hints).plain == hints


def colour(d, name):
    return Color.parse(d.app.theme_variables[name]).rgb


def colours(strip, text):
    """The colours `text` is written in on a line."""
    return {s.style.color.triplet for s in strip if text in s.text and s.style and s.style.color}


async def test_each_chat_has_its_persons_colour():
    async with run(config=Config(theme="catppuccin-mocha")) as d:
        listed = d.screen.chat_list
        seen = set()
        for row, chat in enumerate(listed.chats):
            if not chat.title.isascii():  # drawn reordered
                continue
            (written,) = colours(listed.render_line(row * 2), chat.title[:4])
            meant = listed.get_component_rich_style(f"chatlist--{person_colour(chat.id)}")
            assert written == meant.color.triplet
            seen.add(tuple(written))
        assert len(seen) > 2
        for i in range(5):  # the theme's own; the sixth is the text colour
            painted = listed.get_component_rich_style(f"chatlist--sender-{i}").color.triplet
            assert tuple(painted) == colour(d, f"sender-{i}")


async def test_the_status_bar_and_its_keys_are_in_the_theme_colours():
    async with run(config=Config(theme="rose-pine")) as d:
        bar = d.screen.query_one(StatusBar)
        line = bar.render_line(0)
        assert {tuple(c) for c in colours(line, "●")} == {colour(d, "success")}
        assert colour(d, "accent") in {tuple(c) for c in colours(line, "F1")}
        d.backend.set_link(Link.OFFLINE)
        await d.settle()
        assert {tuple(c) for c in colours(bar.render_line(0), "○")} == {colour(d, "error")}


async def test_the_open_tab_is_filled_with_the_primary_colour():
    async with run(config=Config(theme="dracula")) as d:
        folders = d.screen.query_one("#folders", TabBar)
        active = next(tab for tab in folders.tabs if tab.id == folders.active)
        painted = {
            s.style.bgcolor.triplet for s in folders.render_line(0) if active.title in s.text
        }
        assert {tuple(c) for c in painted} == {colour(d, "primary")}


async def test_the_help_page_is_in_the_theme_colours():
    async with run(config=Config(theme="gruvbox")) as d:
        await d.press("f1")
        assert isinstance(d.app.screen, HelpScreen)
        await d.settle()
        strips = d.app.screen._compositor.render_strips()
        used = {
            tuple(s.style.color.triplet)
            for strip in strips
            for s in strip
            if s.style and s.style.color and s.style.color.triplet
        }
        assert {colour(d, "primary"), colour(d, "accent")} <= used
