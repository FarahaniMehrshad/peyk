"""Reading without read receipts until you send."""

from driver import run
from peyk.backend import sample
from peyk.config import Config
from peyk.ui.widgets.status import StatusBar


def reads(d):
    return [argument for name, argument in d.backend.calls if name == "mark_read"]


async def test_ghost_holds_the_receipt_until_you_send():
    async with run() as d:
        await d.press(":", *"ghost", "enter")
        assert d.screen.query_one(StatusBar).mode == "GHOST"
        assert d.screen.query_one(StatusBar).notice == "Ghost mode on until Peyk ends."
        await d.open(sample.SARA)
        await d.settle(0.2)
        assert reads(d) == []
        assert d.screen.store.chats[sample.SARA].unread > 0
        await d.open(sample.GROUP)
        await d.settle(0.2)
        await d.press("i", *"hi", "enter")
        await d.settle(0.2)
        marked = {int(item.split(":")[0]) for item in reads(d)}
        assert marked == {sample.GROUP}
        assert d.screen.store.chats[sample.SARA].unread > 0
        assert d.screen.store.chats[sample.GROUP].unread == 0


async def test_turning_ghost_off_marks_the_open_chat():
    async with run(config=Config(ghost=True)) as d:
        assert d.screen.query_one(StatusBar).mode == "GHOST"
        await d.open(sample.SARA)
        await d.settle(0.2)
        assert reads(d) == []
        await d.press(":", *"ghost", " ", "off", "enter")
        await d.settle(0.2)
        assert reads(d)
        assert d.screen.query_one(StatusBar).mode == ""
        assert d.screen.store.chats[sample.SARA].unread == 0


async def test_ghost_marks_visible_channel_posts_but_holds_supergroup_receipts():
    async with run(config=Config(ghost=True)) as d:
        await d.open(sample.BIG)
        await d.settle(0.2)
        assert reads(d) == []
        assert d.screen.store.chats[sample.BIG].unread > 0

        d.hold_reading()
        await d.open(sample.NEWS)
        await d.settle(0.2)
        assert reads(d) == []
        assert d.screen.store.chats[sample.NEWS].unread > 0

        d.app.app_focus = True
        await d.press("G")
        await d.settle(0.2)
        newest = d.backend.messages[sample.NEWS][-1].id
        assert f"{sample.NEWS}:{newest}" in reads(d)
        assert d.screen.store.chats[sample.NEWS].unread == 0
        assert d.screen.store.chats[sample.BIG].unread > 0
        assert d.screen.query_one(StatusBar).mode == "GHOST"
