"""In-memory backend for tests and --demo. Touches neither network nor disk."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass, field, replace
from datetime import datetime
from itertools import count
from typing import Any, BinaryIO

from peyk.backend import sample, sample_files
from peyk.backend.base import (
    AuthStep,
    BackendError,
    CodeSent,
    ErrorKind,
    Event,
    EventListener,
    InboxRead,
    Link,
    LinkListener,
    MessageAdded,
    MessageChanged,
    Progress,
    ReactionsChanged,
    Typing,
    Unsubscribe,
)
from peyk.files import Source
from peyk.models import (
    GENERAL_TOPIC_ID,
    AdminAction,
    AdminRights,
    Attachment,
    ButtonResult,
    Chat,
    ChatAdmin,
    ChatInvite,
    ChatMember,
    ChatSettings,
    ChatStats,
    ChatTopic,
    Folder,
    Found,
    JoinRequest,
    Kind,
    Media,
    MemberPermissions,
    Message,
    Profile,
    Reaction,
    ReactionMenu,
    Reply,
    Span,
    StickerPack,
    User,
    VoiceNote,
)
from peyk.store import is_channel_id
from peyk.text import format as fmt
from peyk.text import markup
from peyk.text.match import fold, score
from peyk.text.telegram_links import ChatLink

DEMO_CODE = "12345"
DEMO_PASSWORD = "demo"
_OWNER = AdminRights(
    True, True, True, True, True, True, True, True, False, True, True, True,
)


@dataclass
class _Desk:
    about: str = ""
    creator: bool = True
    can_edit: bool = True
    username: str = ""
    invite: str = ""
    extra_invites: list[ChatInvite] = field(default_factory=list)
    invite_serial: int = 0
    linked_id: int = 0
    signatures: bool = False
    signature_profiles: bool = False
    slowmode: int = 0
    forum: bool = False
    join_request: bool = False
    noforwards: bool = False
    prehistory_hidden: bool = False
    ttl: int = 0
    reactions: str = "all"
    reactions_limit: int = 11
    can_view_stats: bool = False
    photo: bool = False
    requests: list[JoinRequest] = field(default_factory=list)
    admins: list[ChatAdmin] = field(default_factory=list)
    members: list[ChatMember] = field(default_factory=list)
    topics: list[ChatTopic] = field(default_factory=list)
    log: list[tuple[str, AdminAction]] = field(default_factory=list)
    permissions: MemberPermissions = field(default_factory=MemberPermissions)


def _desk_for(chat: Chat) -> _Desk:
    me = User(sample.ME, "Demo", "demo_user")
    sara = User(sample.SARA, "Sara", "sara")
    owner = chat.id != sample.PHOTOS
    desk = _Desk(
        about="A place to talk.",
        creator=owner,
        can_edit=owner,
        invite=f"https://t.me/+chat{abs(chat.id)}",
        admins=[ChatAdmin(me, "owner", True, _OWNER)] if owner else [],
        members=[
            ChatMember(me, "creator" if owner else "member"),
            ChatMember(sara, "member"),
        ],
        log=[("settings", AdminAction("Demo changed the name", "2026-01-01 12:00"))],
    )
    if chat.id == sample.NEWS:
        desk.username = "peyk_news"
        desk.linked_id = sample.DISCUSS
        desk.signatures = True
        desk.can_view_stats = True
    elif chat.id == sample.BIG:
        desk.can_view_stats = True
        desk.requests = [JoinRequest(sara, "Please let me in", 1)]
        desk.topics = [ChatTopic(GENERAL_TOPIC_ID, "General")]
    return desk
_CHATTER = (
    (sample.GROUP, 51, "علی", "کسی هست؟ می\u200cخواهم یک سؤال بپرسم"),
    (sample.SARA, sample.SARA, "سارا محمدی", "راستی، فردا باران می\u200cآید ☔"),
    (sample.GROUP, 50, "Reza", "Tests pass on my machine."),
    (sample.MUTED, sample.MUTED, "Noisy Nick", "ping"),
)
_SHARED_KINDS = {
    "photos": frozenset({"photo"}),
    "videos": frozenset({"video", "video_note", "gif"}),
    "voice": frozenset({"voice"}),
    "music": frozenset({"audio"}),
    "files": frozenset({"document"}),
}


class FakeBackend:
    def __init__(
        self,
        signed_in: bool = True,
        password: str = DEMO_PASSWORD,
        hint: str = "it is 'demo'",
        user: User | None = None,
        delay: float = 0.0,
        chatter: float = 0.0,
    ) -> None:
        """With `chatter`, a new message arrives every that many seconds."""
        self.signed_in = signed_in
        self.password = password
        self.hint = hint
        self.user = user or User(sample.ME, "مهمان Demo", "demo_user")
        self.delay = delay
        self.chatter = chatter
        self.link = Link.OFFLINE
        self.calls: list[tuple[str, str]] = []
        self.failures: dict[str, list[Exception]] = {}
        self.closed = False
        self._listeners: list[LinkListener] = []
        self._event_listeners: list[EventListener] = []
        self._talking: asyncio.Task[None] | None = None
        chats, self.messages, self.folder_list = sample.build()
        self.chat_map: dict[int, Chat] = {c.id: c for c in chats}
        self.strangers: list[Chat] = [Chat(60, "Zahra Contact", Kind.USER, contact=True)]
        self.tokens: set[int] = set()
        self.lose_next_reply = False  # the message arrives but we never hear of it
        self.sent_files: dict[int, bytes] = {}
        self._file_ids = count(9000)
        self.menus: dict[int, ReactionMenu] = {}  # where they differ from the usual
        self.button_answers: dict[tuple[int, int, int, int], ButtonResult] = {}
        self.sticker_list: list[StickerPack] = list(sample.STICKER_PACKS)
        self.gifs: tuple[Media, ...] = sample.GIFS
        self.pins: dict[int, list[int]] = {
            chat_id: [m.id for m in self.messages[chat_id] if m.text and not m.service][:count]
            for chat_id, count in ((sample.GROUP, 2), (sample.SARA, 1))
        }
        self.most_pinned_chats = 5
        self.desks: dict[int, _Desk] = {}

    def fail(self, method: str, *failures: Exception) -> None:
        """Make the next calls to `method` raise."""
        self.failures.setdefault(method, []).extend(failures)

    async def _step(self, method: str, argument: str = "") -> None:
        self.calls.append((method, argument))
        await asyncio.sleep(self.delay)
        if self.failures.get(method):
            raise self.failures[method].pop(0)

    def on_link(self, listener: LinkListener) -> Unsubscribe:
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    def on_event(self, listener: EventListener) -> Unsubscribe:
        self._event_listeners.append(listener)
        return lambda: self._event_listeners.remove(listener)

    def emit(self, event: Event) -> None:
        for listener in list(self._event_listeners):
            listener(event)

    def set_link(self, link: Link) -> None:
        self.link = link
        for listener in list(self._listeners):
            listener(link)

    async def connect(self) -> AuthStep:
        self.set_link(Link.CONNECTING)
        try:
            await self._step("connect")
        except BaseException:
            self.set_link(Link.OFFLINE)
            raise
        self.set_link(Link.ONLINE)
        return AuthStep.READY if self.signed_in else AuthStep.PHONE

    async def send_code(self, phone: str) -> CodeSent:
        await self._step("send_code", phone)
        return CodeSent("to your other Telegram apps", len(DEMO_CODE), can_resend=True)

    async def resend_code(self) -> CodeSent:
        await self._step("resend_code")
        return CodeSent("by SMS", len(DEMO_CODE))

    async def submit_code(self, code: str) -> AuthStep:
        await self._step("submit_code", code)
        if code != DEMO_CODE:
            raise BackendError(ErrorKind.CODE, "That code is not right.")
        if self.password:
            return AuthStep.PASSWORD
        self.signed_in = True
        return AuthStep.READY

    async def password_hint(self) -> str:
        await self._step("password_hint")
        return self.hint

    async def submit_password(self, password: str) -> AuthStep:
        await self._step("submit_password", password)
        if password != self.password:
            raise BackendError(ErrorKind.PASSWORD, "That password is not right.")
        self.signed_in = True
        return AuthStep.READY

    async def me(self) -> User:
        await self._step("me")
        if self.chatter and self._talking is None:
            self._talking = asyncio.create_task(self._talk())
        return self.user

    # -- chats and messages

    async def chats(self, limit: int | None = None) -> AsyncIterator[list[Chat]]:
        await self._step("chats", "" if limit is None else str(limit))
        found = list(self.chat_map.values())[:limit]
        for start in range(0, len(found), 6):
            yield found[start : start + 6]
            await asyncio.sleep(self.delay)

    async def folders(self) -> list[Folder]:
        await self._step("folders")
        return list(self.folder_list)

    async def history(
        self, chat_id: int, before: int = 0, after: int = 0, limit: int = 50
    ) -> list[Message]:
        place = f"after {after}" if after else str(before)
        await self._step("history", f"{chat_id}:{place}:{limit}")
        messages = self.messages.get(chat_id, [])
        if after:
            return [m for m in messages if m.id > after][:limit]
        return [m for m in messages if not before or m.id < before][-limit:]

    async def around(self, chat_id: int, message_id: int, limit: int = 50) -> list[Message]:
        await self._step("around", f"{chat_id}:{message_id}:{limit}")
        messages = self.messages.get(chat_id, [])
        older = [m for m in messages if m.id < message_id][-(limit - limit // 2) :]
        return older + [m for m in messages if m.id >= message_id][: limit // 2]

    async def mark_read(self, chat_id: int, up_to: int, mentions: bool = False) -> None:
        await self._step("mark_read", f"{chat_id}:{up_to}" + (":mentions" if mentions else ""))
        chat = self.chat_map[chat_id]
        unread = sum(not m.outgoing and m.id > up_to for m in self.messages[chat_id])
        self.chat_map[chat_id] = replace(chat, unread=unread, read_inbox=up_to)
        self.emit(InboxRead(chat_id, up_to, unread))

    # -- writing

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
        how = f"{chat_id}:{text}"
        if comment_to:
            how += f":comment:{comment_to}"
        elif reply_to:
            how += f":{reply_to}"
        await self._step("send", how)
        if token in self.tokens:
            return None
        self.tokens.add(token)
        where, thread = chat_id, reply_to
        if comment_to:
            discuss, root = await self.discussion(chat_id, comment_to)
            where, thread = discuss.id, root
            post = self._find(chat_id, comment_to)
            if post is not None:
                self._bump_comments(chat_id, comment_to)
        original = self._find(where, thread) if thread else None
        reply = None
        if original:
            name = "You" if original.outgoing else original.sender
            reply = Reply(original.id, name, fmt.body(original))
        message = self.receive(
            where,
            text,
            sample.ME,
            "You",
            quiet=True,
            spans=spans,
            reply=reply,
            media=uploaded,
        )
        if self.lose_next_reply:
            self.lose_next_reply = False
            raise BackendError(ErrorKind.NETWORK, "Could not reach Telegram.")
        return message

    async def discussion(self, chat_id: int, message_id: int) -> tuple[Chat, int]:
        await self._step("discussion", f"{chat_id}:{message_id}")
        post = self._find(chat_id, message_id)
        if post is None or post.comments is None:
            raise BackendError(ErrorKind.REFUSED, "Comments are not available for this post.")
        root = sample.COMMENT_ROOTS.get(message_id)
        if root is None or self._find(sample.DISCUSS, root) is None:
            raise BackendError(ErrorKind.REFUSED, "Comments are not available for this post.")
        chat = self.chat_map.get(sample.DISCUSS)
        if chat is None:
            messages = self.messages.get(sample.DISCUSS, [])
            chat = Chat(
                sample.DISCUSS,
                "Peyk News Comments",
                Kind.GROUP,
                last=messages[-1] if messages else None,
            )
            self.chat_map[sample.DISCUSS] = chat
        return chat, root

    def _bump_comments(self, chat_id: int, message_id: int) -> None:
        messages = self.messages[chat_id]
        for i, message in enumerate(messages):
            if message.id == message_id and message.comments is not None:
                messages[i] = replace(message, comments=message.comments + 1)
                self.emit(MessageChanged(messages[i]))
                return

    def _find(self, chat_id: int, message_id: int) -> Message | None:
        return next((m for m in self.messages.get(chat_id, []) if m.id == message_id), None)

    async def edit(
        self,
        chat_id: int,
        message_id: int,
        text: str,
        formatting: bool = True,
        *,
        mentions: tuple[Span, ...] | None = None,
    ) -> Message:
        await self._step("edit", f"{chat_id}:{message_id}:{text}")
        old = self._find(chat_id, message_id)
        if old is None:
            raise BackendError(ErrorKind.REFUSED, "That message no longer exists.")
        ranges = [(s.start, s.end) for s in old.spans]
        revised = markup.revise(old.text, ranges, text, formatting, mentions or ())
        spans = list(revised.spans)
        for span, place in zip(old.spans, revised.carried, strict=True):
            if place and not (mentions is not None and span.user_id):
                spans.append(replace(span, start=place[0], end=place[1]))
        new = replace(old, text=revised.text, spans=tuple(spans), edited=True)
        messages = self.messages[chat_id]
        messages[messages.index(old)] = new
        return new

    async def delete(self, chat_id: int, ids: list[int], for_everyone: bool) -> None:
        who = "everyone" if for_everyone else "me"
        await self._step("delete", f"{chat_id}:{','.join(map(str, ids))}:{who}")
        self.messages[chat_id] = [m for m in self.messages[chat_id] if m.id not in ids]
        left = self.messages[chat_id]
        last = left[-1] if left else None
        self.chat_map[chat_id] = replace(self.chat_map[chat_id], last=last)

    # -- files

    async def upload(self, attachment: Attachment | VoiceNote, progress: Progress) -> Media:
        if isinstance(attachment, VoiceNote):
            await self._step("upload", f"voice:{attachment.duration}")
            await self._pretend(attachment.size, progress)
            file_id = next(self._file_ids)
            self.sent_files[file_id] = attachment.data
            label = f"Voice message {fmt.duration(attachment.duration)}"
            return Media("voice", label, file_id, "", "audio/ogg", attachment.size)
        await self._step("upload", attachment.name + (":photo" if attachment.as_photo else ""))
        source = Source(attachment.path)
        try:
            data = source.read()
        finally:
            source.close()
        await self._pretend(len(data), progress)
        file_id = next(self._file_ids)
        self.sent_files[file_id] = data
        name, size = attachment.name, len(data)
        if not attachment.as_photo:
            return Media("document", f"File {name} ({fmt.size(size)})", file_id, name, size=size)
        width, height = sample_files.size_of(data)
        return Media("photo", f"Photo {width}x{height}", file_id, size=size, picture=True,
                     width=width, height=height)  # fmt: skip

    async def _pretend(self, size: int, progress: Progress) -> None:
        steps = 10 if self.delay else 2
        for step in range(steps + 1):
            progress(size * step // steps, size)
            await asyncio.sleep(self.delay)

    def _content(self, chat_id: int, message_id: int) -> tuple[Media, bytes]:
        message = self._find(chat_id, message_id)
        if message is None or message.media is None or not message.media.id:
            raise BackendError(ErrorKind.REFUSED, "That message no longer exists.")
        media = message.media
        return media, self.sent_files.get(media.id) or sample_files.content(media)

    async def picture(self, chat_id: int, message_id: int, side: int) -> bytes | None:
        await self._step("picture", f"{chat_id}:{message_id}:{side}")
        media, data = self._content(chat_id, message_id)
        return data if media.kind == "photo" else sample_files.picture(media)

    async def profile(self, peer_id: int) -> Profile:
        await self._step("profile", str(peer_id))
        chat = self.chat_map.get(peer_id)
        if chat is None:
            chat = next((c for c in self.strangers if c.id == peer_id), None)
        if chat:
            if peer_id == sample.NEWS:
                return Profile(chat.title, chat.kind, "News about Peyk", ("peyk_news",), 1200)
            if peer_id == sample.GROUP:
                return Profile(chat.title, chat.kind, "See https://t.me/peyk_news", members=4)
            names = (chat.username,) if chat.username else ()
            return Profile(chat.title, chat.kind, usernames=names)
        for messages in self.messages.values():
            for message in messages:
                if message.sender_id == peer_id:
                    return Profile(message.sender, Kind.USER)
        raise BackendError(ErrorKind.REFUSED, "This profile is unavailable.")

    async def profile_picture(self, peer_id: int, side: int) -> bytes | None:
        await self._step("profile_picture", f"{peer_id}:{side}")
        return sample_files.avatar(peer_id)

    async def download(
        self, chat_id: int, message_id: int, sink: BinaryIO, progress: Progress
    ) -> None:
        await self._step("download", f"{chat_id}:{message_id}")
        _, data = self._content(chat_id, message_id)
        await self._pretend(len(data), progress)
        sink.write(data)

    # -- stickers and GIFs

    async def sticker_packs(self) -> list[StickerPack]:
        await self._step("sticker_packs")
        return [
            p if p.key in ("recent", "faved") else replace(p, stickers=())
            for p in self.sticker_list
        ]

    async def stickers(self, pack: str) -> tuple[Media, ...]:
        await self._step("stickers", pack)
        found = next((p for p in self.sticker_list if p.key == pack), None)
        if found is None:
            raise BackendError(ErrorKind.REFUSED, "This sticker set is no longer installed.")
        return found.stickers

    async def saved_gifs(self) -> tuple[Media, ...]:
        await self._step("saved_gifs")
        return self.gifs

    async def file_picture(self, file_id: int, side: int) -> bytes | None:
        await self._step("file_picture", f"{file_id}:{side}")
        everything = [*self.gifs, *(s for p in self.sticker_list for s in p.stickers)]
        found = next((m for m in everything if m.id == file_id), None)
        if found is None:
            raise BackendError(ErrorKind.REFUSED, "That is no longer in your collection.")
        return sample_files.picture(found)

    async def animation(self, chat_id: int, message_id: int) -> bytes | None:
        await self._step("animation", f"{chat_id}:{message_id}")
        media, _ = self._content(chat_id, message_id)
        return sample_files.animation_file(media)

    async def file_animation(self, file_id: int) -> bytes | None:
        await self._step("file_animation", str(file_id))
        everything = [*self.gifs, *(s for p in self.sticker_list for s in p.stickers)]
        found = next((m for m in everything if m.id == file_id), None)
        if found is None:
            raise BackendError(ErrorKind.REFUSED, "That is no longer in your collection.")
        return sample_files.animation_file(found)

    # -- reactions and typing

    async def reaction_menu(self, chat_id: int) -> ReactionMenu:
        await self._step("reaction_menu", str(chat_id))
        return self.menus.get(chat_id, ReactionMenu(sample.REACTIONS))

    async def react(
        self, chat_id: int, message_id: int, keys: tuple[str, ...]
    ) -> tuple[Reaction, ...]:
        await self._step("react", f"{chat_id}:{message_id}:{','.join(keys)}")
        message = self._find(chat_id, message_id)
        if message is None:
            raise BackendError(ErrorKind.REFUSED, "That message no longer exists.")
        others = {r.key: r.count - r.mine for r in message.reactions}
        counts = others | {key: others.get(key, 0) + 1 for key in keys}
        given = sample.reacted(*((k, n, k in keys) for k, n in counts.items() if n))
        self.set_reactions(message, given)
        return given

    async def click_button(
        self, chat_id: int, message_id: int, row: int, col: int
    ) -> ButtonResult:
        await self._step("click_button", f"{chat_id}:{message_id}:{row}:{col}")
        message = self._find(chat_id, message_id)
        if message is None:
            raise BackendError(ErrorKind.REFUSED, "That message no longer exists.")
        try:
            button = message.buttons[row][col]
        except IndexError as error:
            raise BackendError(ErrorKind.REFUSED, "That button is gone.") from error
        if button.kind == "url":
            return ButtonResult(url=button.data)
        if button.kind != "callback":
            raise BackendError(ErrorKind.REFUSED, "That button cannot be used here.")
        return self.button_answers.get(
            (chat_id, message_id, row, col), ButtonResult(f"OK: {button.text}")
        )

    def set_reactions(self, message: Message, reactions: tuple[Reaction, ...]) -> None:
        messages = self.messages[message.chat_id]
        index = next(i for i, m in enumerate(messages) if m.id == message.id)
        messages[index] = replace(messages[index], reactions=reactions)

    async def refresh_reactions(self, chat_id: int, ids: list[int]) -> None:
        await self._step("refresh_reactions", f"{chat_id}:{','.join(map(str, ids))}")
        for message_id in ids:
            message = self._find(chat_id, message_id)
            if message:
                self.emit(ReactionsChanged(chat_id, message_id, message.reactions))

    async def typing(self, chat_id: int) -> None:
        await self._step("typing", str(chat_id))

    # -- forwarding and pinning

    async def forward(
        self, from_chat: int, message_id: int, to_chat: int, token: int, with_author: bool
    ) -> Message | None:
        how = "author" if with_author else "no author"
        await self._step("forward", f"{from_chat}:{message_id}:{to_chat}:{how}")
        if token in self.tokens:
            return None
        self.tokens.add(token)
        original = self._find(from_chat, message_id)
        if original is None:
            raise BackendError(ErrorKind.REFUSED, "That message no longer exists.")
        author = ""
        if with_author:
            source = self.chat_map.get(from_chat)
            own = "You" if original.outgoing else original.sender
            channel = source.title if source and source.kind is Kind.CHANNEL else ""
            author = original.forwarded or channel or own
        return self.receive(to_chat, original.text, sample.ME, "You", quiet=True,
                            spans=original.spans, media=original.media,
                            forwarded=author)  # fmt: skip

    async def pinned(self, chat_id: int) -> list[Message]:
        await self._step("pinned", str(chat_id))
        ids = self.pins.get(chat_id, [])
        return [m for m in reversed(self.messages.get(chat_id, [])) if m.id in ids]

    async def shared_media(
        self, chat_id: int, kind: str, before: int = 0, limit: int = 50
    ) -> list[Message]:
        await self._step("shared_media", f"{chat_id}:{kind}:{before}:{limit}")
        history = reversed(self.messages.get(chat_id, []))
        if kind == "links":
            found = [
                m
                for m in history
                if any(s.kind == "link" for s in m.spans) and (not before or m.id < before)
            ]
            return found[:limit]
        try:
            kinds = _SHARED_KINDS[kind]
        except KeyError as error:
            raise ValueError(f"unknown shared media kind: {kind}") from error
        found = [
            m
            for m in history
            if m.media and m.media.kind in kinds and (not before or m.id < before)
        ]
        return found[:limit]

    async def pin(
        self, chat_id: int, message_id: int, pinned: bool, silent: bool = False,
        only_me: bool = False,
    ) -> None:
        how = ":silent" * silent + ":only me" * only_me
        await self._step("pin" if pinned else "unpin", f"{chat_id}:{message_id}{how}")
        pins = self.pins.setdefault(chat_id, [])
        if message_id in pins:
            pins.remove(message_id)
        if pinned:
            pins.append(message_id)

    # -- managing chats

    async def mute(self, chat_id: int, until: float) -> None:
        await self._step("mute", f"{chat_id}:{until}")
        self.chat_map[chat_id] = replace(self.chat_map[chat_id], muted_until=until)

    async def archive(self, chat_id: int, archived: bool) -> None:
        await self._step("archive" if archived else "unarchive", str(chat_id))
        self.chat_map[chat_id] = replace(self.chat_map[chat_id], archived=archived)

    async def pin_chat(self, chat_id: int, pinned: bool) -> None:
        await self._step("pin_chat" if pinned else "unpin_chat", str(chat_id))
        order = sorted((c for c in self.chat_map.values() if c.pin), key=lambda c: c.pin)
        order = [c.id for c in order if c.id != chat_id]
        if pinned:
            if len(order) >= self.most_pinned_chats:
                raise BackendError(ErrorKind.REFUSED, "You have pinned as many chats as "
                                   "Telegram allows. Unpin one first.")  # fmt: skip
            order.insert(0, chat_id)
        for chat in list(self.chat_map.values()):
            place = order.index(chat.id) + 1 if chat.id in order else 0
            self.chat_map[chat.id] = replace(chat, pin=place)

    async def mark_unread(self, chat_id: int, unread: bool) -> None:
        await self._step("mark_unread" if unread else "mark_not_unread", str(chat_id))
        self.chat_map[chat_id] = replace(self.chat_map[chat_id], marked_unread=unread)

    async def leave(self, chat_id: int) -> None:
        await self._step("leave", str(chat_id))

    def _open_desk(self, chat_id: int, *, edit: bool = False) -> tuple[Chat, _Desk]:
        chat = self.chat_map.get(chat_id)
        if chat is None or chat.kind not in (Kind.GROUP, Kind.CHANNEL):
            raise BackendError(ErrorKind.REFUSED, "This chat has no settings.")
        desk = self.desks.get(chat_id)
        if desk is None:
            desk = _desk_for(chat)
            self.desks[chat_id] = desk
        if edit and not desk.can_edit:
            raise BackendError(ErrorKind.REFUSED, "Only admins of this chat can do that.")
        return chat, desk

    def _settings_of(self, chat: Chat, desk: _Desk) -> ChatSettings:
        linked = self.chat_map.get(desk.linked_id)
        basic = chat.kind is Kind.GROUP and not is_channel_id(chat.id)
        return ChatSettings(
            chat_id=chat.id, title=chat.title, about=desk.about, kind=chat.kind, basic=basic,
            creator=desk.creator, can_edit=desk.can_edit, username=desk.username,
            members=len(desk.members), admins=len(desk.admins),
            banned=sum(member.status == "banned" for member in desk.members),
            invite=desk.invite, linked_id=desk.linked_id,
            linked_title=linked.title if linked else "", signatures=desk.signatures,
            signature_profiles=desk.signature_profiles, slowmode=desk.slowmode, forum=desk.forum,
            join_request=desk.join_request, noforwards=desk.noforwards,
            prehistory_hidden=desk.prehistory_hidden, ttl=desk.ttl, reactions=desk.reactions,
            reactions_limit=desk.reactions_limit, can_view_stats=desk.can_view_stats,
            requests_pending=len(desk.requests), photo=desk.photo, can_delete=desk.creator,
            permissions=desk.permissions,
        )

    async def chat_settings(self, chat_id: int) -> ChatSettings:
        await self._step("chat_settings", str(chat_id))
        chat, desk = self._open_desk(chat_id)
        return self._settings_of(chat, desk)

    async def set_chat_title(self, chat_id: int, title: str) -> None:
        await self._step("set_chat_title", f"{chat_id}:{title}")
        chat, desk = self._open_desk(chat_id, edit=True)
        if not title.strip():
            raise BackendError(ErrorKind.REFUSED, "The name cannot be empty.")
        self.chat_map[chat_id] = replace(chat, title=title.strip())
        desk.log.insert(0, ("settings", AdminAction("Demo changed the name", "now")))

    async def set_chat_about(self, chat_id: int, about: str) -> None:
        await self._step("set_chat_about", f"{chat_id}:{about}")
        _, desk = self._open_desk(chat_id, edit=True)
        desk.about = about

    async def set_chat_photo(self, chat_id: int, path: str) -> None:
        await self._step("set_chat_photo", f"{chat_id}:{path}")
        _, desk = self._open_desk(chat_id, edit=True)
        desk.photo = bool(path)

    async def set_username(self, chat_id: int, username: str) -> None:
        await self._step("set_username", f"{chat_id}:{username}")
        chat, desk = self._open_desk(chat_id, edit=True)
        if chat.kind is Kind.GROUP and not is_channel_id(chat_id):
            raise BackendError(ErrorKind.REFUSED, "A basic group does not have this.")
        desk.username = username.lstrip("@")
        self.chat_map[chat_id] = replace(self.chat_map[chat_id], username=desk.username)

    async def invite_links(self, chat_id: int) -> list[ChatInvite]:
        await self._step("invite_links", str(chat_id))
        _, desk = self._open_desk(chat_id)
        primary = [ChatInvite(desk.invite, primary=True)] if desk.invite else []
        return primary + list(desk.extra_invites)

    async def create_invite(
        self, chat_id: int, *, limit: int = 0, expires: int = 0, request: bool = False,
        title: str = "",
    ) -> ChatInvite:
        await self._step("create_invite", f"{chat_id}:{limit}:{request}")
        chat, desk = self._open_desk(chat_id, edit=True)
        basic = chat.kind is Kind.GROUP and not is_channel_id(chat_id)
        if basic and (limit or expires or request or title):
            raise BackendError(ErrorKind.REFUSED, "A basic group does not have this.")
        desk.invite_serial += 1
        invite = ChatInvite(f"https://t.me/+{chat_id}-{desk.invite_serial}", title, 0, limit,
                            expires, request)
        if basic:
            desk.invite = invite.link
            return replace(invite, primary=True)
        desk.extra_invites.append(invite)
        desk.log.insert(0, ("invites", AdminAction("Demo created an invite link", "now")))
        return invite

    async def revoke_invite(self, chat_id: int, link: str) -> None:
        await self._step("revoke_invite", f"{chat_id}:{link}")
        _, desk = self._open_desk(chat_id, edit=True)
        if desk.invite == link:
            desk.invite_serial += 1
            desk.invite = f"https://t.me/+{chat_id}-{desk.invite_serial}"
        desk.extra_invites = [item for item in desk.extra_invites if item.link != link]

    async def discussion_groups(self) -> list[Chat]:
        await self._step("discussion_groups")
        return [
            chat for chat in self.chat_map.values()
            if chat.kind is Kind.GROUP and is_channel_id(chat.id)
            and self._open_desk(chat.id)[1].can_edit
        ]

    async def set_discussion(self, chat_id: int, group_id: int) -> None:
        await self._step("set_discussion", f"{chat_id}:{group_id}")
        chat, desk = self._open_desk(chat_id, edit=True)
        if chat.kind is not Kind.CHANNEL:
            raise BackendError(ErrorKind.REFUSED, "Only a channel has a discussion group.")
        if group_id and not any(group.id == group_id for group in await self.discussion_groups()):
            raise BackendError(ErrorKind.REFUSED, "That group cannot be linked.")
        desk.linked_id = group_id

    async def set_signatures(self, chat_id: int, on: bool, profiles: bool) -> None:
        await self._step("set_signatures", f"{chat_id}:{on}:{profiles}")
        chat, desk = self._open_desk(chat_id, edit=True)
        if chat.kind is not Kind.CHANNEL:
            raise BackendError(ErrorKind.REFUSED, "Only a channel signs messages.")
        desk.signatures, desk.signature_profiles = on, profiles

    async def set_permissions(self, chat_id: int, permissions: MemberPermissions) -> None:
        await self._step("set_permissions", str(chat_id))
        chat, desk = self._open_desk(chat_id, edit=True)
        if chat.kind is Kind.CHANNEL or not is_channel_id(chat_id):
            raise BackendError(ErrorKind.REFUSED, "A basic group does not have this.")
        desk.permissions = permissions

    async def set_slow_mode(self, chat_id: int, seconds: int) -> None:
        await self._step("set_slow_mode", f"{chat_id}:{seconds}")
        chat, desk = self._open_desk(chat_id, edit=True)
        if not is_channel_id(chat_id) or chat.kind is Kind.CHANNEL:
            raise BackendError(ErrorKind.REFUSED, "Slow mode is for a supergroup.")
        desk.slowmode = seconds

    async def set_history_hidden(self, chat_id: int, hidden: bool) -> None:
        await self._step("set_history_hidden", f"{chat_id}:{hidden}")
        _, desk = self._open_desk(chat_id, edit=True)
        if not is_channel_id(chat_id):
            raise BackendError(ErrorKind.REFUSED, "A basic group does not have this.")
        desk.prehistory_hidden = hidden

    async def set_noforwards(self, chat_id: int, on: bool) -> None:
        await self._step("set_noforwards", f"{chat_id}:{on}")
        _, desk = self._open_desk(chat_id, edit=True)
        if not is_channel_id(chat_id):
            raise BackendError(ErrorKind.REFUSED, "A basic group does not have this.")
        desk.noforwards = on

    async def set_join_request(self, chat_id: int, on: bool) -> None:
        await self._step("set_join_request", f"{chat_id}:{on}")
        _, desk = self._open_desk(chat_id, edit=True)
        if not is_channel_id(chat_id):
            raise BackendError(ErrorKind.REFUSED, "A basic group does not have this.")
        desk.join_request = on

    async def set_chat_reactions(self, chat_id: int, reactions: str | None, limit: int) -> None:
        await self._step("set_chat_reactions", f"{chat_id}:{reactions}")
        _, desk = self._open_desk(chat_id, edit=True)
        if not is_channel_id(chat_id):
            raise BackendError(ErrorKind.REFUSED, "A basic group does not have this.")
        if reactions is not None:
            desk.reactions = reactions
        if limit:
            desk.reactions_limit = limit

    async def set_forum(self, chat_id: int, on: bool) -> None:
        await self._step("set_forum", f"{chat_id}:{on}")
        chat, desk = self._open_desk(chat_id, edit=True)
        if chat.kind is not Kind.GROUP or not is_channel_id(chat_id):
            raise BackendError(ErrorKind.REFUSED, "Topics are for a supergroup.")
        desk.forum = on

    async def set_ttl(self, chat_id: int, seconds: int) -> None:
        await self._step("set_ttl", f"{chat_id}:{seconds}")
        _, desk = self._open_desk(chat_id, edit=True)
        if not is_channel_id(chat_id):
            raise BackendError(ErrorKind.REFUSED, "A basic group does not have this.")
        desk.ttl = seconds

    async def admins(self, chat_id: int) -> list[ChatAdmin]:
        await self._step("admins", str(chat_id))
        _, desk = self._open_desk(chat_id)
        return list(desk.admins)

    async def set_admin(self, chat_id, user_id, rights, rank="") -> None:
        await self._step("set_admin", f"{chat_id}:{user_id}:{rights is not None}")
        _, desk = self._open_desk(chat_id, edit=True)
        desk.admins = [admin for admin in desk.admins if admin.user.id != user_id]
        member = next((item for item in desk.members if item.user.id == user_id), None)
        if rights is None:
            if member:
                desk.members = [
                    ChatMember(member.user, "member") if item.user.id == user_id else item
                    for item in desk.members
                ]
            return
        user = member.user if member else User(user_id, f"User {user_id}")
        desk.admins.append(ChatAdmin(user, rank, False, rights))
        if member is None:
            desk.members.append(ChatMember(user, "admin"))
        else:
            desk.members = [
                ChatMember(user, "admin") if item.user.id == user_id else item
                for item in desk.members
            ]

    async def chat_members(
        self, chat_id: int, query: str, *, banned: bool = False,
    ) -> list[ChatMember]:
        await self._step("chat_members", f"{chat_id}:{query}")
        _, desk = self._open_desk(chat_id)
        folded = query.casefold()
        return [
            member for member in desk.members
            if (member.status == "banned") == banned
            and (not folded or folded in member.user.name.casefold()
                 or folded in member.user.username.casefold())
        ]

    async def add_chat_member(self, chat_id: int, username: str) -> None:
        await self._step("add_chat_member", f"{chat_id}:{username}")
        _, desk = self._open_desk(chat_id, edit=True)
        handle = username.lstrip("@").casefold()
        chat = next(
            (chat for chat in self.chat_map.values()
             if chat.kind is Kind.USER and chat.username.casefold() == handle),
            None,
        )
        if chat is None:
            raise BackendError(ErrorKind.REFUSED, "That username was not found.")
        if all(member.user.id != chat.id for member in desk.members):
            desk.members.append(ChatMember(User(chat.id, chat.title, chat.username)))

    async def set_member(self, chat_id, user_id, action, permissions=None) -> None:
        await self._step("set_member", f"{chat_id}:{user_id}:{action}")
        chat, desk = self._open_desk(chat_id, edit=True)
        basic = chat.kind is Kind.GROUP and not is_channel_id(chat_id)
        if basic and action != "kick":
            raise BackendError(ErrorKind.REFUSED, "A basic group can only remove a member.")
        kept = []
        for member in desk.members:
            if member.user.id != user_id:
                kept.append(member)
                continue
            if action == "kick":
                continue
            if action == "ban":
                kept.append(ChatMember(member.user, "banned"))
            elif action == "unban":
                continue
            elif action == "restrict":
                kept.append(ChatMember(member.user, "restricted", permissions))
            else:
                raise BackendError(ErrorKind.REFUSED, "That member action is unknown.")
        desk.members = kept

    async def join_requests(self, chat_id: int) -> list[JoinRequest]:
        await self._step("join_requests", str(chat_id))
        _, desk = self._open_desk(chat_id)
        if not is_channel_id(chat_id):
            raise BackendError(ErrorKind.REFUSED, "A basic group does not have this.")
        return list(desk.requests)

    async def answer_request(self, chat_id: int, user_id: int, approve: bool) -> None:
        await self._step("answer_request", f"{chat_id}:{user_id}:{approve}")
        _, desk = self._open_desk(chat_id, edit=True)
        wanted = next((item for item in desk.requests if item.user.id == user_id), None)
        desk.requests = [item for item in desk.requests if item.user.id != user_id]
        if approve and wanted and all(member.user.id != user_id for member in desk.members):
            desk.members.append(ChatMember(wanted.user, "member"))

    async def answer_all_requests(self, chat_id: int, approve: bool) -> None:
        await self._step("answer_all_requests", f"{chat_id}:{approve}")
        _, desk = self._open_desk(chat_id, edit=True)
        if approve:
            known = {member.user.id for member in desk.members}
            desk.members.extend(
                ChatMember(item.user, "member")
                for item in desk.requests
                if item.user.id not in known
            )
        desk.requests.clear()

    async def topics(self, chat_id: int) -> list[ChatTopic]:
        await self._step("topics", str(chat_id))
        chat, desk = self._open_desk(chat_id)
        if chat.kind is not Kind.GROUP or not is_channel_id(chat_id):
            raise BackendError(ErrorKind.REFUSED, "A basic group does not have this.")
        return list(desk.topics)

    async def create_topic(self, chat_id: int, title: str) -> ChatTopic:
        await self._step("create_topic", f"{chat_id}:{title}")
        chat, desk = self._open_desk(chat_id, edit=True)
        if chat.kind is not Kind.GROUP or not is_channel_id(chat_id):
            raise BackendError(ErrorKind.REFUSED, "A basic group does not have this.")
        if not desk.forum:
            raise BackendError(ErrorKind.REFUSED, "Turn topics on first.")
        topic = ChatTopic(max((item.id for item in desk.topics), default=0) + 1, title.strip())
        desk.topics.append(topic)
        return topic

    async def set_topic(self, chat_id, topic_id, *, title="", closed=None, delete=False) -> None:
        await self._step("set_topic", f"{chat_id}:{topic_id}:{delete}")
        _, desk = self._open_desk(chat_id, edit=True)
        if delete:
            if topic_id == GENERAL_TOPIC_ID:
                raise BackendError(ErrorKind.REFUSED, "The General topic cannot be deleted.")
            desk.topics = [item for item in desk.topics if item.id != topic_id]
            return
        desk.topics = [
            replace(
                item, title=title.strip() or item.title,
                closed=item.closed if closed is None else closed,
            )
            if item.id == topic_id else item
            for item in desk.topics
        ]

    async def admin_log(self, chat_id: int, kind: str) -> list[AdminAction]:
        await self._step("admin_log", f"{chat_id}:{kind}")
        _, desk = self._open_desk(chat_id)
        if not is_channel_id(chat_id):
            raise BackendError(ErrorKind.REFUSED, "A basic group does not have this.")
        return [entry for category, entry in desk.log if kind in {"all", category}]

    async def chat_stats(self, chat_id: int) -> ChatStats:
        await self._step("chat_stats", str(chat_id))
        chat, desk = self._open_desk(chat_id)
        if not is_channel_id(chat_id) or not desk.can_view_stats:
            raise BackendError(ErrorKind.REFUSED, "A basic group does not have this.")
        if chat.kind is Kind.CHANNEL:
            lines = (
                "Followers 12", "Views per post 4", "Shares per post 1", "Notifications on 80%",
            )
        else:
            lines = ("Members 30", "Messages 8", "Viewers 5", "Posters 2")
        return ChatStats(lines)

    async def delete_chat(self, chat_id: int) -> None:
        await self._step("delete_chat", str(chat_id))
        _, desk = self._open_desk(chat_id, edit=True)
        if not desk.creator:
            raise BackendError(ErrorKind.REFUSED, "Only the owner can delete this chat.")
        self.desks.pop(chat_id, None)
        self.chat_map.pop(chat_id, None)
        self.messages.pop(chat_id, None)

    async def clear_chat(self, chat_id: int, up_to: int, for_everyone: bool) -> None:
        await self._step("clear_chat", f"{chat_id}:{up_to}:{for_everyone}")

    # -- searching

    async def resolve_link(self, link: ChatLink) -> Chat:
        await self._step("resolve_link", link.username)
        if link.username.lower() == "peyk_news":
            return self.chat_map[sample.NEWS]
        for chat in [*self.chat_map.values(), *self.strangers]:
            if link.username and chat.username.lower() == link.username.lower():
                return chat
            if link.channel_id and chat.id == -(10**12 + link.channel_id):
                return chat
        raise BackendError(ErrorKind.REFUSED, "This Telegram chat is unavailable.")

    async def find_chats(self, query: str) -> list[Chat]:
        await self._step("find_chats", query)
        return [c for c in self.strangers if score(query, c.title, c.username) is not None]

    async def members(self, chat_id: int, query: str, *, for_mention: bool = False) -> list[User]:
        await self._step("members", f"{chat_id}:{query}")
        people = {
            m.sender_id: User(m.sender_id, m.sender)
            for m in self.messages.get(chat_id, [])
            if not m.service and m.sender_id
        }
        if for_mention:
            people = {
                uid: replace(user, username=chat.username)
                if (chat := self.chat_map.get(uid))
                else user
                for uid, user in people.items()
                if uid > 0 and uid != sample.ME
            }
        return [u for u in people.values() if score(query, u.name, u.username) is not None]

    async def search(
        self, query: str, chat_id: int | None = None, sender_id: int | None = None
    ) -> AsyncIterator[list[Found]]:
        await self._step("search", f"{query}:{chat_id}:{sender_id}")
        hits = []
        for where, messages in self.messages.items():
            if chat_id in (None, where):
                for m in messages:
                    fits = not query or fold(query) in fold(m.text)
                    if fits and not m.service and sender_id in (None, m.sender_id):
                        chat = self.chat_map[where] if chat_id is None else None
                        hits.append(Found(m, chat))
        hits.sort(key=lambda hit: hit.message.date, reverse=True)
        for start in range(0, len(hits), 30):
            if start:
                await self._step("search_more", query)
            yield hits[start : start + 30]

    def receive(
        self,
        chat_id: int,
        text: str,
        sender_id: int = 99,
        sender: str = "Someone",
        quiet: bool = False,
        **extra,
    ) -> Message:
        """A new message arrives. `quiet`: while we are offline, so no event."""
        messages = self.messages.setdefault(chat_id, [])
        message = Message(
            id=messages[-1].id + 1 if messages else 1,
            chat_id=chat_id,
            date=datetime.now().astimezone(),
            text=text,
            sender_id=sender_id,
            sender=sender,
            outgoing=sender_id == sample.ME,
            **extra,
        )
        messages.append(message)
        chat = self.chat_map.get(chat_id)
        if chat:
            unread = chat.unread + (not message.outgoing)
            self.chat_map[chat_id] = replace(chat, last=message, unread=unread)
        if not quiet:
            self.emit(MessageAdded(message))
        return message

    async def _talk(self) -> None:
        turn = 0
        while True:
            await asyncio.sleep(self.chatter / 2)
            chat_id, sender_id, sender, text = _CHATTER[turn % len(_CHATTER)]
            self.emit(Typing(chat_id, sender_id, "typing", sender))
            await asyncio.sleep(self.chatter / 2)
            self.receive(chat_id, text, sender_id, sender)
            self._cheer()
            turn += 1

    def _cheer(self) -> None:
        """Someone likes our last message in the group."""
        ours = [m for m in self.messages[sample.GROUP] if m.outgoing]
        if ours and not ours[-1].reactions:
            given = sample.reacted(("🔥", 1, False))
            self.set_reactions(ours[-1], given)
            self.emit(ReactionsChanged(sample.GROUP, ours[-1].id, given))

    async def log_out(self) -> None:
        await self._step("log_out")
        self.signed_in = False
        self.set_link(Link.OFFLINE)

    async def close(self) -> None:
        self.closed = True
        self.link = Link.OFFLINE
        if self._talking:
            self._talking.cancel()
            self._talking = None
