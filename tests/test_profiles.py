import pytest

from driver import run
from peyk.backend import sample
from peyk.models import Kind, Profile
from peyk.platform.graphics import Graphics
from peyk.ui.screens.profile import ProfileScreen, profile_links


def test_bio_links():
    profile = Profile(
        "Sam", Kind.USER, "sam@example.com @friends t.me/friends https://example.com.", ("sam",)
    )
    assert profile_links(profile) == [
        "https://t.me/sam", "https://t.me/friends", "https://example.com"
    ]


async def test_profile_without_username(copied):
    async with run(graphics=Graphics(sixel=True, cell=(10, 20), half=False)) as d:
        await d.press("I")
        assert isinstance(d.app.screen, ProfileScreen)
        assert d.app.screen.query_one("#profile-avatar").display
        assert "No public username" in d.text() and "copy @username" not in d.text()
        await d.press("y", "escape")
        assert copied == []


async def test_copy_primary_username(copied, monkeypatch):
    async def profile(peer_id):
        return Profile("News", Kind.CHANNEL, usernames=("NewsFeed", "alias"))

    async with run() as d:
        monkeypatch.setattr(d.backend, "profile", profile)
        await d.open(sample.NEWS)
        await d.press("I")
        assert "@NewsFeed" in d.text() and "@alias" in d.text()
        assert "copy @username" in d.text()
        await d.press("y")
        assert copied == ["@NewsFeed"]


@pytest.mark.parametrize("mouse", [False, True])
async def test_group_profile_link(launched, mouse):
    async with run() as d:
        await d.open(sample.GROUP)
        await d.press("c", "i")
        assert "4 members" in d.text()
        if mouse:
            await d.pilot.click("#url-1")
            await d.settle()
        else:
            await d.press("1")
        assert d.screen.active == sample.NEWS and launched == []
        await d.press("I")
        assert "1,200 subscribers" in d.text() and "@peyk_news" in d.text()


async def test_sender_profile():
    async with run() as d:
        await d.open(sample.GROUP)
        await d.press("k")
        sender = d.talk.selected_message.sender_id
        await d.press(":", *"sender", "enter")
        assert isinstance(d.app.screen, ProfileScreen)
        assert ("profile", str(sender)) in d.backend.calls
        assert f"ID  {sender}" not in d.text()
