"""Telegram settings requests, using Telethon's real request resolution offline."""

from copy import copy

import pytest
from telethon import errors, functions, types

from peyk.backend.base import BackendError
from peyk.models import Kind
from test_telegram_writing import (
    BASIC,
    CHANNEL,
    DATE,
    DEVS,
    GROUP,
    ME,
    ME_USER,
    SARA,
    SARA_USER,
    rig,
    updates,
)

__all__ = ["rig"]


async def test_load_basic_and_channel_settings(rig):
    backend, client = rig
    participants = types.ChatParticipants(40, [types.ChatParticipantCreator(ME)], 1)
    basic = types.ChatFull(40, "Basic description", participants, types.PeerNotifySettings())
    channel = types.ChannelFull(
        30,
        "Channel description",
        0,
        0,
        0,
        types.PhotoEmpty(0),
        types.PeerNotifySettings(),
        [],
        1,
        can_view_stats=True,
        participants_count=12,
        reactions_limit=4,
        available_reactions=types.ChatReactionsSome([types.ReactionEmoji("👍")]),
    )
    entity = copy(DEVS)
    entity.megagroup, entity.broadcast, entity.creator = False, True, True
    client.replies[functions.channels.GetFullChannelRequest] = types.messages.ChatFull(
        channel,
        [entity],
        [],
    )
    client.replies[functions.messages.GetFullChatRequest] = types.messages.ChatFull(
        basic,
        [BASIC],
        [ME_USER],
    )
    settings = await backend.chat_settings(CHANNEL)
    assert (settings.kind, settings.about, settings.members) == (
        Kind.CHANNEL,
        "Channel description",
        12,
    )
    assert settings.can_delete and settings.can_view_stats
    assert (settings.reactions, settings.reactions_limit) == ("👍", 4)
    settings = await backend.chat_settings(GROUP)
    assert settings.basic and not settings.can_view_stats and settings.admins == 1
    assert client.requests[-1].chat_id == 40


async def test_limit_only_preserves_custom_reactions(rig):
    backend, client = rig
    reactions = types.ChatReactionsSome([types.ReactionCustomEmoji(41)])
    full = types.ChannelFull(
        30,
        "",
        0,
        0,
        0,
        types.PhotoEmpty(0),
        types.PeerNotifySettings(),
        [],
        1,
        available_reactions=reactions,
    )
    client.replies[functions.channels.GetFullChannelRequest] = types.messages.ChatFull(
        full,
        [DEVS],
        [],
    )
    client.replies[functions.messages.SetChatAvailableReactionsRequest] = updates()
    await backend.set_chat_reactions(CHANNEL, None, 4)
    request = client.requests[-1]
    assert request.available_reactions is reactions
    assert request.reactions_limit == 4
    assert bytes(request)


async def test_invite_is_revoked_with_the_edit_request(rig):
    backend, client = rig
    call = functions.messages.EditExportedChatInviteRequest
    link = "https://t.me/+example"
    client.replies[call] = types.messages.ExportedChatInvite(
        types.ChatInviteExported(link, ME, DATE, revoked=True),
        [ME_USER],
    )
    await backend.revoke_invite(CHANNEL, link)
    (request,) = client.requests
    assert isinstance(request, call) and request.revoked and request.link == link
    assert request.peer.channel_id == 30


async def test_join_requests_keep_the_empty_first_offset_and_paginate(rig):
    backend, client = rig
    call = functions.messages.GetChatInviteImportersRequest
    client.replies[call] = [
        types.messages.ChatInviteImporters(2, [types.ChatInviteImporter(SARA, DATE)], [SARA_USER]),
        types.messages.ChatInviteImporters(2, [types.ChatInviteImporter(ME, DATE)], [ME_USER]),
    ]
    assert [row.user.id for row in await backend.join_requests(CHANNEL)] == [SARA, ME]
    first, second = client.requests
    assert isinstance(first.offset_user, types.InputUserEmpty)
    assert second.offset_user.user_id == SARA and second.offset_date == DATE
    assert bytes(first) and bytes(second)


async def test_unlink_discussion_keeps_the_empty_group(rig):
    backend, client = rig
    client.replies[functions.channels.SetDiscussionGroupRequest] = True
    await backend.set_discussion(CHANNEL, 0)
    (request,) = client.requests
    assert request.broadcast.channel_id == 30
    assert isinstance(request.group, types.InputChannelEmpty)
    assert bytes(request)


@pytest.mark.parametrize(
    ("chat", "request_type"),
    [
        (GROUP, functions.messages.AddChatUserRequest),
        (CHANNEL, functions.channels.InviteToChannelRequest),
    ],
)
async def test_add_member_uses_the_right_chat_request(rig, chat, request_type):
    backend, client = rig
    client.replies[request_type] = types.messages.InvitedUsers(updates(), [])
    await backend.add_chat_member(chat, "@sara")
    (request,) = client.requests
    assert isinstance(request, request_type)
    user = request.user_id if chat == GROUP else request.users[0]
    assert user.user_id == SARA
    assert bytes(request)


async def test_settings_rpc_refusal_is_translated(rig):
    backend, client = rig
    client.replies[functions.channels.EditTitleRequest] = errors.ChatAdminRequiredError(None)
    with pytest.raises(BackendError, match="admin"):
        await backend.set_chat_title(CHANNEL, "New name")
