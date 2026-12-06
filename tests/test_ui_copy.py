"""Drag over message text and copy the corresponding source text."""

from driver import run
from peyk.backend import sample
from peyk.models import Span
from peyk.ui.widgets.conversation import Conversation


def where(d, text, offset=0):
    return next((line.index(text) + offset, y) for y, line in enumerate(d.said()) if text in line)


async def drag(d, start, end):
    assert await d.pilot.mouse_down(Conversation, offset=start)
    assert await d.pilot.hover(Conversation, offset=end)
    assert await d.pilot.mouse_up(Conversation, offset=end)
    await d.settle()


async def test_drag_text_to_copy_without_opening_a_link(copied, launched):
    async with run() as d:
        await d.open(sample.PHOTOS)
        link = "https://example.com/a"
        await drag(d, where(d, link, 15), where(d, link, 8))
        assert launched == []
        assert d.talk.selected_text == "example."
        x, y = where(d, link, 8)
        style = d.talk.get_component_rich_style("msg--text-selection")
        assert next(iter(d.talk.render_line(y).crop(x, x + 1))).style.bgcolor == style.bgcolor
        await d.press("ctrl+c")
        assert copied == ["example."]

        assert await d.pilot.click(Conversation, offset=where(d, link))
        await d.press("y")
        assert launched == [link]
        assert copied[-1] == d.talk.selected_message.text


async def test_drag_across_a_wrap_and_a_newline(copied):
    async with run(size=(70, 30)) as d:
        await d.open(sample.PHOTOS)
        text = "start " + "word " * 12 + "end\nnext line"
        d.backend.receive(sample.PHOTOS, text)
        await d.settle()
        await drag(d, where(d, "start", 2), where(d, "next", 2))
        await d.press("y")
        assert copied == [text[2 : text.index("next") + 3]]
        await d.open(sample.SARA)
        assert d.talk.selected_text == ""


async def test_drag_reordered_text_copies_in_original_order(copied):
    async with run() as d:
        await d.open(sample.PHOTOS)
        text = "אבגדה"
        d.backend.receive(sample.PHOTOS, text, spans=(Span(1, 4, "bold"),))
        await d.settle()
        await drag(d, where(d, "דג"), where(d, "דג", 1))
        await d.press("y")
        assert copied == ["גד"]
