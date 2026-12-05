"""Shared media browser: photos, videos, voice, music, files and links in a chat."""

from driver import run
from peyk.backend import sample
from peyk.ui.screens.media_browser import MediaBrowser
from peyk.ui.screens.viewer import ViewerScreen
from peyk.ui.widgets.status import StatusBar


def notice(d):
    return d.screen.query_one(StatusBar).notice


def calls(d, name):
    return [argument for found, argument in d.backend.calls if found == name]


def browser(d):
    assert isinstance(d.app.screen, MediaBrowser)
    return d.app.screen


async def test_needs_an_open_chat():
    async with run() as d:
        await d.press("m")
        assert "Open a chat first" in notice(d)
        assert not isinstance(d.app.screen, MediaBrowser)


async def test_opens_photos_and_cancels():
    async with run() as d:
        await d.open(sample.PHOTOS)
        await d.press("m")
        screen = browser(d)
        text = d.text()
        assert "[Photos]" in text and "Videos" in text and "Voice" in text
        assert "Music" in text and "Files" in text and "Links" in text
        assert "Shared media" in text
        assert calls(d, "shared_media") == [f"{sample.PHOTOS}:photos:0:50"]
        assert screen.grid.selected is not None
        assert screen.grid.selected.media.kind == "photo"
        await d.press("escape")
        assert not isinstance(d.app.screen, MediaBrowser)
        await d.press("m", "m")  # the same key closes it
        assert not isinstance(d.app.screen, MediaBrowser)


async def test_tabs_switch_kinds():
    async with run() as d:
        await d.open(sample.PHOTOS)
        await d.press("m", "tab")
        screen = browser(d)
        assert screen.kind == "videos"
        assert "[Videos]" in d.text()
        assert screen.grid.selected.media.kind == "video"
        await d.press("tab")
        assert screen.kind == "voice"
        assert screen.grid.display is False
        assert isinstance(screen.listing.chosen.value, type(screen._messages[0]))
        assert screen.listing.chosen.value.media.kind == "voice"
        await d.press("tab")
        assert screen.kind == "music"
        assert screen.listing.chosen.value.media.kind == "audio"
        assert "Weekend" in d.text() or "Audio" in d.text()
        await d.press("tab")
        assert screen.kind == "files"
        assert "setup.exe" in d.text() or "File setup.exe" in d.text()
        await d.press("tab")
        assert screen.kind == "links"
        assert "example.com" in d.text()
        await d.press("shift+tab")
        assert screen.kind == "files"
        await d.press("shift+tab")
        assert screen.kind == "music"


async def test_enter_jumps_to_the_message():
    async with run() as d:
        await d.open(sample.PHOTOS)
        await d.press("m", "enter")
        assert not isinstance(d.app.screen, MediaBrowser)
        selected = d.talk.selected_message
        assert selected is not None and selected.media and selected.media.kind == "photo"
        assert selected.media.id == 27  # newest photo in Photo Club


async def test_empty_kind():
    async with run() as d:
        await d.open(sample.NEWS)
        await d.press("m")
        screen = browser(d)
        assert calls(d, "shared_media") == [f"{sample.NEWS}:photos:0:50"]
        assert screen._note == "No photos in this chat."
        assert "No photos in this chat." in str(screen.query_one("#media-name").render())


async def test_command_bar_opens_it():
    async with run() as d:
        await d.open(sample.PHOTOS)
        await d.press(":", *"media", "enter")
        assert isinstance(d.app.screen, MediaBrowser)


async def test_preview_from_the_browser():
    async with run() as d:
        await d.open(sample.PHOTOS)
        await d.press("m", "p")
        assert isinstance(d.app.screen, ViewerScreen)
        await d.press("escape")
        assert isinstance(d.app.screen, MediaBrowser)


async def test_fake_backend_filters_and_paginates():
    async with run() as d:
        chat_id = sample.PHOTOS
        photos = await d.backend.shared_media(chat_id, "photos", limit=2)
        assert len(photos) == 2
        assert all(m.media.kind == "photo" for m in photos)
        assert photos[0].id > photos[1].id
        older = await d.backend.shared_media(chat_id, "photos", before=photos[-1].id, limit=10)
        assert all(m.id < photos[-1].id for m in older)
        assert {m.media.kind for m in await d.backend.shared_media(chat_id, "voice")} == {"voice"}
        assert {m.media.kind for m in await d.backend.shared_media(chat_id, "music")} == {"audio"}
        assert {m.media.kind for m in await d.backend.shared_media(chat_id, "files")} == {
            "document"
        }
        links = await d.backend.shared_media(chat_id, "links")
        assert links and all(any(s.kind == "link" for s in m.spans) for m in links)


async def test_files_tab_skips_results_without_media():
    from dataclasses import replace

    async with run() as d:
        chat = sample.PHOTOS
        base = d.backend.messages[chat][-1]
        original = d.backend.shared_media

        async def with_empty(chat_id, kind, before=0, limit=50):
            found = await original(chat_id, kind, before, limit)
            if kind == "files":
                found = [*found, replace(base, id=9999, text="ghost", media=None)]
            return found

        d.backend.shared_media = with_empty
        await d.open(chat)
        await d.press("m", "tab", "tab", "tab", "tab")
        screen = browser(d)
        assert screen.kind == "files"
        assert all(m.media for m in screen._messages)
        assert "setup.exe" in d.text() or "File setup.exe" in d.text()


async def test_download_progress_shows_in_the_browser(downloads):
    async with run() as d:
        await d.open(sample.PHOTOS)
        await d.press("m", "tab", "tab", "tab", "tab")
        screen = browser(d)
        assert screen.kind == "files"
        d.backend.delay = 0.25
        await d.press_now("o")
        await d.pilot.pause(0.05)
        name = str(screen.query_one("#media-name").render())
        assert "..." in name or "%" in name
        await d.pilot.pause(1.0)
        name = str(screen.query_one("#media-name").render())
        assert "%" in name or "setup.exe" in name
        await d.settle()
        assert (downloads / "setup.exe").exists()
