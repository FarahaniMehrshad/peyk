"""Read and change the settings of a group or a channel."""

from __future__ import annotations

import asyncio
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from telethon import errors, functions, types, utils

from peyk import images
from peyk.backend import convert
from peyk.backend.base import BackendError, ErrorKind
from peyk.models import (
    GENERAL_TOPIC_ID,
    AdminAction,
    AdminRights,
    Chat,
    ChatAdmin,
    ChatInvite,
    ChatMember,
    ChatSettings,
    ChatStats,
    ChatTopic,
    JoinRequest,
    Kind,
    MemberPermissions,
    User,
)
from peyk.store import is_channel_id
from peyk.text.sanitize import sanitize, sanitize_line

_BASIC = "A basic group does not have this."
_ADDITIONAL_ADMIN_RIGHTS = (
    "edit_stories",
    "delete_stories",
    "manage_direct_messages",
    "manage_ranks",
    "manage_linked_peers",
    "manage_welcome_messages",
)
_ADDITIONAL_MEMBER_RESTRICTIONS = (
    "send_games",
    "send_inline",
    "manage_topics",
    "edit_rank",
    "send_reactions",
    "manage_linked_peers",
)
_LOG_FILTERS = {
    "members": ("join", "leave", "invite", "ban", "unban", "kick", "unkick", "promote", "demote"),
    "settings": ("info", "settings", "pinned", "edit", "delete", "forums"),
    "invites": ("invites",),
    "calls": ("group_call",),
}


def _basic(chat_id: int) -> bool:
    return chat_id < 0 and not is_channel_id(chat_id)


def _require_channel(chat_id: int) -> None:
    if not is_channel_id(chat_id):
        raise BackendError(ErrorKind.REFUSED, _BASIC)


def _users(entities: list[Any]) -> dict[int, User]:
    found = {}
    for entity in entities:
        if isinstance(entity, types.User):
            found[entity.id] = User(entity.id, convert.name_of(entity), convert.username_of(entity))
    return found


def _rights(raw: Any) -> AdminRights:
    if raw is None:
        return AdminRights()
    return AdminRights(
        change_info=bool(raw.change_info),
        post=bool(raw.post_messages),
        edit=bool(raw.edit_messages),
        delete=bool(raw.delete_messages),
        ban=bool(raw.ban_users),
        invite=bool(raw.invite_users),
        pin=bool(raw.pin_messages),
        add_admins=bool(raw.add_admins),
        anonymous=bool(raw.anonymous),
        manage_call=bool(raw.manage_call),
        manage_topics=bool(raw.manage_topics),
        post_stories=bool(raw.post_stories),
        additional_rights=tuple(
            name for name in _ADDITIONAL_ADMIN_RIGHTS if getattr(raw, name, False)
        ),
    )


def _rights_of(rights: AdminRights) -> types.ChatAdminRights:
    return types.ChatAdminRights(
        change_info=rights.change_info or None,
        post_messages=rights.post or None,
        edit_messages=rights.edit or None,
        delete_messages=rights.delete or None,
        ban_users=rights.ban or None,
        invite_users=rights.invite or None,
        pin_messages=rights.pin or None,
        add_admins=rights.add_admins or None,
        anonymous=rights.anonymous or None,
        manage_call=rights.manage_call or None,
        other=True,
        manage_topics=rights.manage_topics or None,
        post_stories=rights.post_stories or None,
        **dict.fromkeys(rights.additional_rights, True),
    )


def _allowed(raw: Any, *names: str) -> bool:
    return raw is None or not any(getattr(raw, name, False) for name in names)


def _permissions(raw: Any) -> MemberPermissions:
    return MemberPermissions(
        send_text=_allowed(raw, "send_messages", "send_plain"),
        send_photos=_allowed(raw, "send_messages", "send_media", "send_photos"),
        send_videos=_allowed(raw, "send_messages", "send_media", "send_videos"),
        send_files=_allowed(raw, "send_messages", "send_media", "send_docs"),
        send_music=_allowed(raw, "send_messages", "send_media", "send_audios"),
        send_voice=_allowed(raw, "send_messages", "send_media", "send_voices"),
        send_round=_allowed(raw, "send_messages", "send_media", "send_roundvideos"),
        send_stickers=_allowed(raw, "send_messages", "send_stickers"),
        send_gifs=_allowed(raw, "send_messages", "send_gifs"),
        send_polls=_allowed(raw, "send_messages", "send_polls"),
        embed_links=_allowed(raw, "send_messages", "embed_links"),
        invite=_allowed(raw, "invite_users"),
        pin=_allowed(raw, "pin_messages"),
        change_info=_allowed(raw, "change_info"),
        additional_restrictions=tuple(
            name for name in _ADDITIONAL_MEMBER_RESTRICTIONS if getattr(raw, name, False)
        ),
        until=getattr(raw, "until_date", None),
    )


def _banned(permissions: MemberPermissions) -> types.ChatBannedRights:
    return types.ChatBannedRights(
        until_date=permissions.until,
        send_plain=not permissions.send_text or None,
        send_photos=not permissions.send_photos or None,
        send_videos=not permissions.send_videos or None,
        send_docs=not permissions.send_files or None,
        send_audios=not permissions.send_music or None,
        send_voices=not permissions.send_voice or None,
        send_roundvideos=not permissions.send_round or None,
        send_stickers=not permissions.send_stickers or None,
        send_gifs=not permissions.send_gifs or None,
        send_polls=not permissions.send_polls or None,
        embed_links=not permissions.embed_links or None,
        invite_users=not permissions.invite or None,
        pin_messages=not permissions.pin or None,
        change_info=not permissions.change_info or None,
        **dict.fromkeys(permissions.additional_restrictions, True),
    )


def _reactions(raw: Any) -> str:
    if raw is None or isinstance(raw, types.ChatReactionsNone):
        return "none"
    if isinstance(raw, types.ChatReactionsSome):
        marks = [item.emoticon for item in raw.reactions if isinstance(item, types.ReactionEmoji)]
        return " ".join(marks) or "none"
    return "all"


def _reaction_value(reactions: str) -> Any:
    if reactions == "all":
        return types.ChatReactionsAll()
    if reactions == "none" or not reactions.strip():
        return types.ChatReactionsNone()
    return types.ChatReactionsSome([types.ReactionEmoji(mark) for mark in reactions.split()])


def _invite(raw: Any, *, primary: bool = False) -> ChatInvite | None:
    if not isinstance(raw, types.ChatInviteExported) or not raw.link:
        return None
    expires = int(raw.expire_date.timestamp()) if raw.expire_date else 0
    return ChatInvite(
        raw.link,
        sanitize_line(raw.title or ""),
        raw.usage or 0,
        raw.usage_limit or 0,
        expires,
        bool(raw.request_needed),
        bool(raw.revoked),
        primary,
    )


def _uid(participant: Any) -> int:
    if getattr(participant, "user_id", None):
        return participant.user_id
    peer = getattr(participant, "peer", None)
    return getattr(peer, "user_id", 0)


def _member(participant: Any, user: User) -> ChatMember:
    name = type(participant).__name__
    if name.endswith("Creator"):
        return ChatMember(user, "creator")
    if name.endswith("Admin"):
        return ChatMember(user, "admin")
    rights = getattr(participant, "banned_rights", None)
    if rights and rights.view_messages:
        return ChatMember(user, "banned")
    if rights is not None:
        return ChatMember(user, "restricted", _permissions(rights))
    if name.endswith("Left"):
        return ChatMember(user, "left")
    return ChatMember(user, "member")


def _admin(participant: Any, user: User) -> ChatAdmin:
    creator = type(participant).__name__.endswith("Creator")
    rights = _rights(getattr(participant, "admin_rights", None))
    if creator and rights == AdminRights():
        rights = AdminRights(
            True,
            True,
            True,
            True,
            True,
            True,
            True,
            True,
            False,
            True,
            True,
            True,
        )
    return ChatAdmin(user, sanitize_line(getattr(participant, "rank", None) or ""), creator, rights)


def _log_filter(kind: str) -> Any:
    names = _LOG_FILTERS.get(kind)
    if not names:
        return None
    return types.ChannelAdminLogEventsFilter(**dict.fromkeys(names, True))


def _log_line(event: Any, people: dict[int, User]) -> AdminAction:
    who = people.get(event.user_id)
    name = who.name if who else "Someone"
    action = type(event.action).__name__.removeprefix("ChannelAdminLogEventAction")
    words = re.sub(r"([a-z])([A-Z])", r"\1 \2", action).lower() or "did something"
    when = event.date.strftime("%Y-%m-%d %H:%M") if event.date else ""
    return AdminAction(sanitize_line(f"{name} {words}"), when)


def _full_settings(chat_id: int, entity: Any, full: Any, chats: list[Any]) -> ChatSettings:
    linked = next((chat for chat in chats if chat.id == full.linked_chat_id), None)
    creator = bool(getattr(entity, "creator", False))
    mine = _rights(getattr(entity, "admin_rights", None))
    invite = _invite(getattr(full, "exported_invite", None), primary=True)
    kind = Kind.CHANNEL if getattr(entity, "broadcast", False) else Kind.GROUP
    return ChatSettings(
        chat_id=chat_id,
        title=convert.name_of(entity),
        about=sanitize(full.about or ""),
        kind=kind,
        basic=False,
        creator=creator,
        can_edit=creator or mine.change_info,
        username=convert.username_of(entity),
        members=getattr(full, "participants_count", None),
        admins=getattr(full, "admins_count", None),
        banned=getattr(full, "banned_count", None),
        invite=invite.link if invite else "",
        linked_id=utils.get_peer_id(types.PeerChannel(full.linked_chat_id))
        if full.linked_chat_id
        else 0,
        linked_title=convert.name_of(linked) if linked else "",
        signatures=bool(getattr(entity, "signatures", False)),
        signature_profiles=bool(getattr(entity, "signature_profiles", False)),
        slowmode=full.slowmode_seconds or 0,
        forum=bool(getattr(entity, "forum", False)),
        join_request=bool(getattr(entity, "join_request", False)),
        noforwards=bool(getattr(entity, "noforwards", False)),
        prehistory_hidden=bool(full.hidden_prehistory),
        ttl=full.ttl_period or 0,
        reactions=_reactions(full.available_reactions),
        reactions_limit=full.reactions_limit or 0,
        can_view_stats=bool(full.can_view_stats),
        requests_pending=full.requests_pending or 0,
        photo=not isinstance(getattr(entity, "photo", None), (types.ChatPhotoEmpty, type(None))),
        can_delete=creator,
        permissions=_permissions(getattr(entity, "default_banned_rights", None)),
    )


async def load_settings(backend: Any, chat_id: int) -> ChatSettings:
    client = backend._need_client()
    if is_channel_id(chat_id):
        result = await backend._call(client(functions.channels.GetFullChannelRequest(chat_id)))
        entity = next(chat for chat in result.chats if chat.id == result.full_chat.id)
        return _full_settings(chat_id, entity, result.full_chat, result.chats)
    if chat_id >= 0:
        raise BackendError(ErrorKind.REFUSED, "This chat has no settings.")
    result = await backend._call(client(functions.messages.GetFullChatRequest(-chat_id)))
    entity = next(chat for chat in result.chats if chat.id == -chat_id)
    full = result.full_chat
    creator = bool(getattr(entity, "creator", False))
    invite = _invite(getattr(full, "exported_invite", None), primary=True)
    participants = getattr(full.participants, "participants", ())
    return ChatSettings(
        chat_id=chat_id,
        title=convert.name_of(entity),
        about=sanitize(getattr(full, "about", None) or ""),
        kind=Kind.GROUP,
        basic=True,
        creator=creator,
        can_edit=creator or _rights(getattr(entity, "admin_rights", None)).change_info,
        members=getattr(entity, "participants_count", None),
        admins=sum(type(row).__name__.endswith(("Creator", "Admin")) for row in participants),
        invite=invite.link if invite else "",
        photo=not isinstance(getattr(entity, "photo", None), (types.ChatPhotoEmpty, type(None))),
        can_delete=creator,
    )


async def _photo(backend: Any, path: str) -> Any:
    if not path:
        return types.InputChatPhotoEmpty()
    client = backend._need_client()
    data = await asyncio.to_thread(images.as_photo, Path(path))
    if not data:
        raise BackendError(ErrorKind.REFUSED, "Choose an image Telegram can use as a photo.")
    uploaded = await backend._call(client.upload_file(data, file_name="photo.jpg"))
    return types.InputChatUploadedPhoto(uploaded)


async def set_title(backend: Any, chat_id: int, title: str) -> None:
    client = backend._need_client()
    title = sanitize_line(title)
    if not title:
        raise BackendError(ErrorKind.REFUSED, "The name cannot be empty.")
    if is_channel_id(chat_id):
        request = functions.channels.EditTitleRequest(chat_id, title)
    elif _basic(chat_id):
        request = functions.messages.EditChatTitleRequest(-chat_id, title)
    else:
        raise BackendError(ErrorKind.REFUSED, "This chat has no settings.")
    await backend._call(client(request))


async def set_about(backend: Any, chat_id: int, about: str) -> None:
    request = functions.messages.EditChatAboutRequest(chat_id, sanitize(about))
    await backend._call(backend._need_client()(request))


async def set_photo(backend: Any, chat_id: int, path: str) -> None:
    client = backend._need_client()
    photo = await _photo(backend, path)
    if is_channel_id(chat_id):
        request = functions.channels.EditPhotoRequest(chat_id, photo)
    elif _basic(chat_id):
        request = functions.messages.EditChatPhotoRequest(-chat_id, photo)
    else:
        raise BackendError(ErrorKind.REFUSED, "This chat has no settings.")
    await backend._call(client(request))


async def set_username(backend: Any, chat_id: int, username: str) -> None:
    _require_channel(chat_id)
    request = functions.channels.UpdateUsernameRequest(chat_id, sanitize_line(username).lstrip("@"))
    await backend._call(backend._need_client()(request))


async def invite_links(backend: Any, chat_id: int) -> list[ChatInvite]:
    client = backend._need_client()
    settings = await load_settings(backend, chat_id)
    found = {settings.invite: ChatInvite(settings.invite, primary=True)} if settings.invite else {}
    if _basic(chat_id):
        return list(found.values())
    offset_date = offset_link = None
    seen = 0
    while True:
        request = functions.messages.GetExportedChatInvitesRequest(
            chat_id,
            types.InputUserSelf(),
            100,
            offset_date=offset_date,
            offset_link=offset_link,
        )
        result = await backend._call(client(request))
        for raw in result.invites:
            invite = _invite(raw, primary=getattr(raw, "link", None) == settings.invite)
            if invite:
                found[invite.link] = invite
        seen += len(result.invites)
        if not result.invites or seen >= result.count:
            return list(found.values())
        last = result.invites[-1]
        offset_date, offset_link = last.date, last.link


async def create_invite(
    backend: Any,
    chat_id: int,
    *,
    limit: int,
    expires: int,
    request: bool,
    title: str,
) -> ChatInvite:
    if _basic(chat_id) and (limit or expires or request or title):
        raise BackendError(ErrorKind.REFUSED, _BASIC)
    when = datetime.fromtimestamp(expires, UTC) if expires else None
    call = functions.messages.ExportChatInviteRequest(
        chat_id,
        request_needed=request or None,
        expire_date=when,
        usage_limit=limit or None,
        title=sanitize_line(title) or None,
        legacy_revoke_permanent=_basic(chat_id) or None,
    )
    raw = await backend._call(backend._need_client()(call))
    invite = _invite(raw, primary=_basic(chat_id))
    if invite is None:
        raise BackendError(ErrorKind.OTHER, "Telegram did not return an invite link.")
    return invite


async def revoke_invite(backend: Any, chat_id: int, link: str) -> None:
    request = functions.messages.EditExportedChatInviteRequest(chat_id, link, revoked=True)
    await backend._call(backend._need_client()(request))


async def discussion_groups(backend: Any) -> list[Chat]:
    client = backend._need_client()
    result = await backend._call(client(functions.channels.GetGroupsForDiscussionRequest()))
    return [
        chat
        for entity in result.chats
        if isinstance(entity, types.Channel)
        and (chat := convert.chat_from_entity(entity, 0, {})) is not None
        and chat.kind is Kind.GROUP
    ]


async def set_discussion(backend: Any, chat_id: int, group_id: int) -> None:
    _require_channel(chat_id)
    group = types.InputChannelEmpty() if not group_id else group_id
    request = functions.channels.SetDiscussionGroupRequest(chat_id, group)

    async def resolve(client: Any, utils: Any) -> None:
        request.broadcast = utils.get_input_channel(
            await client.get_input_entity(request.broadcast)
        )
        if not isinstance(request.group, types.InputChannelEmpty):
            request.group = utils.get_input_channel(await client.get_input_entity(request.group))

    request.resolve = resolve  # type: ignore[method-assign]
    await backend._call(backend._need_client()(request))


async def set_signatures(backend: Any, chat_id: int, on: bool, profiles: bool) -> None:
    _require_channel(chat_id)
    request = functions.channels.ToggleSignaturesRequest(
        chat_id,
        signatures_enabled=on or None,
        profiles_enabled=profiles or None,
    )
    await backend._call(backend._need_client()(request))


async def set_permissions(backend: Any, chat_id: int, permissions: MemberPermissions) -> None:
    _require_channel(chat_id)
    request = functions.messages.EditChatDefaultBannedRightsRequest(chat_id, _banned(permissions))
    await backend._call(backend._need_client()(request))


async def set_slow_mode(backend: Any, chat_id: int, seconds: int) -> None:
    _require_channel(chat_id)
    request = functions.channels.ToggleSlowModeRequest(chat_id, seconds)
    await backend._call(backend._need_client()(request))


async def set_history_hidden(backend: Any, chat_id: int, hidden: bool) -> None:
    _require_channel(chat_id)
    request = functions.channels.TogglePreHistoryHiddenRequest(chat_id, hidden)
    await backend._call(backend._need_client()(request))


async def set_noforwards(backend: Any, chat_id: int, on: bool) -> None:
    request = functions.messages.ToggleNoForwardsRequest(chat_id, on)
    await backend._call(backend._need_client()(request))


async def set_join_request(backend: Any, chat_id: int, on: bool) -> None:
    _require_channel(chat_id)
    request = functions.channels.ToggleJoinRequestRequest(chat_id, on)
    await backend._call(backend._need_client()(request))


async def set_reactions(backend: Any, chat_id: int, reactions: str | None, limit: int) -> None:
    _require_channel(chat_id)
    client = backend._need_client()
    if reactions is None:
        result = await backend._call(client(functions.channels.GetFullChannelRequest(chat_id)))
        available = result.full_chat.available_reactions or types.ChatReactionsNone()
    else:
        available = _reaction_value(reactions)
    request = functions.messages.SetChatAvailableReactionsRequest(
        chat_id,
        available,
        reactions_limit=limit or None,
    )
    await backend._call(client(request))


async def set_forum(backend: Any, chat_id: int, on: bool) -> None:
    _require_channel(chat_id)
    request = functions.channels.ToggleForumRequest(chat_id, on, tabs=on, sidebar=False)
    await backend._call(backend._need_client()(request))


async def set_ttl(backend: Any, chat_id: int, seconds: int) -> None:
    request = functions.messages.SetHistoryTTLRequest(chat_id, seconds)
    await backend._call(backend._need_client()(request))


async def _participants(backend: Any, chat_id: int, filt: Any) -> dict[int, tuple[Any, User]]:
    client = backend._need_client()
    people: dict[int, tuple[Any, User]] = {}
    if is_channel_id(chat_id):
        offset = 0
        while True:
            request = functions.channels.GetParticipantsRequest(chat_id, filt, offset, 200, 0)
            result = await backend._call(client(request))
            rows = result.participants
            users = _users(result.users)
            for row in rows:
                user_id = _uid(row)
                if user_id in users:
                    people[user_id] = (row, users[user_id])
            offset += len(rows)
            if not rows or offset >= result.count:
                return people
    result = await backend._call(client(functions.messages.GetFullChatRequest(-chat_id)))
    rows = getattr(result.full_chat.participants, "participants", ())
    users = _users(result.users)
    return {_uid(row): (row, users[_uid(row)]) for row in rows if _uid(row) in users}


async def admins(backend: Any, chat_id: int) -> list[ChatAdmin]:
    people = await _participants(backend, chat_id, types.ChannelParticipantsAdmins())
    return [
        _admin(row, user)
        for row, user in people.values()
        if type(row).__name__.endswith(("Creator", "Admin"))
    ]


async def set_admin(
    backend: Any,
    chat_id: int,
    user_id: int,
    rights: AdminRights | None,
    rank: str,
) -> None:
    client = backend._need_client()
    if is_channel_id(chat_id):
        granted = types.ChatAdminRights() if rights is None else _rights_of(rights)
        request = functions.channels.EditAdminRequest(
            chat_id,
            user_id,
            granted,
            sanitize_line(rank),
        )
        await backend._call(client(request))
        return
    if not _basic(chat_id):
        raise BackendError(ErrorKind.REFUSED, "This chat has no settings.")
    request = functions.messages.EditChatAdminRequest(-chat_id, user_id, rights is not None)
    await backend._call(client(request))


async def chat_members(
    backend: Any,
    chat_id: int,
    query: str,
    *,
    banned: bool = False,
) -> list[ChatMember]:
    if banned:
        _require_channel(chat_id)
    filt = (
        types.ChannelParticipantsKicked(query)
        if banned
        else types.ChannelParticipantsSearch(
            query,
        )
    )
    people = await _participants(backend, chat_id, filt)
    members = [_member(row, user) for row, user in people.values()]
    if query and _basic(chat_id):
        folded = query.casefold()
        members = [
            member
            for member in members
            if folded in member.user.name.casefold() or folded in member.user.username.casefold()
        ]
    return members


async def add_member(backend: Any, chat_id: int, username: str) -> None:
    client = backend._need_client()
    try:
        peer = await backend._call(client.get_input_entity(username))
    except BackendError as error:
        if isinstance(
            error.__cause__,
            (ValueError, errors.UsernameInvalidError, errors.UsernameNotOccupiedError),
        ):
            raise BackendError(ErrorKind.REFUSED, "That username was not found.") from error
        raise
    if not isinstance(peer, types.InputPeerUser):
        raise BackendError(ErrorKind.REFUSED, "Enter a person's Telegram username.")
    if is_channel_id(chat_id):
        request = functions.channels.InviteToChannelRequest(chat_id, [peer])
    elif _basic(chat_id):
        request = functions.messages.AddChatUserRequest(-chat_id, peer, fwd_limit=0)
    else:
        raise BackendError(ErrorKind.REFUSED, "This chat has no settings.")
    result = await backend._call(client(request))
    if getattr(result, "missing_invitees", ()):
        raise BackendError(ErrorKind.REFUSED, "Telegram did not allow this person to be added.")


async def set_member(
    backend: Any,
    chat_id: int,
    user_id: int,
    action: str,
    permissions: MemberPermissions | None,
) -> None:
    client = backend._need_client()
    if _basic(chat_id):
        if action != "kick":
            raise BackendError(ErrorKind.REFUSED, "A basic group can only remove a member.")
        request = functions.messages.DeleteChatUserRequest(-chat_id, user_id)
        await backend._call(client(request))
        return
    if not is_channel_id(chat_id):
        raise BackendError(ErrorKind.REFUSED, "This chat has no settings.")
    if action == "kick":
        # If clearing the ban fails, the user can still rejoin after it expires.
        until = datetime.now(UTC) + timedelta(minutes=1)
        kick = functions.channels.EditBannedRequest(
            chat_id,
            user_id,
            types.ChatBannedRights(until, view_messages=True),
        )
        await backend._call(client(kick))
        await asyncio.sleep(0.5)
        rights = types.ChatBannedRights(until_date=None)
    elif action == "ban":
        rights = types.ChatBannedRights(until_date=None, view_messages=True)
    elif action == "unban":
        rights = types.ChatBannedRights(until_date=None)
    elif action == "restrict":
        permissions = permissions or MemberPermissions()
        until = permissions.until
        if (
            until
            and 0 < until.timestamp() <= (datetime.now(UTC) + timedelta(seconds=30)).timestamp()
        ):
            raise BackendError(ErrorKind.REFUSED, "The restriction is expiring. Reopen the member.")
        rights = _banned(permissions)
    else:
        raise BackendError(ErrorKind.REFUSED, "That member action is unknown.")
    request = functions.channels.EditBannedRequest(chat_id, user_id, rights)
    await backend._call(client(request))


async def join_requests(backend: Any, chat_id: int) -> list[JoinRequest]:
    _require_channel(chat_id)
    client = backend._need_client()
    peer = await backend._call(client.get_input_entity(chat_id))
    offset_date = None
    offset_user = types.InputUserEmpty()
    found: dict[int, JoinRequest] = {}
    seen = 0
    while True:
        request = functions.messages.GetChatInviteImportersRequest(
            peer,
            offset_date,
            offset_user,
            100,
            requested=True,
        )

        async def resolve(_client: Any, _utils: Any) -> None:
            # The peer and offset are already resolved, including InputUserEmpty.
            pass

        request.resolve = resolve  # type: ignore[method-assign]
        result = await backend._call(client(request))
        people = _users(result.users)
        for row in result.importers:
            if row.user_id in people and row.date:
                found[row.user_id] = JoinRequest(
                    people[row.user_id],
                    sanitize(row.about or ""),
                    int(row.date.timestamp()),
                )
        seen += len(result.importers)
        if not result.importers or seen >= result.count:
            return list(found.values())
        last = result.importers[-1]
        offset_date = last.date
        offset_user = utils.get_input_user(
            await backend._call(client.get_input_entity(last.user_id))
        )


async def answer_request(backend: Any, chat_id: int, user_id: int, approve: bool) -> None:
    _require_channel(chat_id)
    request = functions.messages.HideChatJoinRequestRequest(chat_id, user_id, approved=approve)
    await backend._call(backend._need_client()(request))


async def answer_all_requests(backend: Any, chat_id: int, approve: bool) -> None:
    _require_channel(chat_id)
    request = functions.messages.HideAllChatJoinRequestsRequest(chat_id, approved=approve or None)
    await backend._call(backend._need_client()(request))


async def topics(backend: Any, chat_id: int) -> list[ChatTopic]:
    _require_channel(chat_id)
    client = backend._need_client()
    offset_date, offset_id, offset_topic = None, 0, 0
    found: dict[int, ChatTopic] = {}
    seen = 0
    while True:
        request = functions.messages.GetForumTopicsRequest(
            chat_id,
            offset_date,
            offset_id,
            offset_topic,
            100,
        )
        result = await backend._call(client(request))
        page = [topic for topic in result.topics if isinstance(topic, types.ForumTopic)]
        for topic in page:
            found[topic.id] = ChatTopic(topic.id, sanitize_line(topic.title), bool(topic.closed))
        seen += len(result.topics)
        if not page or seen >= result.count:
            return list(found.values())
        last = page[-1]
        if last.id == offset_topic:
            return list(found.values())
        dates = {
            message.id: message.date for message in result.messages if hasattr(message, "date")
        }
        offset_date = last.date if result.order_by_create_date else dates.get(last.top_message)
        offset_id, offset_topic = last.top_message, last.id


async def create_topic(backend: Any, chat_id: int, title: str) -> ChatTopic:
    _require_channel(chat_id)
    title = sanitize_line(title)
    if not title:
        raise BackendError(ErrorKind.REFUSED, "The topic needs a name.")
    request = functions.messages.CreateForumTopicRequest(chat_id, title)
    result = await backend._call(backend._need_client()(request))
    for update in getattr(result, "updates", ()):
        if isinstance(update, types.UpdateMessageID) and update.random_id == request.random_id:
            return ChatTopic(update.id, title)
        message = getattr(update, "message", None)
        if isinstance(getattr(message, "action", None), types.MessageActionTopicCreate):
            return ChatTopic(message.id, title)
    raise BackendError(ErrorKind.OTHER, "Telegram did not return the new topic.")


async def set_topic(
    backend: Any,
    chat_id: int,
    topic_id: int,
    *,
    title: str,
    closed: bool | None,
    delete: bool,
) -> None:
    _require_channel(chat_id)
    client = backend._need_client()
    if delete:
        if topic_id == GENERAL_TOPIC_ID:
            raise BackendError(ErrorKind.REFUSED, "The General topic cannot be deleted.")
        request = functions.messages.DeleteTopicHistoryRequest(chat_id, topic_id)
        while True:
            result = await backend._call(client(request))
            if not result.offset:
                return
    request = functions.messages.EditForumTopicRequest(
        chat_id,
        topic_id,
        title=sanitize_line(title) or None,
        closed=closed,
    )
    await backend._call(client(request))


async def admin_log(backend: Any, chat_id: int, kind: str) -> list[AdminAction]:
    _require_channel(chat_id)
    request = functions.channels.GetAdminLogRequest(
        chat_id,
        "",
        0,
        0,
        50,
        events_filter=_log_filter(kind),
    )
    result = await backend._call(backend._need_client()(request))
    people = _users(result.users)
    return [_log_line(event, people) for event in result.events]


async def chat_stats(backend: Any, chat_id: int) -> ChatStats:
    _require_channel(chat_id)
    client = backend._need_client()
    entity = await backend._call(client.get_entity(chat_id))
    if getattr(entity, "broadcast", False):
        stats = await backend._call(
            _request_stats(
                client,
                functions.stats.GetBroadcastStatsRequest(chat_id),
            )
        )
        total = stats.enabled_notifications.total or 1
        share = int(stats.enabled_notifications.part / total * 100)
        lines = (
            f"Followers {int(stats.followers.current)}",
            f"Views per post {int(stats.views_per_post.current)}",
            f"Shares per post {int(stats.shares_per_post.current)}",
            f"Notifications on {share}%",
        )
    else:
        stats = await backend._call(
            _request_stats(
                client,
                functions.stats.GetMegagroupStatsRequest(chat_id),
            )
        )
        lines = (
            f"Members {int(stats.members.current)}",
            f"Messages {int(stats.messages.current)}",
            f"Viewers {int(stats.viewers.current)}",
            f"Posters {int(stats.posters.current)}",
        )
    return ChatStats(tuple(sanitize_line(line) for line in lines))


async def _request_stats(client: Any, request: Any) -> Any:
    try:
        return await client(request)
    except errors.StatsMigrateError as error:
        sender = await client._borrow_exported_sender(error.dc)
        try:
            return await client._call(sender, request)
        finally:
            await client._return_exported_sender(sender)


async def delete_chat(backend: Any, chat_id: int) -> None:
    client = backend._need_client()
    if is_channel_id(chat_id):
        request = functions.channels.DeleteChannelRequest(chat_id)
    elif _basic(chat_id):
        request = functions.messages.DeleteChatRequest(-chat_id)
    else:
        raise BackendError(ErrorKind.REFUSED, "This chat has no settings.")
    result = await backend._call(client(request))
    if result is False:
        raise BackendError(ErrorKind.REFUSED, "Telegram did not delete the chat.")
