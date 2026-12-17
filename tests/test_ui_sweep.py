"""Sweeping chats whose last message is years old."""

from dataclasses import replace
from datetime import UTC, datetime

from textual.containers import VerticalScroll

from driver import run
from peyk.backend import sample
from peyk.backend.base import BackendError, ErrorKind
from peyk.models import Chat, Kind, Message
from peyk.ui.screens.confirm import ChoiceScreen, YearsScreen
from peyk.ui.widgets.bidi_label import BidiLabel
from peyk.ui.widgets.status import StatusBar

OLD = datetime(2020, 1, 1, tzinfo=UTC)
SAVED = 1


def notice(d):
    return d.screen.query_one(StatusBar).notice


def calls(d, name):
    return [argument for found, argument in d.backend.calls if found == name]


def age(d, *chat_ids, when=OLD):
    """Make these chats old, and every other chat recent, so the sweep is exact."""
    now = datetime.now(UTC)
    wanted = set(chat_ids)
    for other_id, chat in list(d.screen.store.chats.items()):
        if chat.last is None:
            continue
        moment = when if other_id in wanted else now
        last = replace(chat.last, date=moment)
        d.screen.store.chats[other_id] = replace(chat, last=last)
    return {chat_id: d.screen.store.chats[chat_id].last.id for chat_id in chat_ids}


async def test_sweep_deletes_an_old_chat_only_after_both_answers():
    async with run() as d:
        up_to = age(d, sample.SARA, SAVED)[sample.SARA]
        await d.open(sample.SARA)
        await d.press(":", *"sweep", "enter")
        assert isinstance(d.app.screen, ChoiceScreen)
        assert "more than 1 year" in d.text() and "a number of years" in d.text()
        await d.press("escape")
        assert calls(d, "clear_chat") == []
        await d.press(":", *"sweep 1", "enter")
        await d.press("m")
        assert "Delete 1 chat only for you?" in d.text()
        await d.press("n")
        assert calls(d, "clear_chat") == []
        assert sample.SARA in d.screen.open_chats
        await d.press(":", *"sweep 1", "enter")
        await d.press("m")
        await d.press("y")
        assert calls(d, "clear_chat") == [f"{sample.SARA}:{up_to}:False"]
        assert sample.SARA not in d.screen.store.chats
        assert sample.SARA not in d.screen.open_chats
        assert SAVED in d.screen.store.chats
        assert notice(d) == "Deleted 1 chat."


async def test_a_custom_number_of_years_can_delete_for_everyone():
    async with run() as d:
        up_to = age(d, sample.GROUP)[sample.GROUP]
        await d.press(":", *"sweep", "enter")
        await d.press("c")
        assert isinstance(d.app.screen, YearsScreen)
        await d.press("x", "enter")
        assert "whole number" in d.text()
        await d.press("backspace", "4", "enter")
        await d.press("y")
        assert "for everyone" in d.text() and "left too" in d.text()
        await d.press("y")
        assert calls(d, "clear_chat") == [f"{sample.GROUP}:{up_to}:True"]
        assert sample.GROUP not in d.screen.store.chats


async def test_every_quiet_chat_is_listed():
    async with run() as d:
        ids = []
        for i in range(20):
            chat_id = 1000 + i
            last = Message(1, chat_id, OLD, text="hi")
            d.screen.store.chats[chat_id] = Chat(chat_id, f"Quiet {i:02d}", Kind.USER, last=last)
            ids.append(chat_id)
        age(d, *ids)
        await d.press(":", *"sweep 1", "enter")
        await d.press("m")
        listed = "\n".join(widget.text for widget in d.app.screen.query(BidiLabel))
        for i in range(20):
            assert f"Quiet {i:02d}" in listed and "01.01.20" in listed
        assert "more" not in listed
        page = d.app.screen.query_one("#confirm-list", VerticalScroll)
        await d.press("j")
        assert page.scroll_y > 0
        await d.press("n")
        assert calls(d, "clear_chat") == []


async def test_nothing_old_enough_is_said():
    async with run() as d:
        await d.press(":", *"sweep 5", "enter")
        assert notice(d) == "No chat has been quiet for 5 years."
        assert calls(d, "clear_chat") == []


async def test_a_bad_number_is_refused():
    async with run() as d:
        await d.press(":", *"sweep 0", "enter")
        assert notice(d) == "Give a number of years, such as :sweep 4."


async def test_a_refusal_keeps_the_chat():
    async with run() as d:
        age(d, sample.SARA)
        d.backend.fail(
            "clear_chat", BackendError(ErrorKind.REFUSED, "Only admins of this chat can do that.")
        )
        await d.press(":", *"sweep 1", "enter")
        await d.press("y")
        await d.press("y")
        assert notice(d) == "Not deleted. Only admins of this chat can do that."
        assert sample.SARA in d.screen.store.chats
