"""The real backend. The only module that talks to Telethon's client."""

from __future__ import annotations

import asyncio
import io
import logging
import mimetypes
from collections import OrderedDict
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, BinaryIO, TypeVar

from telethon import TelegramClient, errors, events, functions, types, utils
from telethon.network.connection import (
    ConnectionTcpFull,
    ConnectionTcpMTProxyRandomizedIntermediate,
)
from telethon.tl.custom.file import File

from peyk import __version__, animation, images
from peyk.backend import convert, manage
from peyk.backend.base import (
    AuthStep,
    BackendError,
    ChatFlags,
    CodeSent,
    ErrorKind,
    Event,
    EventListener,
    FoldersChanged,
    InboxRead,
    Link,
    LinkListener,
    MessageAdded,
    MessageChanged,
    MessagesPinned,
    MessagesRemoved,
    OutboxRead,
    PinsChanged,
    Progress,
    ReactionsChanged,
    Typing,
    Unsubscribe,
)
from peyk.backend.proxy import Proxy
from peyk.backend.session import EncryptedSession, SessionUnreadable, remove_session
from peyk.files import Source, safe_name
from peyk.loop import use_lazy_tasks
from peyk.models import (
    Attachment,
    ButtonResult,
    Chat,
    Folder,
    Found,
    Kind,
    Media,
    Message,
    Profile,
    Reaction,
    ReactionChoice,
    ReactionMenu,
    Span,
    StickerPack,
    User,
    VoiceNote,
)
from peyk.store import is_channel_id
from peyk.text import markup
from peyk.text.sanitize import sanitize, sanitize_line
from peyk.text.telegram_links import ChatLink

log = logging.getLogger(__name__)
T = TypeVar("T")

CONNECT_TIMEOUT = 30
CALL_TIMEOUT = 30
FLOOD_SLEEP = 15  # shorter waits are absorbed silently once signed in
BATCH = 100
SEARCH_BATCH = 30
STALL = 60  # seconds without progress before a transfer is given up
MAX_REMEMBERED = 2000  # messages with files
MENU_LASTS = 600  # seconds
MAX_CUSTOM = 100  # per request
MOST_REACTIONS, MOST_WITH_PREMIUM = 1, 3
MUTED_FOREVER = 2**31 - 1  # what Telegram takes for ever
_OFFLINE = "Could not reach Telegram. Check your connection or proxy."
_SHARED_FILTERS = {
    "photos": types.InputMessagesFilterPhotos,
    "videos": types.InputMessagesFilterVideo,
    "voice": types.InputMessagesFilterVoice,
    "music": types.InputMessagesFilterMusic,
    "files": types.InputMessagesFilterDocument,
    "links": types.InputMessagesFilterUrl,
}

_CODE_PLACES: dict[type, str] = {
    types.auth.SentCodeTypeApp: "to your other Telegram apps",
    types.auth.SentCodeTypeSms: "by SMS",
    types.auth.SentCodeTypeSmsWord: "by SMS, as a word",
    types.auth.SentCodeTypeSmsPhrase: "by SMS, as a phrase",
    types.auth.SentCodeTypeFirebaseSms: "by SMS",
    types.auth.SentCodeTypeCall: "by phone call",
    types.auth.SentCodeTypeFlashCall: "by a short phone call",
    types.auth.SentCodeTypeMissedCall: "by a missed call (the last digits of its number)",
    types.auth.SentCodeTypeEmailCode: "by email",
    types.auth.SentCodeTypeFragmentSms: "to your Fragment account",
}


_NO_WRITING = "You cannot write in this chat."
_NO_FILES = "This chat does not allow files of this kind."
_BAD_PHOTO = "Telegram cannot use this picture as a photo. Send it as a file."
_LOST_PARTS = "The upload was incomplete."
_REFUSALS: dict[type, str] = {
    errors.ChatWriteForbiddenError: _NO_WRITING,
    errors.ChatSendPlainForbiddenError: _NO_WRITING,
    errors.ChatRestrictedError: _NO_WRITING,
    errors.ChatGuestSendForbiddenError: "You have to join this group to write in it.",
    errors.UserBannedInChannelError: "You are not allowed to write in public groups.",
    errors.ChannelPrivateError: "You have no access to this chat.",
    errors.UsernameInvalidError: "This Telegram username is invalid.",
    errors.UsernameNotOccupiedError: "This Telegram username was not found.",
    errors.InviteHashExpiredError: "This Telegram invite has expired.",
    errors.InviteHashInvalidError: "This Telegram invite is invalid.",
    errors.ChatAdminRequiredError: "Only admins of this chat can do that.",
    errors.UserIsBlockedError: "This person does not accept your messages.",
    errors.YouBlockedUserError: "You have blocked this person.",
    errors.InputUserDeactivatedError: "This account was deleted.",
    errors.PeerFloodError: "Telegram limits messages from your account to strangers.",
    errors.MessageTooLongError: "The message is too long.",
    errors.MediaCaptionTooLongError: "The caption is too long.",
    errors.ChatSendMediaForbiddenError: _NO_FILES,
    errors.ChatSendPhotosForbiddenError: _NO_FILES,
    errors.ChatSendVideosForbiddenError: _NO_FILES,
    errors.ChatSendGifsForbiddenError: "This chat does not allow GIFs.",
    errors.ChatSendVoicesForbiddenError: "This chat does not allow voice messages.",
    errors.VoiceMessagesForbiddenError: "This person does not accept voice messages.",
    errors.ChatSendStickersForbiddenError: "This chat does not allow stickers.",
    errors.StickersetInvalidError: "This sticker set no longer exists.",
    errors.PhotoInvalidDimensionsError: _BAD_PHOTO,
    errors.PhotoExtInvalidError: _BAD_PHOTO,
    errors.PhotoInvalidError: _BAD_PHOTO,
    errors.PhotoSaveFileInvalidError: _BAD_PHOTO,
    errors.FilePartsInvalidError: "The file is too large for Telegram.",
    errors.FilePartMissingError: _LOST_PARTS,
    errors.FilePart0MissingError: _LOST_PARTS,
    errors.MessageAuthorRequiredError: "You can only edit your own messages.",
    errors.MessageEditTimeExpiredError: "This message is too old to edit.",
    errors.MessageIdInvalidError: "That message no longer exists.",
    errors.ReactionInvalidError: "This reaction is not allowed here.",
    errors.ReactionsTooManyError: "This message has too many different reactions already.",
    errors.PremiumAccountRequiredError: "That needs Telegram Premium.",
    errors.MessageDeleteForbiddenError: "You cannot delete this message for everyone.",
    errors.ChatForwardsRestrictedError: "This chat does not allow forwarding.",
    errors.PinnedDialogsTooMuchError: (
        "You have pinned as many chats as Telegram allows. Unpin one first."
    ),
    errors.PinRestrictedError: "You are not allowed to pin messages here.",
    errors.UserCreatorError: "Make someone else the owner before you leave.",
}
# Codes that Telethon has no class for.
_REFUSAL_CODES: dict[str, str] = {
    "REPLY_MESSAGE_ID_INVALID": "The message you are replying to was deleted.",
    "PRIVACY_PREMIUM_REQUIRED": "This person only accepts messages from Premium users.",
    "CHAT_SEND_WEBPAGE_FORBIDDEN": "Links are not allowed in this chat.",
    "CHAT_SEND_DOCS_FORBIDDEN": _NO_FILES,
    "CHAT_SEND_AUDIOS_FORBIDDEN": _NO_FILES,
    "IMAGE_PROCESS_FAILED": _BAD_PHOTO,
    "ANONYMOUS_REACTIONS_DISABLED": "Anonymous admins cannot react here.",
    "CHAT_SEND_REACTIONS_FORBIDDEN": "Reactions are not allowed in this chat.",
    "CHAT_LINK_EXISTS": "That group already has a linked channel.",
    "MEGAGROUP_PREHISTORY_HIDDEN": "Make the group's message history visible before linking it.",
    "LIMIT_PER_POST_INVALID": "Telegram does not allow that reaction limit.",
    "USAGE_LIMIT_INVALID": "Telegram does not allow that invite usage limit.",
}
_STALE_REFERENCE = (
    errors.FileReferenceExpiredError,
    errors.FileReferenceInvalidError,
    errors.FileReferenceEmptyError,
    errors.FilerefUpgradeNeededError,
)


@dataclass(frozen=True, slots=True)
class Uploaded:
    handle: Any
    attachment: Attachment | VoiceNote
    as_photo: bool


def make_client(path: Path, api_id: int, api_hash: str, proxy: Proxy | None) -> TelegramClient:
    options: dict[str, Any] = {"connection": ConnectionTcpFull}
    if proxy and proxy.kind == "mtproxy":
        options["connection"] = ConnectionTcpMTProxyRandomizedIntermediate
        # Always with the dd prefix: Telethon strips it, and would otherwise strip
        # a plain secret that happens to start with dd or ee.
        options["proxy"] = (proxy.host, proxy.port, "dd" + proxy.secret)
    elif proxy:
        options["proxy"] = (
            proxy.kind,
            proxy.host,
            proxy.port,
            True,
            proxy.username or None,
            proxy.password or None,
        )
    return TelegramClient(
        EncryptedSession(path),
        api_id,
        api_hash,
        connection_retries=3,
        retry_delay=1,
        timeout=10,
        flood_sleep_threshold=0,  # tell the user instead of silently waiting
        device_model="Peyk",
        system_version="Windows",
        app_version=__version__,
        base_logger=logging.getLogger("telethon"),
        **options,
    )


class TelegramBackend:
    def __init__(
        self,
        session_path: Path,
        api_id: int,
        api_hash: str,
        proxy: Proxy | None = None,
        client_factory: Callable[..., Any] = make_client,
    ) -> None:
        self._path = session_path
        self._api_id = api_id
        self._api_hash = api_hash
        self._proxy = proxy
        self._factory = client_factory
        self._client: Any = None
        self._phone = ""
        self._code_hash = ""
        self._watcher: asyncio.Task[None] | None = None
        self._listeners: list[LinkListener] = []
        self._event_listeners: list[EventListener] = []
        self._me = 0
        self._known: set[int] = set()
        self._default_mute: dict[Kind, float] = {}
        # Raw messages that have files: these carry what it takes to fetch them.
        self._raws: OrderedDict[tuple[int, int], Any] = OrderedDict()
        self._premium = False
        self._custom: dict[int, str] = {}  # what stands in for custom emoji
        self._choices: list[tuple[ReactionChoice, bool]] | None = None  # needs Premium?
        self._menus: dict[int, tuple[float, ReactionMenu]] = {}
        # Stickers and GIFs, with the hash that says whether they changed.
        self._sets_hash = 0
        self._sets: list[Any] = []
        self._lists: dict[str, tuple[int, tuple[Media, ...]]] = {}
        self._set_stickers: dict[int, tuple[int, tuple[Media, ...]]] = {}
        self._documents: dict[int, tuple[Any, str]] = {}  # with the list it came from
        self.link = Link.OFFLINE

    # -- connection ---------------------------------------------------------

    def on_link(self, listener: LinkListener) -> Unsubscribe:
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    def _set_link(self, link: Link) -> None:
        if link is not self.link:
            self.link = link
            for listener in list(self._listeners):
                listener(link)

    async def connect(self) -> AuthStep:
        use_lazy_tasks()
        await self._stop_watching()
        self._set_link(Link.CONNECTING)
        log.info("connecting, proxy: %s", self._proxy.kind if self._proxy else "none")
        try:
            with _translated():
                if self._client is None:
                    self._client = self._factory(
                        self._path, self._api_id, self._api_hash, self._proxy
                    )
                    self._subscribe(self._client)
                async with asyncio.timeout(CONNECT_TIMEOUT):
                    await self._client.connect()
                    ready = await self._authorized()
        except BaseException as error:
            log.info("connecting failed: %s", type(error.__cause__ or error).__name__)
            self._set_link(Link.OFFLINE)
            await self._drop_client()
            if self._proxy and isinstance(error, BackendError) and error.kind is ErrorKind.NETWORK:
                error.message = f"Could not reach Telegram through {self._proxy.describe()}."
            raise
        log.info("connected, signed in: %s", ready)
        self._set_link(Link.ONLINE)
        self._watcher = asyncio.create_task(self._watch())
        return AuthStep.READY if ready else AuthStep.PHONE

    async def _authorized(self) -> bool:
        # Telethon's own check reports any server error as "not signed in".
        try:
            await self._client(functions.updates.GetStateRequest())
        except (errors.UnauthorizedError, errors.AuthKeyError):
            return False
        return True

    async def _watch(self) -> None:
        """Report link changes, and reconnect when Telethon stops trying."""
        gone = self._client.disconnected
        delay = 1
        while True:
            await asyncio.sleep(1)
            if not gone.done():
                self._set_link(Link.ONLINE if self._transport_up() else Link.CONNECTING)
                delay = 1
                continue
            if not gone.cancelled():
                gone.exception()  # retrieved, so asyncio does not complain
            if self._client.is_connected():  # it only moved to another data centre
                gone = self._client.disconnected
                continue
            self._set_link(Link.OFFLINE)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 30)
            self._set_link(Link.CONNECTING)
            try:
                async with asyncio.timeout(CONNECT_TIMEOUT):
                    await self._client.connect()
            except Exception as error:
                log.info("reconnect failed: %s", type(error).__name__)
                continue
            gone = self._client.disconnected

    def _transport_up(self) -> bool:
        # Telethon reports "connected" while it is retrying; the sender knows better.
        sender = getattr(self._client, "_sender", None)
        probe = getattr(sender, "_transport_connected", None)
        return bool(probe()) if probe else bool(self._client.is_connected())

    async def _stop_watching(self) -> None:
        if self._watcher:
            self._watcher.cancel()
            await asyncio.gather(self._watcher, return_exceptions=True)
            self._watcher = None

    async def _drop_client(self) -> None:
        client, self._client = self._client, None
        if client is None:
            return
        try:
            async with asyncio.timeout(5):
                await client.disconnect()
        except Exception as error:
            log.info("disconnect failed: %s", type(error).__name__)

    async def close(self) -> None:
        await self._stop_watching()
        await self._drop_client()
        self._set_link(Link.OFFLINE)

    # -- signing in ---------------------------------------------------------

    async def _call(self, work: Awaitable[T]) -> T:
        with _translated():
            async with asyncio.timeout(CALL_TIMEOUT):
                return await work

    def _need_client(self) -> Any:
        if self._client is None:
            raise BackendError(ErrorKind.NETWORK, _OFFLINE)
        return self._client

    async def send_code(self, phone: str) -> CodeSent:
        client = self._need_client()
        request = functions.auth.SendCodeRequest(
            phone, self._api_id, self._api_hash, types.CodeSettings()
        )
        try:
            sent = await self._call(client(request))
        except BackendError as error:
            if not isinstance(error.__cause__, errors.AuthRestartError):
                raise
            sent = await self._call(client(request))
        self._phone = phone
        return self._code_sent(sent)

    async def resend_code(self) -> CodeSent:
        client = self._need_client()
        request = functions.auth.ResendCodeRequest(self._phone, self._code_hash)
        return self._code_sent(await self._call(client(request)))

    def _code_sent(self, sent: Any) -> CodeSent:
        kind = getattr(sent, "type", None)
        if kind is None or isinstance(kind, types.auth.SentCodeTypeSetUpEmailRequired):
            raise BackendError(
                ErrorKind.ACCOUNT,
                "Telegram wants an extra step that Peyk does not support. "
                "Sign in once with an official app, then try again.",
            )
        self._code_hash = sent.phone_code_hash or ""
        return CodeSent(
            where=_CODE_PLACES.get(type(kind), "by Telegram"),
            length=getattr(kind, "length", 0) or 0,
            can_resend=getattr(sent, "next_type", None) is not None,
        )

    async def submit_code(self, code: str) -> AuthStep:
        client = self._need_client()
        try:
            await self._call(
                client.sign_in(self._phone, code, phone_code_hash=self._code_hash)
            )
        except BackendError as error:
            if isinstance(error.__cause__, errors.SessionPasswordNeededError):
                return AuthStep.PASSWORD
            raise
        return AuthStep.READY

    async def password_hint(self) -> str:
        client = self._need_client()
        result = await self._call(client(functions.account.GetPasswordRequest()))
        return sanitize_line(getattr(result, "hint", None) or "")

    async def submit_password(self, password: str) -> AuthStep:
        client = self._need_client()
        await self._call(client.sign_in(password=password))
        return AuthStep.READY

    async def me(self) -> User:
        client = self._need_client()
        user = await self._call(client.get_me())
        if user is None:
            raise BackendError(ErrorKind.SESSION, "Telegram signed this session out.")
        self._me = user.id
        self._premium = bool(user.premium)
        client.flood_sleep_threshold = FLOOD_SLEEP
        name = " ".join(part for part in (user.first_name, user.last_name) if part)
        return User(user.id, sanitize_line(name) or "Telegram user",
                    sanitize_line(user.username or ""))  # fmt: skip

    # -- chats and messages --------------------------------------------------

    async def chats(self, limit: int | None = None) -> AsyncIterator[list[Chat]]:
        client = self._need_client()
        await self._load_default_mute()
        dialogs = client.iter_dialogs(limit, ignore_migrated=True).__aiter__()
        batch: list[Chat] = []
        pins = 0
        while (dialog := await self._call(anext(dialogs, None))) is not None:
            pins += bool(dialog.pinned)
            pin = pins if dialog.pinned else 0
            chat = convert.chat_from_dialog(dialog, self._me, self._default_mute, pin)
            if chat is None:
                continue
            self._known.add(chat.id)
            batch.append(chat)
            if len(batch) >= BATCH:
                yield batch
                batch = []
        if batch:
            yield batch

    async def _load_default_mute(self) -> None:
        if self._default_mute:
            return
        client = self._need_client()
        scopes = (
            (types.InputNotifyUsers(), (Kind.USER, Kind.BOT)),
            (types.InputNotifyChats(), (Kind.GROUP,)),
            (types.InputNotifyBroadcasts(), (Kind.CHANNEL,)),
        )
        for peer, kinds in scopes:
            try:
                request = functions.account.GetNotifySettingsRequest(peer)
                settings = await self._call(client(request))
            except BackendError as error:
                log.info("no default notification settings: %s", error.kind.name)
                return
            for kind in kinds:
                self._default_mute[kind] = convert.muted_until(settings)

    async def folders(self) -> list[Folder]:
        client = self._need_client()
        result = await self._call(client(functions.messages.GetDialogFiltersRequest()))
        found = (convert.folder(raw, self._me) for raw in getattr(result, "filters", result))
        return [folder for folder in found if folder]

    async def history(
        self, chat_id: int, before: int = 0, after: int = 0, limit: int = 50
    ) -> list[Message]:
        client = self._need_client()
        if after:
            work = client.get_messages(chat_id, limit=limit, min_id=after, reverse=True)
        else:
            work = client.get_messages(chat_id, limit=limit, offset_id=before)
        return await self._converted(chat_id, await self._call(work))

    async def around(self, chat_id: int, message_id: int, limit: int = 50) -> list[Message]:
        client = self._need_client()
        # A negative offset moves towards newer messages.
        work = client.get_messages(
            chat_id, limit=limit, offset_id=message_id, add_offset=-(limit // 2)
        )
        return await self._converted(chat_id, await self._call(work))

    async def _converted(self, chat_id: int, raw: Iterable[Any]) -> list[Message]:
        found = sorted((m for m in raw if m is not None), key=lambda m: m.id)
        self._remember(chat_id, found)
        return await self._with_replies(chat_id, [convert.message(m, chat_id) for m in found])

    def _remember(self, chat_id: int, raws: Iterable[Any]) -> None:
        for raw in raws:
            if getattr(raw, "media", None) is not None:
                self._raws[chat_id, raw.id] = raw
                self._raws.move_to_end((chat_id, raw.id))
        while len(self._raws) > MAX_REMEMBERED:
            self._raws.popitem(last=False)

    async def _with_replies(self, chat_id: int, messages: list[Message]) -> list[Message]:
        """Fill in what replies and custom emoji refer to."""
        known = {m.id: m for m in messages}
        wanted = {m.reply.id for m in messages if m.reply} - set(known)
        if wanted:
            try:
                found = await self._call(
                    self._need_client().get_messages(chat_id, ids=sorted(wanted))
                )
                known |= {m.id: convert.message(m, chat_id) for m in found if m is not None}
            except BackendError as error:
                log.info("replied-to messages unavailable: %s", error.kind.name)
        filled = []
        for message in messages:
            if message.reply:
                original = known.get(message.reply.id)
                reply = (
                    convert.reply_to(original, message.reply.text)
                    if original
                    else replace(message.reply, text=message.reply.text or "Deleted message")
                )
                message = replace(message, reply=reply)
            filled.append(message)
        return await self._with_custom_emoji(filled)

    async def _with_custom_emoji(self, messages: list[Message]) -> list[Message]:
        await self._learn_emoji(*(m.reactions for m in messages if m.reactions))
        return [
            replace(m, reactions=self._labelled(m.reactions)) if m.reactions else m
            for m in messages
        ]

    def _labelled(self, reactions: tuple[Reaction, ...]) -> tuple[Reaction, ...]:
        return tuple(
            replace(r, label=self._custom[i])
            if (i := next(iter(convert.custom_ids([r])), 0)) in self._custom
            else r
            for r in reactions
        )

    async def _learn_emoji(self, *reactions: tuple[Reaction, ...]) -> None:
        """Which ordinary emoji stand in for the custom ones."""
        wanted = sorted(set().union(*map(convert.custom_ids, reactions)) - set(self._custom))
        for start in range(0, len(wanted), MAX_CUSTOM):
            ids = wanted[start : start + MAX_CUSTOM]
            request = functions.messages.GetCustomEmojiDocumentsRequest(ids)
            try:
                found = await self._call(self._need_client()(request))
            except BackendError as error:
                log.info("custom emoji unavailable: %s", error.kind.name)
                return
            self._custom |= dict.fromkeys(ids, convert.UNKNOWN_EMOJI)  # not asked for again
            for document in found:
                for attribute in getattr(document, "attributes", None) or ():
                    if isinstance(attribute, types.DocumentAttributeCustomEmoji):
                        self._custom[document.id] = convert.emoji(attribute.alt)

    async def mark_read(self, chat_id: int, up_to: int, mentions: bool = False) -> None:
        client = self._need_client()
        work = client.send_read_acknowledge(chat_id, max_id=up_to, clear_mentions=mentions)
        await self._call(work)

    # -- writing -------------------------------------------------------------

    async def send(
        self,
        chat_id: int,
        text: str,
        spans: tuple[Span, ...],
        reply_to: int,
        token: int,
        uploaded: Any = None,
        comment_to: int = 0,
    ) -> Message | None:
        # Not client.send_message: it would pick a new random id for every attempt,
        # and one that was only slow to be confirmed would be sent twice.
        client = self._need_client()
        peer = await self._peer(chat_id)
        target = peer
        thread = reply_to
        if comment_to:
            target, thread = await self._comment_target(peer, comment_to)
        common: dict[str, Any] = {
            "peer": target,
            "message": text,
            "entities": await self._mention_entities(convert.entities(text, spans)),
            "reply_to": types.InputReplyToMessage(thread) if thread else None,
            "random_id": token,
        }

        async def deliver(media: Any) -> tuple[Any, Any]:
            request = (
                functions.messages.SendMediaRequest(media=media, **common)
                if media
                else functions.messages.SendMessageRequest(**common)
            )
            return request, await self._call(client(request))

        try:
            if isinstance(uploaded, Media):  # a sticker or GIF of ours
                request, result = await self._with_document(
                    uploaded.id,
                    lambda doc: deliver(types.InputMediaDocument(utils.get_input_document(doc))),
                )
            else:
                request, result = await deliver(_input_media(uploaded) if uploaded else None)
        except BackendError as error:
            if isinstance(error.__cause__, errors.RandomIdDuplicateError):
                return None
            raise
        where = utils.get_peer_id(target)
        if isinstance(result, types.UpdateShortSentMessage):
            raw = types.Message(
                id=result.id,
                peer_id=utils.get_peer(target),
                message=text,
                date=result.date,
                out=result.out,
                media=result.media,
                entities=result.entities,
                reply_to=types.MessageReplyHeader(reply_to_msg_id=thread) if thread else None,
            )
            raw._finish_init(client, {}, target)
        else:
            raw = client._get_response_message(request, result, target)
        return await self._own_message(where, raw) if raw else None

    async def _comment_target(self, peer: Any, post_id: int) -> tuple[Any, int]:
        """The discussion group peer and the thread root message id."""
        result = await self._call(
            self._need_client()(functions.messages.GetDiscussionMessageRequest(peer, post_id))
        )
        if not result.messages:
            raise BackendError(ErrorKind.REFUSED, "Comments are not available for this post.")
        top = min(result.messages, key=lambda message: message.id)
        channel_id = top.peer_id.channel_id
        entity = next((c for c in result.chats if getattr(c, "id", None) == channel_id), None)
        if entity is None:
            raise BackendError(ErrorKind.REFUSED, "Comments are not available for this post.")
        return utils.get_input_peer(entity), top.id

    async def discussion(self, chat_id: int, message_id: int) -> tuple[Chat, int]:
        peer = await self._peer(chat_id)
        result = await self._call(
            self._need_client()(
                functions.messages.GetDiscussionMessageRequest(peer, message_id)
            )
        )
        if not result.messages:
            raise BackendError(ErrorKind.REFUSED, "Comments are not available for this post.")
        top = min(result.messages, key=lambda message: message.id)
        channel_id = top.peer_id.channel_id
        entity = next((c for c in result.chats if getattr(c, "id", None) == channel_id), None)
        chat = (
            convert.chat_from_entity(entity, self._me, self._default_mute) if entity else None
        )
        if chat is None:
            raise BackendError(ErrorKind.REFUSED, "Comments are not available for this post.")
        return chat, top.id

    async def _peer(self, chat_id: int) -> Any:
        return await self._call(self._need_client().get_input_entity(chat_id))

    async def _own_message(self, chat_id: int, raw: Any) -> Message:
        self._remember(chat_id, [raw])
        message = convert.message(raw, chat_id)
        if not message.sender_id:
            message = replace(message, sender_id=self._me, sender="You")
        (message,) = await self._with_replies(chat_id, [message])
        return message

    async def edit(
        self,
        chat_id: int,
        message_id: int,
        text: str,
        formatting: bool = True,
        *,
        mentions: tuple[Span, ...] | None = None,
    ) -> Message:
        client = self._need_client()
        raw = await self._call(client.get_messages(chat_id, ids=message_id))
        if raw is None:
            raise BackendError(ErrorKind.REFUSED, "That message no longer exists.")
        kept, ranges = convert.own_ranges(raw.message or "", raw.entities)
        revised = markup.revise(raw.message or "", ranges, text, formatting, mentions or ())
        entities = convert.entities(revised.text, revised.spans)
        for entity, place in zip(kept, revised.carried, strict=True):
            if place and not (
                mentions is not None and isinstance(
                    entity, (types.MessageEntityMentionName, types.InputMessageEntityMentionName)
                )
            ):
                entities.append(convert.moved(entity, revised.text, place))
        entities.sort(key=lambda e: (e.offset, -e.length))
        links = (types.MessageEntityUrl, types.MessageEntityTextUrl)
        had_link = any(isinstance(e, links) for e in raw.entities or ())
        peer = await self._peer(chat_id)
        request = functions.messages.EditMessageRequest(
            peer,
            message_id,
            message=revised.text,
            entities=await self._mention_entities(entities),
            no_webpage=True if had_link and raw.media is None else None,
        )
        try:
            result = await self._call(client(request))
        except BackendError as error:
            if not isinstance(error.__cause__, errors.MessageNotModifiedError):
                raise
            edited = raw
        else:
            edited = client._get_response_message(request, result, peer)
            if edited is None:
                edited = await self._call(client.get_messages(chat_id, ids=message_id)) or raw
        return await self._own_message(chat_id, edited)

    async def delete(self, chat_id: int, ids: list[int], for_everyone: bool) -> None:
        client = self._need_client()
        await self._call(client.delete_messages(chat_id, ids, revoke=for_everyone))

    # -- reactions and typing ------------------------------------------------

    async def reaction_menu(self, chat_id: int) -> ReactionMenu:
        known = self._menus.get(chat_id)
        now = asyncio.get_running_loop().time()
        if known and known[0] > now:
            return known[1]
        choices = await self._all_choices()
        most = MOST_WITH_PREMIUM if self._premium else MOST_REACTIONS
        allowed = await self._allowed_reactions(chat_id)
        if allowed is None:
            usable = [c for c, premium in choices if self._premium or not premium]
        else:
            names = {c.key: c for c, _ in choices}
            await self._learn_emoji(allowed)
            usable = [
                names.get(r.key) or ReactionChoice(r.key, r.label)
                for r in self._labelled(allowed)
            ]
        menu = ReactionMenu(tuple(usable), most)
        self._menus[chat_id] = (now + MENU_LASTS, menu)
        return menu

    async def _all_choices(self) -> list[tuple[ReactionChoice, bool]]:
        """Those we use most come first."""
        if self._choices is None:
            client = self._need_client()
            found = await self._call(client(functions.messages.GetAvailableReactionsRequest(0)))
            choices = [
                (ReactionChoice(r.reaction, convert.emoji(r.reaction), sanitize_line(r.title)),
                 bool(r.premium))
                for r in found.reactions
                if not r.inactive
            ]  # fmt: skip
            try:
                request = functions.messages.GetTopReactionsRequest(limit=50, hash=0)
                top = (await self._call(client(request))).reactions
            except BackendError as error:
                log.info("no favourite reactions: %s", error.kind.name)
                top = []
            order = {convert.reaction_key(raw): i for i, raw in enumerate(top)}
            choices.sort(key=lambda c: order.get(c[0].key, len(order)))
            self._choices = choices
        return self._choices

    async def _allowed_reactions(self, chat_id: int) -> tuple[Reaction, ...] | None:
        """None: all of them."""
        peer = await self._peer(chat_id)
        match peer:
            case types.InputPeerChannel():
                channel = types.InputChannel(peer.channel_id, peer.access_hash)
                request = functions.channels.GetFullChannelRequest(channel)
            case types.InputPeerChat():
                request = functions.messages.GetFullChatRequest(peer.chat_id)
            case _:
                return None
        full = (await self._call(self._need_client()(request))).full_chat
        match full.available_reactions:
            case types.ChatReactionsAll():
                return None
            case types.ChatReactionsSome(reactions=some):
                return convert.reactions(_as_results(some), self._custom)
            case _:
                return ()

    async def react(
        self, chat_id: int, message_id: int, keys: tuple[str, ...]
    ) -> tuple[Reaction, ...]:
        client = self._need_client()
        request = functions.messages.SendReactionRequest(
            await self._peer(chat_id),
            message_id,
            add_to_recent=True if keys else None,
            reaction=[convert.raw_reaction(key) for key in keys],
        )
        try:
            result = await self._call(client(request))
        except BackendError as error:
            if not isinstance(error.__cause__, errors.MessageNotModifiedError):
                raise
            result = None
        for update in getattr(result, "updates", ()):
            if isinstance(update, types.UpdateMessageReactions) and update.msg_id == message_id:
                if not update.reactions.min:
                    return await self._reactions(update.reactions)
        raw = await self._call(client.get_messages(chat_id, ids=message_id))
        return await self._reactions(raw.reactions if raw else None)

    async def click_button(
        self, chat_id: int, message_id: int, row: int, col: int
    ) -> ButtonResult:
        client = self._need_client()
        raw = await self._call(client.get_messages(chat_id, ids=message_id))
        if raw is None:
            raise BackendError(ErrorKind.REFUSED, "That message no longer exists.")
        grid = await self._call(raw.get_buttons())
        try:
            button = grid[row][col] if grid else None
        except (IndexError, TypeError):
            button = None
        if button is None:
            raise BackendError(ErrorKind.REFUSED, "That button is gone.")
        try:
            result = await self._call(button.click())
        except BackendError as error:
            if isinstance(error.__cause__, errors.BotResponseTimeoutError):
                return ButtonResult()
            raise
        if result is None:
            return ButtonResult()
        if isinstance(result, str):
            return ButtonResult(url=sanitize_line(result))
        message = sanitize_line(getattr(result, "message", None) or "")
        url = sanitize_line(getattr(result, "url", None) or "")
        return ButtonResult(message, bool(getattr(result, "alert", False)), url)

    async def _reactions(self, raw: Any) -> tuple[Reaction, ...]:
        found = convert.reactions(raw, self._custom)
        await self._learn_emoji(found)
        return self._labelled(found)

    async def refresh_reactions(self, chat_id: int, ids: list[int]) -> None:
        peer = await self._peer(chat_id)
        request = functions.messages.GetMessagesReactionsRequest(peer, ids)
        result = await self._call(self._need_client()(request))
        for update in getattr(result, "updates", ()):
            if isinstance(update, types.UpdateMessageReactions):
                await self._reactions_changed(update)

    async def _reactions_changed(self, update: Any) -> None:
        chat_id = utils.get_peer_id(update.peer)
        reactions = await self._reactions(update.reactions)
        self._emit(
            ReactionsChanged(chat_id, update.msg_id, reactions, bool(update.reactions.min))
        )

    async def typing(self, chat_id: int) -> None:
        peer = await self._peer(chat_id)
        request = functions.messages.SetTypingRequest(peer, types.SendMessageTypingAction())
        await self._call(self._need_client()(request))

    def _someone_typing(self, chat_id: int, user_id: int, update: Any) -> None:
        what = convert.doing(update.action)
        if what is not None and user_id != self._me:
            known = getattr(update, "_entities", None) or {}
            self._emit(Typing(chat_id, user_id, what, convert.name_of(known.get(user_id))))

    # -- files ---------------------------------------------------------------

    async def upload(self, attachment: Attachment | VoiceNote, progress: Progress) -> Uploaded:
        client = self._need_client()
        if isinstance(attachment, VoiceNote):
            data = attachment.data
            handle = await self._watched(
                lambda tick: client.upload_file(
                    io.BytesIO(data), file_size=len(data), file_name=attachment.name,
                    progress_callback=tick,
                ),
                progress,
            )  # fmt: skip
            return Uploaded(handle, attachment, False)
        photo = None
        if attachment.as_photo:
            photo = await asyncio.to_thread(images.as_photo, attachment.path)
        if photo:
            handle = await self._watched(
                lambda tick: client.upload_file(
                    photo, file_name="photo.jpg", progress_callback=tick
                ),
                progress,
            )
            return Uploaded(handle, attachment, True)
        source = Source(attachment.path)
        try:
            handle = await self._watched(
                lambda tick: client.upload_file(
                    source, file_size=source.size, file_name=source.name, progress_callback=tick
                ),
                progress,
            )
        finally:
            source.close()
        return Uploaded(handle, attachment, False)

    async def picture(self, chat_id: int, message_id: int, side: int) -> bytes | None:
        async def fetch(raw: Any, tick: Progress) -> bytes | None:
            return await self._picture_of(raw, raw.photo, raw.document, raw.file, side, tick)

        return await self._transfer(chat_id, message_id, fetch, lambda done, total: None)

    async def profile(self, peer_id: int) -> Profile:
        client = self._need_client()
        raw_id, peer_type = utils.resolve_id(peer_id)
        if peer_type is types.PeerUser:
            request = functions.users.GetFullUserRequest(peer_id)
        elif peer_type is types.PeerChannel:
            request = functions.channels.GetFullChannelRequest(peer_id)
        else:
            request = functions.messages.GetFullChatRequest(raw_id)
        result = await self._call(client(request))
        full = result.full_user if peer_type is types.PeerUser else result.full_chat
        entity = next(
            (e for e in (*result.users, *result.chats) if utils.get_peer_id(e) == peer_id),
            None,
        )
        kind = convert.kind_of(entity, self._me)
        if kind is None:
            raise BackendError(ErrorKind.REFUSED, "This profile is unavailable.")
        names = [convert.username_of(entity)]
        for alias in getattr(entity, "usernames", None) or ():
            if alias.active and alias.username not in names:
                names.append(sanitize_line(alias.username))
        count = getattr(full, "participants_count", None)
        if count is None:
            count = getattr(entity, "participants_count", None)
        return Profile(
            name=convert.name_of(entity),
            kind=kind,
            about=sanitize(full.about or ""),
            usernames=tuple(name for name in names if name),
            members=count,
            phone=sanitize_line(getattr(entity, "phone", None) or ""),
            verified=bool(getattr(entity, "verified", False)),
        )

    async def profile_picture(self, peer_id: int, side: int) -> bytes | None:
        client = self._need_client()
        data = await self._call(
            client.download_profile_photo(peer_id, file=bytes, download_big=side >= 160)
        )
        return data or None

    async def _picture_of(
        self, source: Any, photo: Any, document: Any, file: Any, side: int, tick: Progress
    ) -> bytes | None:
        """`source` is a message or a document."""
        client = self._need_client()
        whole = document is not None and file and file.mime_type in convert.PICTURE_TYPES
        small_enough = (file.size or 0) <= convert.MAX_PICTURE if file else False
        thing = photo or document
        sizes = (thing.sizes if photo else thing.thumbs) or () if thing else ()
        size = _best_size(sizes, side)
        enough = size is not None and max(size.w, size.h) >= side
        if whole and small_enough and not enough and (size is None or side > 400):
            return await client.download_media(source, bytes, progress_callback=tick)
        if size is None:
            return None
        # By its letter: Telethon does not take a progressive size itself.
        thumb = size.type if photo else size
        if not photo and isinstance(size, types.PhotoSizeProgressive):
            return None
        return await client.download_media(source, bytes, thumb=thumb, progress_callback=tick)

    async def download(
        self, chat_id: int, message_id: int, sink: BinaryIO, progress: Progress
    ) -> None:
        async def fetch(raw: Any, tick: Progress) -> None:
            sink.seek(0)  # it may be the second attempt
            sink.truncate()
            done = await self._need_client().download_media(raw, sink, progress_callback=tick)
            if done is None:
                raise BackendError(ErrorKind.REFUSED, "There is nothing to download.")

        await self._transfer(chat_id, message_id, fetch, progress)

    async def _transfer(
        self,
        chat_id: int,
        message_id: int,
        fetch: Callable[[Any, Progress], Awaitable[T]],
        progress: Progress,
    ) -> T:
        """References to files expire; then the message has to be fetched again."""
        raw = self._raws.get((chat_id, message_id))
        if raw is not None:
            try:
                return await self._watched(lambda tick: fetch(raw, tick), progress)
            except BackendError as error:
                if not isinstance(error.__cause__, _STALE_REFERENCE):
                    raise
        fresh = await self._call(self._need_client().get_messages(chat_id, ids=message_id))
        if fresh is None:
            raise BackendError(ErrorKind.REFUSED, "That message no longer exists.")
        self._remember(chat_id, [fresh])
        return await self._watched(lambda tick: fetch(fresh, tick), progress)

    async def _watched(self, start: Callable[[Progress], Awaitable[T]], progress: Progress) -> T:
        """However long it takes, as long as it makes progress."""
        with _translated():
            async with asyncio.timeout(STALL) as limit:

                def tick(done: int, total: int) -> None:
                    limit.reschedule(asyncio.get_running_loop().time() + STALL)
                    progress(int(done), int(total or 0))

                return await start(tick)

    # -- forwarding and pinning ------------------------------------------------

    async def forward(
        self, from_chat: int, message_id: int, to_chat: int, token: int, with_author: bool
    ) -> Message | None:
        client = self._need_client()
        to_peer = await self._peer(to_chat)
        request = functions.messages.ForwardMessagesRequest(
            from_peer=await self._peer(from_chat),
            id=[message_id],
            random_id=[token],
            to_peer=to_peer,
            drop_author=None if with_author else True,
        )
        try:
            result = await self._call(client(request))
        except BackendError as error:
            if isinstance(error.__cause__, errors.RandomIdDuplicateError):
                return None
            raise
        found = client._get_response_message(request, result, to_peer)
        raws = [m for m in (found if isinstance(found, list) else [found]) if m is not None]
        sent = await self._converted(to_chat, raws)
        return sent[0] if sent else None

    async def pinned(self, chat_id: int) -> list[Message]:
        client = self._need_client()
        work = client.get_messages(chat_id, limit=BATCH, filter=types.InputMessagesFilterPinned())
        return list(reversed(await self._converted(chat_id, await self._call(work))))

    async def shared_media(
        self, chat_id: int, kind: str, before: int = 0, limit: int = 50
    ) -> list[Message]:
        try:
            filter_ = _SHARED_FILTERS[kind]
        except KeyError as error:
            raise ValueError(f"unknown shared media kind: {kind}") from error
        client = self._need_client()
        work = client.get_messages(
            chat_id, limit=limit, offset_id=before or 0, filter=filter_()
        )
        found = list(reversed(await self._converted(chat_id, await self._call(work))))
        if kind == "links":
            return found
        return [m for m in found if m.media]

    async def pin(
        self, chat_id: int, message_id: int, pinned: bool, silent: bool = False,
        only_me: bool = False,
    ) -> None:
        request = functions.messages.UpdatePinnedMessageRequest(
            await self._peer(chat_id),
            message_id,
            silent=silent or None,
            unpin=None if pinned else True,
            pm_oneside=only_me or None,
        )
        await self._call(self._need_client()(request))

    # -- managing chats --------------------------------------------------------

    async def mute(self, chat_id: int, until: float) -> None:
        peer = types.InputNotifyPeer(await self._peer(chat_id))
        moment = MUTED_FOREVER if until == float("inf") else int(until)
        settings = types.InputPeerNotifySettings(mute_until=moment)
        request = functions.account.UpdateNotifySettingsRequest(peer, settings)
        await self._call(self._need_client()(request))

    async def archive(self, chat_id: int, archived: bool) -> None:
        moved = types.InputFolderPeer(await self._peer(chat_id), 1 if archived else 0)
        request = functions.folders.EditPeerFoldersRequest([moved])
        await self._call(self._need_client()(request))

    async def pin_chat(self, chat_id: int, pinned: bool) -> None:
        dialog = types.InputDialogPeer(await self._peer(chat_id))
        request = functions.messages.ToggleDialogPinRequest(dialog, pinned=pinned or None)
        await self._call(self._need_client()(request))

    async def mark_unread(self, chat_id: int, unread: bool) -> None:
        dialog = types.InputDialogPeer(await self._peer(chat_id))
        request = functions.messages.MarkDialogUnreadRequest(dialog, unread=unread or None)
        await self._call(self._need_client()(request))

    async def leave(self, chat_id: int) -> None:
        if chat_id > 0:
            raise BackendError(ErrorKind.REFUSED, "You can only leave a group or a channel.")
        client = self._need_client()
        if is_channel_id(chat_id):
            request = functions.channels.LeaveChannelRequest(await self._peer(chat_id))
        else:
            request = functions.messages.DeleteChatUserRequest(-chat_id, types.InputUserSelf())
        try:
            await self._call(client(request))
        except BackendError as error:
            if isinstance(error.__cause__, errors.UserNotParticipantError):
                return  # already gone
            raise

    async def chat_settings(self, chat_id: int):
        return await manage.load_settings(self, chat_id)

    async def set_chat_title(self, chat_id: int, title: str) -> None:
        await manage.set_title(self, chat_id, title)

    async def set_chat_about(self, chat_id: int, about: str) -> None:
        await manage.set_about(self, chat_id, about)

    async def set_chat_photo(self, chat_id: int, path: str) -> None:
        await manage.set_photo(self, chat_id, path)

    async def set_username(self, chat_id: int, username: str) -> None:
        await manage.set_username(self, chat_id, username)

    async def invite_links(self, chat_id: int):
        return await manage.invite_links(self, chat_id)

    async def create_invite(self, chat_id, *, limit=0, expires=0, request=False, title=""):
        return await manage.create_invite(
            self, chat_id, limit=limit, expires=expires, request=request, title=title,
        )

    async def revoke_invite(self, chat_id: int, link: str) -> None:
        await manage.revoke_invite(self, chat_id, link)

    async def discussion_groups(self) -> list[Chat]:
        return await manage.discussion_groups(self)

    async def set_discussion(self, chat_id: int, group_id: int) -> None:
        await manage.set_discussion(self, chat_id, group_id)

    async def set_signatures(self, chat_id: int, on: bool, profiles: bool) -> None:
        await manage.set_signatures(self, chat_id, on, profiles)

    async def set_permissions(self, chat_id, permissions) -> None:
        await manage.set_permissions(self, chat_id, permissions)

    async def set_slow_mode(self, chat_id: int, seconds: int) -> None:
        await manage.set_slow_mode(self, chat_id, seconds)

    async def set_history_hidden(self, chat_id: int, hidden: bool) -> None:
        await manage.set_history_hidden(self, chat_id, hidden)

    async def set_noforwards(self, chat_id: int, on: bool) -> None:
        await manage.set_noforwards(self, chat_id, on)

    async def set_join_request(self, chat_id: int, on: bool) -> None:
        await manage.set_join_request(self, chat_id, on)

    async def set_chat_reactions(self, chat_id: int, reactions: str | None, limit: int) -> None:
        await manage.set_reactions(self, chat_id, reactions, limit)

    async def set_forum(self, chat_id: int, on: bool) -> None:
        await manage.set_forum(self, chat_id, on)

    async def set_ttl(self, chat_id: int, seconds: int) -> None:
        await manage.set_ttl(self, chat_id, seconds)

    async def admins(self, chat_id: int):
        return await manage.admins(self, chat_id)

    async def set_admin(self, chat_id, user_id, rights, rank="") -> None:
        await manage.set_admin(self, chat_id, user_id, rights, rank)

    async def chat_members(self, chat_id: int, query: str, *, banned: bool = False):
        return await manage.chat_members(self, chat_id, query, banned=banned)

    async def add_chat_member(self, chat_id: int, username: str) -> None:
        await manage.add_member(self, chat_id, username)

    async def set_member(self, chat_id, user_id, action, permissions=None) -> None:
        await manage.set_member(self, chat_id, user_id, action, permissions)

    async def join_requests(self, chat_id: int):
        return await manage.join_requests(self, chat_id)

    async def answer_request(self, chat_id: int, user_id: int, approve: bool) -> None:
        await manage.answer_request(self, chat_id, user_id, approve)

    async def answer_all_requests(self, chat_id: int, approve: bool) -> None:
        await manage.answer_all_requests(self, chat_id, approve)

    async def topics(self, chat_id: int):
        return await manage.topics(self, chat_id)

    async def create_topic(self, chat_id: int, title: str):
        return await manage.create_topic(self, chat_id, title)

    async def set_topic(self, chat_id, topic_id, *, title="", closed=None, delete=False) -> None:
        await manage.set_topic(
            self, chat_id, topic_id, title=title, closed=closed, delete=delete,
        )

    async def admin_log(self, chat_id: int, kind: str):
        return await manage.admin_log(self, chat_id, kind)

    async def chat_stats(self, chat_id: int):
        return await manage.chat_stats(self, chat_id)

    async def delete_chat(self, chat_id: int) -> None:
        await manage.delete_chat(self, chat_id)

    async def clear_chat(self, chat_id: int, up_to: int, for_everyone: bool) -> None:
        # max_id 0 removes the dialog. A real id only deletes messages and leaves the chat.
        if up_to <= 0:
            raise BackendError(ErrorKind.REFUSED, "This chat has no messages to delete.")
        if is_channel_id(chat_id):
            if for_everyone:
                await self._wipe_channel(chat_id, up_to)
            await self.leave(chat_id)
            return
        if chat_id < 0:
            await self._leave_basic_group(chat_id, for_everyone)
        await self._delete_dialog(chat_id, for_everyone)

    async def _wipe_channel(self, chat_id: int, up_to: int) -> None:
        """Erase a channel's history for everyone, when Telegram allows it."""
        request = functions.channels.DeleteHistoryRequest(
            await self._peer(chat_id), up_to, for_everyone=True
        )
        try:
            await self._call(self._need_client()(request))
        except BackendError as error:
            # A member cannot erase the channel. Leaving still removes it for us.
            if error.kind is not ErrorKind.REFUSED:
                raise

    async def _leave_basic_group(self, chat_id: int, for_everyone: bool) -> None:
        request = functions.messages.DeleteChatUserRequest(
            -chat_id,
            types.InputUserSelf(),
            revoke_history=True if for_everyone else None,
        )
        try:
            await self._call(self._need_client()(request))
        except BackendError as error:
            cause = error.__cause__
            if isinstance(cause, (errors.UserNotParticipantError, errors.UserCreatorError)):
                return  # already gone, or the owner, who still loses the dialog below
            raise

    async def _delete_dialog(self, chat_id: int, for_everyone: bool) -> None:
        request = functions.messages.DeleteHistoryRequest(
            await self._peer(chat_id), 0, revoke=True if for_everyone else None
        )
        client = self._need_client()
        # Telegram deletes one slice and reports what is left.
        for _ in range(100):
            result = await self._call(client(request))
            if getattr(result, "offset", 0) <= 0:
                break
        else:
            raise BackendError(ErrorKind.OTHER, "Telegram did not finish deleting this chat.")

    # -- stickers and GIFs ---------------------------------------------------

    async def sticker_packs(self) -> list[StickerPack]:
        client = self._need_client()
        recent, faved, everything = await asyncio.gather(
            self._list("recent"),
            self._list("faved"),
            self._call(client(functions.messages.GetAllStickersRequest(self._sets_hash))),
        )
        if isinstance(everything, types.messages.AllStickers):
            self._sets_hash, self._sets = everything.hash, list(everything.sets)
        mine = (("recent", "Recent", recent), ("faved", "Favourites", faved))
        packs = [StickerPack(key, title, len(found), found) for key, title, found in mine if found]
        for found in self._sets:
            if found.archived or found.masks or found.emojis:
                continue
            known = self._set_stickers.get(found.id)
            stickers = known[1] if known and known[0] == found.hash else ()
            title = sanitize_line(found.title) or "Stickers"
            packs.append(StickerPack(f"set:{found.id}", title, found.count, stickers))
        return packs

    async def stickers(self, pack: str) -> tuple[Media, ...]:
        if not pack.startswith("set:"):
            return self._lists.get(pack, (0, ()))[1]
        set_id = int(pack.removeprefix("set:"))
        found = next((s for s in self._sets if s.id == set_id), None)
        if found is None:
            raise BackendError(ErrorKind.REFUSED, "This sticker set is no longer installed.")
        known = self._set_stickers.get(set_id)
        if known and known[0] == found.hash:
            return known[1]
        which = types.InputStickerSetID(found.id, found.access_hash)
        result = await self._call(
            self._need_client()(functions.messages.GetStickerSetRequest(which, hash=0))
        )
        stickers = self._learn(result.documents, pack)
        self._set_stickers[set_id] = (found.hash, stickers)
        return stickers

    async def saved_gifs(self) -> tuple[Media, ...]:
        return await self._list("gifs")

    async def _list(self, key: str) -> tuple[Media, ...]:
        """Recent or favourite stickers, or saved GIFs; asked again only if changed."""
        known_hash, known = self._lists.get(key, (0, ()))
        result = await self._call(self._need_client()(_LISTS[key](known_hash)))
        documents = getattr(result, "gifs" if key == "gifs" else "stickers", None)
        if documents is None:  # not modified
            return known
        found = self._learn(documents, key)
        self._lists[key] = (result.hash, found)
        return found

    def _learn(self, documents: Iterable[Any], source: str) -> tuple[Media, ...]:
        found = []
        for doc in documents:
            media = convert.document(doc)
            if media:
                self._documents[doc.id] = (doc, source)
                found.append(media)
        return tuple(found)

    async def file_picture(self, file_id: int, side: int) -> bytes | None:
        async def fetch(doc: Any) -> bytes | None:
            return await self._watched(
                lambda tick: self._picture_of(doc, None, doc, File(doc), side, tick),
                lambda done, total: None,
            )

        return await self._with_document(file_id, fetch)

    async def animation(self, chat_id: int, message_id: int) -> bytes | None:
        async def fetch(raw: Any, tick: Progress) -> bytes | None:
            return await self._moving(raw, raw.file, tick)

        return await self._transfer(chat_id, message_id, fetch, lambda done, total: None)

    async def file_animation(self, file_id: int) -> bytes | None:
        async def fetch(doc: Any) -> bytes | None:
            return await self._watched(
                lambda tick: self._moving(doc, File(doc), tick), lambda done, total: None
            )

        return await self._with_document(file_id, fetch)

    async def _moving(self, source: Any, file: Any, tick: Progress) -> bytes | None:
        """`source` is a message or a document."""
        if not file or file.mime_type not in (*animation.VIDEO, animation.LOTTIE):
            return None
        if not 0 < (file.size or 0) <= animation.MAX_BYTES:
            return None
        return await self._need_client().download_media(source, bytes, progress_callback=tick)

    async def _with_document(self, file_id: int, use: Callable[[Any], Awaitable[T]]) -> T:
        """References to files expire; then the list it came from is fetched again."""
        doc, source = self._document(file_id)
        try:
            return await use(doc)
        except BackendError as error:
            if not isinstance(error.__cause__, _STALE_REFERENCE):
                raise
        self._documents.pop(file_id, None)  # unless it is still there
        if source.startswith("set:"):
            self._set_stickers.pop(int(source.removeprefix("set:")), None)
            await self.stickers(source)
        else:
            self._lists.pop(source, None)
            await self._list(source)
        return await use(self._document(file_id)[0])

    def _document(self, file_id: int) -> tuple[Any, str]:
        known = self._documents.get(file_id)
        if known is None:
            raise BackendError(ErrorKind.REFUSED, "That is no longer in your collection.")
        return known

    # -- searching -----------------------------------------------------------

    async def resolve_link(self, link: ChatLink) -> Chat:
        client = self._need_client()
        if link.invite:
            check = functions.messages.CheckChatInviteRequest(link.invite)
            result = await self._call(client(check))
            entity = getattr(result, "chat", None)
            if entity is None:
                title = sanitize_line(result.title)
                raise BackendError(ErrorKind.REFUSED, f"Join {title} to view its messages.")
        elif link.channel_id:
            try:
                entity = await self._call(client.get_entity(types.PeerChannel(link.channel_id)))
            except BackendError as error:
                if isinstance(error.__cause__, ValueError):
                    raise BackendError(
                        ErrorKind.REFUSED, "You have no access to this chat."
                    ) from error
                raise
        else:
            request = functions.contacts.ResolveUsernameRequest(link.username)
            result = await self._call(client(request))
            peer_id = utils.get_peer_id(result.peer)
            entity = next(
                (e for e in (*result.chats, *result.users) if utils.get_peer_id(e) == peer_id),
                None,
            )
        chat = convert.chat_from_entity(entity, self._me, self._default_mute)
        if chat is None:
            raise BackendError(ErrorKind.REFUSED, "This Telegram chat is unavailable.")
        return chat

    async def find_chats(self, query: str) -> list[Chat]:
        client = self._need_client()
        result = await self._call(client(functions.contacts.SearchRequest(query, limit=20)))
        entities = {utils.get_peer_id(e): e for e in (*result.users, *result.chats)}
        found = []
        for peer in result.my_results:
            entity = entities.get(utils.get_peer_id(peer))
            chat = convert.chat_from_entity(entity, self._me, self._default_mute)
            if chat:
                found.append(chat)
        return found

    async def members(self, chat_id: int, query: str, *, for_mention: bool = False) -> list[User]:
        client = self._need_client()
        filters = (
            {"filter": types.ChannelParticipantsMentions(q=query or None)}
            if for_mention and utils.resolve_id(chat_id)[1] is types.PeerChannel
            else {"search": query}
        )
        try:
            people = await self._call(client.get_participants(chat_id, limit=50, **filters))
        except BackendError as error:
            if error.kind is ErrorKind.REFUSED:  # members of channels are private
                return []
            raise
        return [
            User(p.id, convert.name_of(p), convert.username_of(p))
            for p in people
            if not for_mention
            or (isinstance(p, types.User) and not p.deleted and not p.is_self and p.id != self._me)
        ]

    async def _mention_entities(self, entities: list[Any]) -> list[Any]:
        for i, entity in enumerate(entities):
            if not isinstance(entity, types.MessageEntityMentionName):
                continue
            try:
                user = utils.get_input_user(await self._peer(entity.user_id))
            except BackendError as error:
                if not isinstance(error.__cause__, (ValueError, TypeError)):
                    raise
                raise BackendError(
                    ErrorKind.REFUSED, "Could not resolve a mentioned user."
                ) from error
            except TypeError as error:
                raise BackendError(
                    ErrorKind.REFUSED, "Could not resolve a mentioned user."
                ) from error
            entities[i] = types.InputMessageEntityMentionName(entity.offset, entity.length, user)
        return entities

    async def search(
        self, query: str, chat_id: int | None = None, sender_id: int | None = None
    ) -> AsyncIterator[list[Found]]:
        client = self._need_client()
        messages = client.iter_messages(
            chat_id, search=query, from_user=sender_id, wait_time=0
        ).__aiter__()
        batch: list[Found] = []
        while (raw := await self._call(anext(messages, None))) is not None:
            found = self._found(raw, chat_id)
            if found:
                batch.append(found)
            if len(batch) >= SEARCH_BATCH:
                yield batch
                batch = []
        if batch:
            yield batch

    def _found(self, raw: Any, chat_id: int | None) -> Found | None:
        if chat_id is not None:
            self._remember(chat_id, [raw])
            return Found(convert.message(raw, chat_id))
        chat = convert.chat_from_entity(raw.chat, self._me, self._default_mute)
        return Found(convert.message(raw, chat.id), chat) if chat else None

    # -- live updates --------------------------------------------------------

    def on_event(self, listener: EventListener) -> Unsubscribe:
        self._event_listeners.append(listener)
        return lambda: self._event_listeners.remove(listener)

    def _emit(self, event: Event) -> None:
        for listener in list(self._event_listeners):
            listener(event)

    def _subscribe(self, client: Any) -> None:
        for handler, kind in (
            (self._on_new, events.NewMessage()),
            (self._on_edited, events.MessageEdited()),
            (self._on_deleted, events.MessageDeleted()),
            (self._on_raw, events.Raw()),
        ):
            client.add_event_handler(_logged(handler), kind)

    async def _on_new(self, event: Any) -> None:
        message = await self._from_event(event)
        chat = None
        if event.chat_id not in self._known:
            entity = await event.get_chat()
            chat = convert.chat_from_entity(entity, self._me, self._default_mute)
            self._known.add(event.chat_id)
        self._emit(MessageAdded(message, chat))

    async def _on_edited(self, event: Any) -> None:
        self._emit(MessageChanged(await self._from_event(event)))

    async def _from_event(self, event: Any) -> Message:
        try:
            async with asyncio.timeout(10):
                await event.get_sender()  # may need a request
        except Exception as error:
            log.info("sender unavailable: %s", type(error).__name__)
        self._remember(event.chat_id, [event.message])
        message = convert.message(event.message, event.chat_id)
        if message.reply or message.reactions:
            (message,) = await self._with_replies(event.chat_id, [message])
        return message

    async def _on_deleted(self, event: Any) -> None:
        self._emit(MessagesRemoved(event.chat_id, tuple(event.deleted_ids)))

    async def _on_raw(self, update: Any) -> None:
        match update:
            case types.UpdateMessageReactions():
                await self._reactions_changed(update)
            case types.UpdateUserTyping():
                self._someone_typing(update.user_id, update.user_id, update)
            case types.UpdateChatUserTyping():
                chat_id = utils.get_peer_id(types.PeerChat(update.chat_id))
                self._someone_typing(chat_id, utils.get_peer_id(update.from_id), update)
            case types.UpdateChannelUserTyping():
                chat_id = utils.get_peer_id(types.PeerChannel(update.channel_id))
                self._someone_typing(chat_id, utils.get_peer_id(update.from_id), update)
            case types.UpdateReadHistoryInbox():
                chat_id = utils.get_peer_id(update.peer)
                self._emit(InboxRead(chat_id, update.max_id, update.still_unread_count))
            case types.UpdateReadChannelInbox():
                chat_id = utils.get_peer_id(types.PeerChannel(update.channel_id))
                self._emit(InboxRead(chat_id, update.max_id, update.still_unread_count))
            case types.UpdateReadHistoryOutbox():
                self._emit(OutboxRead(utils.get_peer_id(update.peer), update.max_id))
            case types.UpdateReadChannelOutbox():
                chat_id = utils.get_peer_id(types.PeerChannel(update.channel_id))
                self._emit(OutboxRead(chat_id, update.max_id))
            case types.UpdateDialogUnreadMark():
                if isinstance(update.peer, types.DialogPeer):
                    chat_id = utils.get_peer_id(update.peer.peer)
                    self._emit(ChatFlags(chat_id, marked_unread=bool(update.unread)))
            case types.UpdateNotifySettings():
                if isinstance(update.peer, types.NotifyPeer):
                    until = convert.muted_until(update.notify_settings)
                    chat_id = utils.get_peer_id(update.peer.peer)
                    self._emit(ChatFlags(chat_id, muted_until=until))
            case types.UpdateFolderPeers():
                for item in update.folder_peers:
                    chat_id = utils.get_peer_id(item.peer)
                    self._emit(ChatFlags(chat_id, archived=item.folder_id == 1))
            case types.UpdateDialogPinned() | types.UpdatePinnedDialogs():
                self._emit(PinsChanged())
            case types.UpdatePinnedMessages():
                chat_id = utils.get_peer_id(update.peer)
                self._emit(MessagesPinned(chat_id, tuple(update.messages), bool(update.pinned)))
            case types.UpdatePinnedChannelMessages():
                chat_id = utils.get_peer_id(types.PeerChannel(update.channel_id))
                self._emit(MessagesPinned(chat_id, tuple(update.messages), bool(update.pinned)))
            case (
                types.UpdateDialogFilter()
                | types.UpdateDialogFilters()
                | types.UpdateDialogFilterOrder()
            ):
                self._emit(FoldersChanged())

    # -- signing out ---------------------------------------------------------

    async def log_out(self) -> None:
        client = self._need_client()
        # Telethon would wait forever offline, and deleting the file without
        # revoking would leave a live session that the user cannot see.
        if self.link is not Link.ONLINE:
            raise BackendError(ErrorKind.NETWORK, "You need to be online to log out.")
        if not await self._call(client.log_out()):
            raise BackendError(ErrorKind.OTHER, "Telegram did not confirm the logout.")
        await self._stop_watching()
        self._client = None
        remove_session(self._path)
        self._set_link(Link.OFFLINE)


_LISTS: dict[str, Callable[[int], Any]] = {
    "recent": functions.messages.GetRecentStickersRequest,
    "faved": functions.messages.GetFavedStickersRequest,
    "gifs": functions.messages.GetSavedGifsRequest,
}


def _as_results(some: Iterable[Any]) -> Any:
    counts = [types.ReactionCount(reaction, 1) for reaction in some]
    return types.MessageReactions(counts)


def _input_media(uploaded: Uploaded) -> Any:
    if uploaded.as_photo:
        return types.InputMediaUploadedPhoto(uploaded.handle)
    if isinstance(uploaded.attachment, VoiceNote):
        note = uploaded.attachment
        sound = types.DocumentAttributeAudio(
            note.duration, voice=True, waveform=utils.encode_waveform(note.waveform)
        )
        return types.InputMediaUploadedDocument(uploaded.handle, "audio/ogg", [sound])
    path = uploaded.attachment.path
    name = safe_name(path.name)
    mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
    attributes: list[Any] = [types.DocumentAttributeFilename(name)]
    if mime == "image/gif":
        attributes.append(types.DocumentAttributeAnimated())
    return types.InputMediaUploadedDocument(
        uploaded.handle, mime, attributes, force_file=mime != "image/gif"
    )


def _best_size(sizes: Iterable[Any], side: int) -> Any:
    """The smallest that is large enough, else the largest."""
    real = sorted(
        (s for s in sizes if isinstance(s, convert.REAL_SIZES)), key=lambda s: max(s.w, s.h)
    )
    return next((s for s in real if max(s.w, s.h) >= side), real[-1] if real else None)


def _logged(handler: Callable[[Any], Awaitable[None]]) -> Callable[[Any], Awaitable[None]]:
    """One bad update must not take down the rest, and must not go unnoticed."""

    async def run(event: Any) -> None:
        try:
            await handler(event)
        except Exception as error:
            log.warning("update not handled", exc_info=error)

    return run


@contextmanager
def _translated() -> Iterator[None]:
    """Turn library exceptions into messages a person can act on."""
    try:
        yield
    except BackendError:
        raise
    except Exception as error:
        translated = translate(error)
        if translated.kind is ErrorKind.OTHER:
            log.warning("unexpected backend error", exc_info=error)
        raise translated from error


def translate(error: Exception) -> BackendError:
    kind = ErrorKind
    match error:
        case SessionUnreadable():
            return BackendError(
                kind.SESSION,
                "The saved login cannot be read. It may belong to another Windows "
                "account, or the file is damaged.",
            )
        case errors.FloodWaitError():
            return BackendError(
                kind.FLOOD, "Too many attempts. Telegram asks you to wait.", error.seconds
            )
        case errors.SlowModeWaitError():
            return BackendError(
                kind.FLOOD, "This group is in slow mode. You have to wait.", error.seconds
            )
        case errors.PhonePasswordFloodError() | errors.PhoneNumberFloodError():
            return BackendError(kind.FLOOD, "Too many attempts. Try again tomorrow.")
        case errors.PhoneNumberInvalidError():
            return BackendError(kind.PHONE, "Telegram does not recognise that phone number.")
        case errors.PhoneNumberUnoccupiedError():
            return BackendError(
                kind.PHONE, "No Telegram account uses that number. Sign up in an official app."
            )
        case errors.PhoneNumberBannedError() | errors.UserDeactivatedBanError():
            return BackendError(kind.ACCOUNT, "Telegram has banned this account.")
        case errors.PhoneCodeExpiredError():
            return BackendError(kind.CODE_EXPIRED, "That code has expired. Request a new one.")
        case errors.PhoneCodeInvalidError() | errors.PhoneCodeEmptyError():
            return BackendError(kind.CODE, "That code is not right.")
        case errors.PasswordHashInvalidError():
            return BackendError(kind.PASSWORD, "That password is not right.")
        case errors.SendCodeUnavailableError():
            return BackendError(kind.CODE, "Telegram has no other way to send the code.")
        case errors.SessionPasswordNeededError():
            return BackendError(kind.PASSWORD, "This account has a password.")
        case errors.ApiIdInvalidError() | errors.ApiIdPublishedFloodError():
            return BackendError(kind.API_KEYS, "Telegram rejected the API ID or API hash.")
        case errors.UnauthorizedError() | errors.AuthKeyError():
            return BackendError(kind.SESSION, "Telegram signed this session out.")
        case errors.RPCError() if type(error) in _REFUSALS:
            return BackendError(kind.REFUSED, _REFUSALS[type(error)])
        case errors.RPCError() if error.message in _REFUSAL_CODES:
            return BackendError(kind.REFUSED, _REFUSAL_CODES[error.message])
        case errors.RPCError():
            return BackendError(kind.OTHER, f"Telegram reported an error ({error.message}).")
        case TimeoutError() | ConnectionError() | OSError() | asyncio.IncompleteReadError():
            return BackendError(kind.NETWORK, _OFFLINE)
        case _ if type(error).__module__.startswith("python_socks"):
            return BackendError(kind.NETWORK, _OFFLINE)
        case _:
            return BackendError(kind.OTHER, f"Unexpected problem ({type(error).__name__}).")
