"""Channel post comments: count, jump, and leave a comment."""

from textual import events

from driver import run
from peyk.backend import sample
from peyk.ui.widgets.status import StatusBar


def notice(d):
    return d.screen.query_one(StatusBar).notice


def calls(d, name):
    return [argument for method, argument in d.backend.calls if method == name]


def news_post(d, message_id):
    return next(m for m in d.talk.messages if m.id == message_id)


async def select_post(d, message_id):
    assert d.talk.show_message(message_id)
    await d.settle()


async def test_comment_counts_are_shown():
    async with run(size=(120, 60)) as d:
        await d.open(sample.NEWS)
        await select_post(d, 125)
        lines = "\n".join(d.said())
        assert "2 comments" in lines
        assert news_post(d, 124).comments == 5
        assert news_post(d, 123).comments == 4
        assert news_post(d, 122).comments == 0
        assert news_post(d, 100).comments is None


async def test_jump_to_comments():
    async with run(size=(120, 40)) as d:
        await d.open(sample.NEWS)
        await select_post(d, 125)
        assert d.talk.selected_message.comments == 2
        await d.press("t")
        assert calls(d, "discussion") == [f"{sample.NEWS}:125"]
        assert d.screen.active == sample.DISCUSS
        assert d.talk.selected == sample.COMMENT_ROOTS[125]
        await d.press("ctrl+o")
        assert d.screen.active == sample.NEWS


async def test_comment_on_a_channel_post():
    async with run(size=(120, 40)) as d:
        await d.open(sample.NEWS)
        await select_post(d, 125)
        await d.press("r")
        assert d.screen.draft.comment_to == 125
        assert "Comment" in d.screen.box.header
        assert d.screen.box.has_focus
        for char in "nice post":
            d.screen.box.post_message(events.Key(char, char))
        await d.settle()
        await d.press("enter")
        assert any("comment:125" in arg for arg in calls(d, "send"))
        assert d.backend.messages[sample.DISCUSS][-1].text == "nice post"
        assert d.backend.messages[sample.NEWS][-1].comments == 3


async def test_posts_without_comments_refuse_jump():
    async with run(size=(120, 40)) as d:
        await d.open(sample.NEWS)
        await select_post(d, 100)
        await d.press("t")
        assert calls(d, "discussion") == []
        assert "no comments" in notice(d)


async def test_reply_in_a_normal_chat_is_unchanged():
    async with run() as d:
        await d.open(sample.SARA)
        await d.press("k", "r")
        assert d.screen.draft.comment_to == 0
        assert d.screen.draft.reply is not None
        assert "Reply" in d.screen.box.header
