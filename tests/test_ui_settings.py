"""Group and channel settings through the chat menu."""

from datetime import UTC, datetime, timedelta

import pytest

from driver import run
from peyk.backend import sample
from peyk.backend.base import BackendError, ErrorKind
from peyk.models import AdminRights, MemberPermissions
from peyk.ui.screens.confirm import ChoiceScreen, ConfirmScreen
from peyk.ui.screens.settings import SettingsScreen, TextPrompt
from peyk.ui.screens.settings_lists import InvitesScreen
from peyk.ui.screens.settings_people import RequestsScreen


async def open_settings(d, chat_id):
    await d.open(chat_id)
    await d.press("c", "e")
    assert isinstance(d.app.screen, SettingsScreen)


async def select_row(d, key):
    screen = d.app.screen
    target = next(i for i, row in enumerate(screen._rows) if row.key == key)
    offset = target - screen._index
    await d.press(*(["j" if offset > 0 else "k"] * abs(offset)))
    assert screen.query_one(".setting-row.selected").id == f"row-{target}"


async def test_settings_rename_updates_the_chat_list_and_tab():
    async with run() as d:
        await open_settings(d, sample.GROUP)
        assert "Description" in d.text()
        await d.press("enter")
        assert isinstance(d.app.screen, TextPrompt)
        await d.press("ctrl+u", *"Study group", "enter")
        assert "Study group" in d.text()
        await d.press("escape")
        assert d.screen.store.chats[sample.GROUP].title == "Study group"
        assert "Study group" in d.text()


async def test_refused_edit_shows_the_backend_error():
    async with run() as d:
        await open_settings(d, sample.BIG)
        d.backend.fail("set_chat_title", BackendError(ErrorKind.REFUSED, "Name rejected."))
        await d.press("enter", "ctrl+u", "A", "enter")
        assert isinstance(d.app.screen, SettingsScreen)
        assert "Not changed. Name rejected." in d.text()


async def test_non_admin_can_open_the_page_but_cannot_rename_or_delete():
    async with run() as d:
        await open_settings(d, sample.PHOTOS)
        await d.press("enter")
        assert isinstance(d.app.screen, SettingsScreen)
        assert "Only admins" in d.text()
        await select_row(d, "delete")
        await d.press("enter")
        assert "Only the owner" in d.text()


@pytest.mark.parametrize(
    ("chat_id", "shown", "hidden"),
    [
        (sample.BIG, "permissions", "signatures"),
        (sample.NEWS, "signatures", "permissions"),
        (sample.GROUP, "members", "topics"),
    ],
)
async def test_settings_rows_follow_the_chat_type(chat_id, shown, hidden):
    async with run() as d:
        await open_settings(d, chat_id)
        keys = {row.key for row in d.app.screen._rows}
        assert shown in keys
        assert hidden not in keys


async def test_private_chat_menu_has_no_settings():
    async with run() as d:
        await d.open(sample.SARA)
        await d.press("c", "e")
        assert isinstance(d.app.screen, ChoiceScreen)
        assert "settings" not in d.text()


async def test_settings_approve_a_join_request():
    async with run() as d:
        await open_settings(d, sample.BIG)
        await select_row(d, "requests")
        await d.press("enter")
        assert isinstance(d.app.screen, RequestsScreen)
        assert "Please let me in" in d.text()
        await d.press("enter", "y")
        assert "Nothing here" in d.text()
        await d.press("escape")
        assert d.app.screen.query_one(".setting-row.selected").region.y < d.app.size.height
        assert "Join requests  0" in d.text()


async def test_delete_requires_confirmation_and_removes_the_chat():
    async with run(size=(90, 22)) as d:
        await open_settings(d, sample.BIG)
        await select_row(d, "delete")
        assert "Delete" in d.text()
        await d.press("enter")
        assert isinstance(d.app.screen, ConfirmScreen)
        await d.press("n")
        assert sample.BIG in d.backend.chat_map
        await d.press("enter", "y")
        assert sample.BIG not in d.screen.store.chats
        assert sample.BIG not in d.screen.open_chats
        assert sample.BIG not in d.backend.chat_map


async def test_invite_can_limit_uses_and_expire():
    async with run() as d:
        await open_settings(d, sample.BIG)
        await select_row(d, "invites")
        await d.press("enter")
        assert isinstance(d.app.screen, InvitesScreen)
        await d.press("n", "l")
        assert isinstance(d.app.screen, TextPrompt)
        await d.press("5", "enter")
        assert "Expires in hours" in d.text()
        await d.press("2", "enter")
        assert "0/5" in d.text()
        assert "expires" in d.text()
        (_, invite) = await d.backend.invite_links(sample.BIG)
        assert invite.limit == 5 and invite.expires


async def test_unique_reaction_limit_keeps_the_current_mode():
    async with run() as d:
        await open_settings(d, sample.BIG)
        await select_row(d, "reactions")
        await d.press("enter", "l")
        assert isinstance(d.app.screen, TextPrompt)
        await d.press("ctrl+u", "4", "enter")
        assert "all · 4 unique per message" in d.text()


async def test_permission_editors_keep_existing_rights_and_expiry():
    async with run() as d:
        group = sample.BIG
        until = datetime.now(UTC) + timedelta(days=2)
        rights = AdminRights(additional_rights=("edit_stories",))
        await d.backend.set_admin(group, sample.SARA, rights)
        await open_settings(d, group)
        await select_row(d, "admins")
        await d.press("enter", "j", "enter", "r", "space", "enter")
        admin = (await d.backend.admins(group))[-1]
        assert admin.rights.change_info and admin.rights.additional_rights == ("edit_stories",)
        await d.backend.set_admin(group, sample.SARA, None)
        permissions = MemberPermissions(additional_restrictions=("send_inline",), until=until)
        await d.backend.set_member(group, sample.SARA, "restrict", permissions)
        await d.press("escape")
        await select_row(d, "members")
        await d.press("enter", "j", "enter", "r", "space", "enter")
        (member,) = await d.backend.chat_members(group, "sara")
        assert not member.restricted.send_text
        assert member.restricted.until == until
        assert member.restricted.additional_restrictions == ("send_inline",)


async def test_general_topic_cannot_be_deleted_from_its_menu():
    async with run() as d:
        await d.backend.set_forum(sample.BIG, True)
        await open_settings(d, sample.BIG)
        await select_row(d, "topics")
        await d.press("enter", "l", "enter", "d")
        assert isinstance(d.app.screen, ChoiceScreen)
        assert "General" in d.text() and "d: delete" not in d.text()
