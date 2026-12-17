"""Forwarding, pinning and managing chats through Telethon's own client.

Only its network call is replaced, so the requests it builds are the real ones.
"""

import pytest
from telethon import errors, functions, types

from peyk.backend.base import BackendError, MessagesPinned
from peyk.models import FOREVER
from test_telegram_writing import CHANNEL, DATE, GROUP, ME, SARA, message, page, rig, updates

__all__ = ["rig"]
m = functions.messages


def asked(client, kind):
    return [r for r in client.requests if isinstance(r, kind)]


def listen(backend):
    heard = []
    backend.on_event(heard.append)
    return heard


# -- forwarding


@pytest.mark.parametrize("with_author", [True, False])
async def test_forwarding(rig, with_author):
    backend, client = rig
    header = types.MessageFwdHeader(DATE, from_id=types.PeerUser(SARA)) if with_author else None
    new = message(9, "hi", types.PeerChannel(30), ME, out=True, fwd_from=header)
    client.replies[m.ForwardMessagesRequest] = updates(
        types.UpdateMessageID(9, 77), types.UpdateNewChannelMessage(new, 1, 1)
    )
    sent = await backend.forward(SARA, 4, CHANNEL, 77, with_author)
    (request,) = asked(client, m.ForwardMessagesRequest)
    assert isinstance(request.from_peer, types.InputPeerUser) and request.from_peer.user_id == SARA
    assert isinstance(request.to_peer, types.InputPeerChannel) and request.to_peer.channel_id == 30
    assert (request.id, request.random_id) == ([4], [77])
    assert request.drop_author is (None if with_author else True)
    assert (sent.id, sent.chat_id, sent.outgoing) == (9, CHANNEL, True)
    assert bool(sent.forwarded) is with_author


async def test_forwarding_again_after_it_went_through(rig):
    backend, client = rig
    client.replies[m.ForwardMessagesRequest] = errors.RandomIdDuplicateError(None)
    assert await backend.forward(SARA, 4, SARA, 77, True) is None


@pytest.mark.parametrize(("error", "words"), [
    (errors.ChatForwardsRestrictedError(None), "does not allow forwarding"),
    (errors.ChatWriteForbiddenError(None), "cannot write"),
])  # fmt: skip
async def test_forwarding_refused(rig, error, words):
    backend, client = rig
    client.replies[m.ForwardMessagesRequest] = error
    with pytest.raises(BackendError, match=words):
        await backend.forward(SARA, 4, SARA, 77, True)


# -- pinned messages


async def test_pinned_messages_newest_first(rig):
    backend, client = rig
    client.replies[m.SearchRequest] = page(message(8, "new"), message(3, "old"))
    found = await backend.pinned(SARA)
    assert [p.id for p in found] == [8, 3]
    (request,) = asked(client, m.SearchRequest)
    assert isinstance(request.filter, types.InputMessagesFilterPinned)


# -- shared media


def _photo_media():
    from test_telegram_files import photo

    return photo()


@pytest.mark.parametrize(
    ("kind", "filter_type"),
    [
        ("photos", types.InputMessagesFilterPhotos),
        ("videos", types.InputMessagesFilterVideo),
        ("voice", types.InputMessagesFilterVoice),
        ("music", types.InputMessagesFilterMusic),
        ("files", types.InputMessagesFilterDocument),
        ("links", types.InputMessagesFilterUrl),
    ],
)
async def test_shared_media_uses_the_right_filter(rig, kind, filter_type):
    backend, client = rig
    media = _photo_media()
    client.replies[m.SearchRequest] = page(
        message(8, "new", media=media), message(3, "old", media=media)
    )
    found = await backend.shared_media(SARA, kind, limit=30)
    assert [p.id for p in found] == [8, 3]
    assert all(p.media for p in found)
    (request,) = asked(client, m.SearchRequest)
    assert isinstance(request.filter, filter_type)
    assert request.offset_id == 0


async def test_shared_media_pages_with_offset(rig):
    backend, client = rig
    client.replies[m.SearchRequest] = page(message(2, "older", media=_photo_media()))
    found = await backend.shared_media(SARA, "photos", before=8, limit=20)
    assert [p.id for p in found] == [2]
    (request,) = asked(client, m.SearchRequest)
    assert request.offset_id == 8
    assert isinstance(request.filter, types.InputMessagesFilterPhotos)


async def test_shared_media_drops_results_without_media(rig):
    backend, client = rig
    client.replies[m.SearchRequest] = page(
        message(8, "kept", media=_photo_media()), message(3, "empty")
    )
    found = await backend.shared_media(SARA, "files")
    assert [p.id for p in found] == [8]


@pytest.mark.parametrize(("arguments", "flags"), [
    ((True,), (None, None, None)),
    ((True, True), (True, None, None)),
    ((True, False, True), (None, None, True)),
    ((False,), (None, True, None)),
])  # fmt: skip
async def test_pinning(rig, arguments, flags):
    backend, client = rig
    client.replies[m.UpdatePinnedMessageRequest] = updates()
    await backend.pin(SARA, 4, *arguments)
    (request,) = asked(client, m.UpdatePinnedMessageRequest)
    assert request.id == 4
    assert (request.silent, request.unpin, request.pm_oneside) == flags


async def test_pinning_refused(rig):
    backend, client = rig
    client.replies[m.UpdatePinnedMessageRequest] = errors.ChatAdminRequiredError(None)
    with pytest.raises(BackendError, match="Only admins"):
        await backend.pin(CHANNEL, 4, True)


async def test_pins_from_elsewhere(rig):
    backend, _ = rig
    heard = listen(backend)
    pinned = types.UpdatePinnedMessages(types.PeerUser(SARA), [4, 5], 1, 1, pinned=True)
    await backend._on_raw(pinned)
    await backend._on_raw(types.UpdatePinnedChannelMessages(30, [6], 1, 1, pinned=None))
    assert heard == [MessagesPinned(SARA, (4, 5), True), MessagesPinned(CHANNEL, (6,), False)]


# -- managing chats


@pytest.mark.parametrize(
    ("until", "sent"), [(FOREVER, 2**31 - 1), (0, 0), (1_800_000_000.7, 1_800_000_000)]
)
async def test_muting(rig, until, sent):
    backend, client = rig
    client.replies[functions.account.UpdateNotifySettingsRequest] = True
    await backend.mute(SARA, until)
    (request,) = asked(client, functions.account.UpdateNotifySettingsRequest)
    assert isinstance(request.peer, types.InputNotifyPeer)
    assert request.settings.mute_until == sent


@pytest.mark.parametrize(("archived", "folder"), [(True, 1), (False, 0)])
async def test_archiving(rig, archived, folder):
    backend, client = rig
    client.replies[functions.folders.EditPeerFoldersRequest] = updates()
    await backend.archive(SARA, archived)
    (request,) = asked(client, functions.folders.EditPeerFoldersRequest)
    assert [p.folder_id for p in request.folder_peers] == [folder]


@pytest.mark.parametrize(("pinned", "flag"), [(True, True), (False, None)])
async def test_pinning_chats(rig, pinned, flag):
    backend, client = rig
    client.replies[m.ToggleDialogPinRequest] = True
    await backend.pin_chat(SARA, pinned)
    (request,) = asked(client, m.ToggleDialogPinRequest)
    assert request.pinned is flag and isinstance(request.peer, types.InputDialogPeer)


async def test_too_many_pinned_chats(rig):
    backend, client = rig
    client.replies[m.ToggleDialogPinRequest] = errors.PinnedDialogsTooMuchError(None)
    with pytest.raises(BackendError, match="Unpin one first"):
        await backend.pin_chat(SARA, True)


@pytest.mark.parametrize(("unread", "flag"), [(True, True), (False, None)])
async def test_marking_unread(rig, unread, flag):
    backend, client = rig
    client.replies[m.MarkDialogUnreadRequest] = True
    await backend.mark_unread(SARA, unread)
    (request,) = asked(client, m.MarkDialogUnreadRequest)
    assert request.unread is flag


async def test_leaving_a_channel(rig):
    backend, client = rig
    client.replies[functions.channels.LeaveChannelRequest] = True
    await backend.leave(CHANNEL)
    (request,) = asked(client, functions.channels.LeaveChannelRequest)
    assert isinstance(request.channel, types.InputChannel)
    assert request.channel.channel_id == 30


async def test_leaving_a_basic_group(rig):
    backend, client = rig
    client.replies[m.DeleteChatUserRequest] = True
    await backend.leave(GROUP)
    (request,) = asked(client, m.DeleteChatUserRequest)
    assert request.chat_id == 40
    assert isinstance(request.user_id, types.InputUserSelf)


async def test_leaving_when_already_gone(rig):
    backend, client = rig
    client.replies[functions.channels.LeaveChannelRequest] = errors.UserNotParticipantError(None)
    await backend.leave(CHANNEL)


async def test_the_owner_cannot_leave(rig):
    backend, client = rig
    client.replies[functions.channels.LeaveChannelRequest] = errors.UserCreatorError(None)
    with pytest.raises(BackendError, match="owner"):
        await backend.leave(CHANNEL)


async def test_a_person_cannot_be_left(rig):
    backend, _client = rig
    with pytest.raises(BackendError, match="group or a channel"):
        await backend.leave(SARA)


def history(offset: int):
    return types.messages.AffectedHistory(pts=1, pts_count=1, offset=offset)


async def test_clearing_a_private_chat_for_everyone_repeats_until_done(rig):
    backend, client = rig
    client.replies[m.DeleteHistoryRequest] = [history(5), history(0)]
    await backend.clear_chat(SARA, 9, True)
    requests = asked(client, m.DeleteHistoryRequest)
    assert len(requests) == 2
    assert all(request.max_id == 0 and request.revoke is True for request in requests)
    assert asked(client, m.DeleteChatUserRequest) == []


async def test_clearing_a_channel_only_for_me_leaves_it(rig):
    backend, client = rig
    client.replies[functions.channels.LeaveChannelRequest] = True
    await backend.clear_chat(CHANNEL, 9, False)
    assert asked(client, functions.channels.DeleteHistoryRequest) == []
    assert asked(client, functions.channels.LeaveChannelRequest)


async def test_a_channel_is_left_when_its_history_cannot_be_wiped(rig):
    backend, client = rig
    client.replies[functions.channels.DeleteHistoryRequest] = errors.ChatAdminRequiredError(None)
    client.replies[functions.channels.LeaveChannelRequest] = True
    await backend.clear_chat(CHANNEL, 9, True)
    assert asked(client, functions.channels.LeaveChannelRequest)


async def test_clearing_a_basic_group_leaves_it(rig):
    backend, client = rig
    client.replies[m.DeleteHistoryRequest] = history(0)
    client.replies[m.DeleteChatUserRequest] = True
    await backend.clear_chat(GROUP, 4, False)
    (request,) = asked(client, m.DeleteHistoryRequest)
    assert request.max_id == 0 and request.revoke is None
    (left,) = asked(client, m.DeleteChatUserRequest)
    assert left.chat_id == 40 and left.revoke_history is None


async def test_an_owner_still_loses_the_dialog(rig):
    backend, client = rig
    client.replies[m.DeleteChatUserRequest] = errors.UserCreatorError(None)
    client.replies[m.DeleteHistoryRequest] = history(0)
    await backend.clear_chat(GROUP, 4, False)
    (request,) = asked(client, m.DeleteHistoryRequest)
    assert request.max_id == 0
