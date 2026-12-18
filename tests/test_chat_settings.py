"""Settings changes round-trip through the demo backend."""

import pytest

from peyk.backend import sample
from peyk.backend.base import BackendError
from peyk.backend.fake import FakeBackend
from peyk.models import AdminRights, JoinRequest, MemberPermissions, User


async def test_group_settings_mutations_are_stored():
    backend = FakeBackend()
    group = sample.BIG
    permissions = MemberPermissions(send_photos=False)
    await backend.set_chat_title(group, "Study group")
    await backend.set_chat_about(group, "Group description")
    await backend.set_chat_photo(group, "photo.jpg")
    await backend.set_username(group, "@study_group")
    await backend.set_permissions(group, permissions)
    await backend.set_slow_mode(group, 30)
    await backend.set_history_hidden(group, True)
    await backend.set_noforwards(group, True)
    await backend.set_join_request(group, True)
    await backend.set_chat_reactions(group, "none", 4)
    await backend.set_forum(group, True)
    await backend.set_ttl(group, 86400)

    settings = await backend.chat_settings(group)
    assert (settings.title, settings.about) == ("Study group", "Group description")
    assert settings.photo and settings.username == "study_group"
    assert settings.permissions == permissions and settings.slowmode == 30
    assert settings.prehistory_hidden and settings.noforwards and settings.join_request
    assert (settings.reactions, settings.reactions_limit) == ("none", 4)
    assert settings.forum and settings.ttl == 86400
    assert (await backend.admin_log(group, "settings"))[0].text
    assert (await backend.chat_stats(group)).lines
    await backend.set_chat_photo(group, "")
    await backend.set_username(group, "")
    assert not (await backend.chat_settings(group)).photo
    assert not (await backend.chat_settings(group)).username


async def test_invites_topics_and_channel_settings_are_stored():
    backend = FakeBackend()
    group, channel = sample.BIG, sample.NEWS
    link = await backend.create_invite(channel, limit=5, expires=1_900_000_000, title="Event")
    approval = await backend.create_invite(channel, request=True)
    assert (link.limit, link.expires, link.title) == (5, 1_900_000_000, "Event")
    assert approval.request
    await backend.revoke_invite(channel, link.link)
    replacement = await backend.create_invite(channel)
    assert replacement.link not in {link.link, approval.link}
    assert (await backend.invite_links(channel))[1:] == [approval, replacement]

    await backend.set_discussion(channel, group)
    await backend.set_signatures(channel, True, True)
    settings = await backend.chat_settings(channel)
    assert settings.linked_id == group and settings.linked_title == "Big Supergroup"
    assert settings.signatures and settings.signature_profiles
    await backend.set_discussion(channel, 0)
    assert not (await backend.chat_settings(channel)).linked_id

    await backend.set_forum(group, True)
    topic = await backend.create_topic(group, "Chat")
    await backend.set_topic(group, topic.id, title="Lounge", closed=True)
    found = (await backend.topics(group))[-1]
    assert found.id == topic.id and found.title == "Lounge" and found.closed
    await backend.set_topic(group, topic.id, closed=False)
    assert not (await backend.topics(group))[-1].closed
    await backend.set_topic(group, topic.id, delete=True)
    assert topic.id not in {item.id for item in await backend.topics(group)}


async def test_admin_member_and_join_request_mutations_are_stored():
    backend = FakeBackend()
    group = sample.BIG
    (member,) = await backend.chat_members(group, "sara")
    user_id = member.user.id
    rights = AdminRights(delete=True)
    await backend.set_admin(group, user_id, rights, "moderator")
    promoted = (await backend.admins(group))[-1]
    assert (promoted.user.id, promoted.rights, promoted.rank) == (user_id, rights, "moderator")
    await backend.set_admin(group, user_id, AdminRights(ban=True), "moderator")
    assert (await backend.admins(group))[-1].rights.ban
    await backend.set_admin(group, user_id, None)
    assert user_id not in {admin.user.id for admin in await backend.admins(group)}

    permissions = MemberPermissions(send_text=False)
    await backend.set_member(group, user_id, "restrict", permissions)
    (restricted,) = await backend.chat_members(group, "sara")
    assert restricted.restricted == permissions
    await backend.set_member(group, user_id, "ban")
    assert await backend.chat_members(group, "sara") == []
    assert (await backend.chat_members(group, "sara", banned=True))[0].status == "banned"
    await backend.set_member(group, user_id, "unban")
    assert not await backend.chat_members(group, "", banned=True)
    await backend.set_member(group, user_id, "kick")
    assert await backend.chat_members(group, "sara") == []

    await backend.answer_request(group, user_id, True)
    assert not await backend.join_requests(group)
    assert (await backend.chat_members(group, "sara"))[0].user == member.user
    guest = JoinRequest(User(500, "Guest"))
    backend.desks[group].requests.append(guest)
    await backend.answer_request(group, guest.user.id, False)
    assert not await backend.join_requests(group)
    assert not await backend.chat_members(group, "Guest")
    backend.desks[group].requests.append(guest)
    await backend.answer_all_requests(group, False)
    assert not await backend.join_requests(group)
    assert not await backend.chat_members(group, "Guest")
    backend.desks[group].requests.append(guest)
    await backend.answer_all_requests(group, True)
    assert (await backend.chat_members(group, "Guest"))[0].user == guest.user


async def test_basic_group_limits_and_owner_only_delete():
    backend = FakeBackend()
    settings = await backend.chat_settings(sample.GROUP)
    assert settings.basic and not settings.can_view_stats and not settings.forum
    for unsupported in (backend.chat_stats, backend.topics):
        with pytest.raises(BackendError, match="basic group"):
            await unsupported(sample.GROUP)
    with pytest.raises(BackendError):
        await backend.delete_chat(sample.PHOTOS)
    await backend.delete_chat(sample.GROUP)
    with pytest.raises(BackendError):
        await backend.chat_settings(sample.GROUP)
