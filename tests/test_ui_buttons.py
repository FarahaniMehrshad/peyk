"""Inline bot buttons under messages."""

from dataclasses import replace

from driver import run
from peyk.backend import sample
from peyk.backend.base import BackendError, ErrorKind, MessageAdded, MessageChanged
from peyk.models import Button, ButtonResult, ReplyKeyboard, State
from peyk.ui.screens.button_picker import ButtonPicker
from peyk.ui.screens.confirm import ChoiceScreen
from peyk.ui.widgets.bot_keyboard import BotKeyboard
from peyk.ui.widgets.conversation import Conversation
from peyk.ui.widgets.results import ResultList
from peyk.ui.widgets.status import StatusBar


def notice(d):
    return d.screen.query_one(StatusBar).notice


def calls(d, name):
    return [argument for method, argument in d.backend.calls if method == name]


def where(d, text, nth=0):
    found = [(line.index(text), y) for y, line in enumerate(d.said()) if text in line]
    assert found, text
    return found[nth]


async def click(d, text, offset=1, nth=0):
    x, y = where(d, text, nth)
    await d.pilot.click(Conversation, offset=(x + offset, y))
    await d.settle()


async def test_buttons_are_shown_under_the_message():
    async with run(size=(120, 40)) as d:
        await d.open(sample.BOT)
        lines = d.said()
        at = next(i for i, line in enumerate(lines) if "Sunny" in line)
        assert "[Today]" in lines[at + 1] and "[Week]" in lines[at + 1]
        assert "[Site]" in lines[at + 2] and "[Share]" in lines[at + 2]


async def test_clicking_a_callback_button(launched):
    async with run(size=(120, 40)) as d:
        await d.open(sample.BOT)
        await click(d, "[Today]", offset=2)
        assert calls(d, "click_button") == [f"{sample.BOT}:100:0:0"]
        assert "OK: Today" in notice(d)
        assert launched == []


async def test_clicking_a_url_button(launched):
    async with run(size=(120, 40)) as d:
        await d.open(sample.BOT)
        await click(d, "[Site]", offset=2)
        assert calls(d, "click_button") == []
        assert launched == ["https://example.com/weather"]


async def test_unsupported_button_kinds():
    async with run(size=(120, 40)) as d:
        await d.open(sample.BOT)
        await click(d, "[Share]", offset=2)
        assert calls(d, "click_button") == []
        assert "not supported" in notice(d)


async def test_keyboard_picks_a_button():
    async with run(size=(120, 40)) as d:
        await d.open(sample.BOT)
        await d.press("k", "b")
        picker = d.app.screen
        assert isinstance(picker, ButtonPicker)
        frame = picker.query_one(".frame").region
        assert abs(2 * frame.x + frame.width - picker.size.width) <= 1
        assert abs(2 * frame.y + frame.height - picker.size.height) <= 1
        await d.press("1")
        assert calls(d, "click_button") == [f"{sample.BOT}:100:0:0"]
        assert "OK: Today" in notice(d)


async def test_picker_reaches_buttons_beyond_the_first_nine():
    async with run(size=(70, 16)) as d:
        await d.open(sample.BOT)
        buttons = tuple(
            tuple(Button(f"Option {i + 1:02d}", "callback") for i in range(start, start + 3))
            for start in range(0, 21, 3)
        )
        message = replace(d.talk.messages[-1], buttons=buttons)
        d.backend.emit(MessageChanged(message))
        await d.settle()
        await d.press("k", "b")
        picker = d.app.screen
        assert isinstance(picker, ButtonPicker)
        assert len(picker.results.entries) == 21
        assert picker.results.page < 21
        await d.press(*("j" for _ in range(9)), "enter")
        assert calls(d, "click_button") == [f"{sample.BOT}:{message.id}:3:0"]

        await d.press("b", "end")
        picker = d.app.screen
        assert isinstance(picker, ButtonPicker)
        results = picker.results
        last = next(
            y for y in range(results.size.height) if "Option 21" in results.render_line(y).text
        )
        await d.pilot.click(ResultList, offset=(2, last))
        await d.settle()
        assert calls(d, "click_button")[-1] == f"{sample.BOT}:{message.id}:6:2"


async def test_a_lone_button_needs_no_picker():
    async with run(size=(120, 40)) as d:
        await d.open(sample.BOT)
        message = replace(d.talk.messages[-1], buttons=((Button("Only", "callback"),),))
        d.backend.emit(MessageChanged(message))
        await d.settle()
        await d.press("k", "b")
        assert not isinstance(d.app.screen, ButtonPicker)
        assert calls(d, "click_button") == [f"{sample.BOT}:{message.id}:0:0"]


async def test_alert_answers_open_a_dialog():
    async with run(size=(120, 40)) as d:
        await d.open(sample.BOT)
        d.backend.button_answers[(sample.BOT, 100, 0, 1)] = ButtonResult(
            "Pick a city first.", alert=True
        )
        await click(d, "[Week]", offset=2)
        assert isinstance(d.app.screen, ChoiceScreen)
        assert "Pick a city first." in d.text()
        await d.press("y")


async def test_backend_errors_are_shown():
    async with run(size=(120, 40)) as d:
        await d.open(sample.BOT)
        d.backend.fail("click_button", BackendError(ErrorKind.REFUSED, "Too late."))
        await click(d, "[Today]", offset=2)
        assert "Too late." in notice(d)


async def test_unsent_messages_cannot_be_clicked():
    async with run(size=(120, 40)) as d:
        await d.open(sample.BOT)
        message = replace(d.talk.messages[-1], state=State.SENDING, outgoing=True)
        d.backend.emit(MessageChanged(message))
        await d.settle()
        await click(d, "[Today]", offset=2)
        assert calls(d, "click_button") == []
        assert "not sent yet" in notice(d)


async def test_copy_button(copied):
    async with run(size=(120, 40)) as d:
        await d.open(sample.BOT)
        message = replace(
            d.talk.messages[-1],
            buttons=((Button("Copy code", "copy", "ABC-123"),),),
        )
        d.backend.emit(MessageChanged(message))
        await d.settle()
        await click(d, "[Copy code]", offset=2)
        assert copied == ["ABC-123"]
        assert "Copied." in notice(d)


async def test_reply_keyboard_click_sends_literal_text_and_keeps_draft():
    async with run(size=(120, 40)) as d:
        original = d.backend.messages[sample.BOT][-1]
        rows = ((Button("*Menu*", "reply", "*Menu*"), Button("Help", "reply", "Help")),)
        d.backend.messages[sample.BOT][-1] = replace(
            original, buttons=(), reply_keyboard=ReplyKeyboard(rows)
        )
        await d.open(sample.BOT)
        keyboard = d.screen.query_one(BotKeyboard)
        assert "[*Menu*] [Help]" in d.text()
        await d.press("i", "d", "escape")
        await d.pilot.click(BotKeyboard, offset=(keyboard.content_region.x - keyboard.region.x, 0))
        await d.settle()
        assert calls(d, "send") == [f"{sample.BOT}:*Menu*"]
        assert d.screen.draft.text == "d"
        assert keyboard.display

        await d.open(sample.SARA)
        assert not keyboard.display
        await d.open(sample.BOT)
        assert keyboard.display


async def test_reply_keyboard_picker_single_use_and_live_hide():
    async with run(size=(120, 40)) as d:
        await d.open(sample.BOT)
        source = d.talk.messages[-1]
        rows = ((Button("Help", "reply", "Help"),),)
        d.backend.emit(MessageChanged(replace(source, reply_keyboard=ReplyKeyboard(rows, True))))
        await d.settle()
        await d.press("b")
        assert isinstance(d.app.screen, ButtonPicker)
        await d.press("enter")
        assert calls(d, "send") == [f"{sample.BOT}:Help"]
        assert "[Bot keyboard]" in d.text()
        await d.pilot.click(BotKeyboard, offset=(2, 0))
        await d.settle()
        assert "[Help]" in d.text()

        new_rows = ((Button("Settings", "reply", "Settings"),),)
        replacement = replace(
            source, id=d.talk.messages[-1].id + 1, reply_keyboard=ReplyKeyboard(new_rows)
        )
        d.backend.emit(MessageAdded(replacement))
        await d.settle()
        assert "[Settings]" in d.text()
        assert "[Help]" not in d.text()

        hidden = replace(replacement, id=replacement.id + 1, reply_keyboard=ReplyKeyboard())
        d.backend.emit(MessageAdded(hidden))
        await d.settle()
        assert not d.screen.query_one(BotKeyboard).display
