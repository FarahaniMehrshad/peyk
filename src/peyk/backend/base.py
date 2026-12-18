"""What the UI needs from a Telegram connection."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from enum import Enum, auto
from typing import Any, BinaryIO, Protocol

from peyk.models import (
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
    Media,
    MemberPermissions,
    Message,
    Profile,
    Reaction,
    ReactionMenu,
    Span,
    StickerPack,
    User,
    VoiceNote,
)
from peyk.text.telegram_links import ChatLink


class AuthStep(Enum):
    PHONE = auto()
    CODE = auto()
    PASSWORD = auto()
    READY = auto()


class Link(Enum):
    CONNECTING = "connecting"
    ONLINE = "online"
    OFFLINE = "offline"


class ErrorKind(Enum):
    NETWORK = auto()
    FLOOD = auto()
    PHONE = auto()
    CODE = auto()
    CODE_EXPIRED = auto()
    PASSWORD = auto()
    API_KEYS = auto()
    SESSION = auto()
    ACCOUNT = auto()
    REFUSED = auto()  # Telegram does not allow it
    DISK = auto()
    OTHER = auto()


class BackendError(Exception):
    """Something went wrong; `message` is ready to show to the user."""

    def __init__(self, kind: ErrorKind, message: str, retry_after: int = 0) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.retry_after = retry_after


@dataclass(frozen=True, slots=True)
class CodeSent:
    where: str  # "in your Telegram app", "by SMS", ...
    length: int = 0  # 0 if unknown
    can_resend: bool = False


# -- live updates


@dataclass(frozen=True, slots=True)
class MessageAdded:
    message: Message
    chat: Chat | None = None  # set when the chat may be new to us


@dataclass(frozen=True, slots=True)
class MessageChanged:
    message: Message


@dataclass(frozen=True, slots=True)
class MessagesRemoved:
    chat_id: int | None  # None: some private chat or basic group
    ids: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class ReactionsChanged:
    chat_id: int
    message_id: int
    reactions: tuple[Reaction, ...]
    shared: bool = False  # as in Message.reactions_shared


@dataclass(frozen=True, slots=True)
class Typing:
    """Someone is typing, or whatever `what` says. Empty: no longer."""

    chat_id: int
    user_id: int
    what: str = "typing"
    name: str = ""  # if known


@dataclass(frozen=True, slots=True)
class InboxRead:
    chat_id: int
    up_to: int
    unread: int | None = None  # what is still unread, if known


@dataclass(frozen=True, slots=True)
class OutboxRead:
    chat_id: int
    up_to: int


@dataclass(frozen=True, slots=True)
class ChatFlags:
    """Fields that are not None have changed."""

    chat_id: int
    muted_until: float | None = None
    marked_unread: bool | None = None
    archived: bool | None = None


@dataclass(frozen=True, slots=True)
class PinsChanged:
    """Of chats in the list."""


@dataclass(frozen=True, slots=True)
class MessagesPinned:
    chat_id: int
    ids: tuple[int, ...]
    pinned: bool  # False: unpinned


@dataclass(frozen=True, slots=True)
class FoldersChanged:
    pass


Event = (
    MessageAdded
    | MessageChanged
    | MessagesRemoved
    | ReactionsChanged
    | Typing
    | InboxRead
    | OutboxRead
    | ChatFlags
    | PinsChanged
    | MessagesPinned
    | FoldersChanged
)

LinkListener = Callable[[Link], None]
Unsubscribe = Callable[[], None]
EventListener = Callable[[Event], None]
Progress = Callable[[int, int], None]  # bytes so far, bytes in all (0 if unknown)


class Backend(Protocol):
    link: Link

    def on_link(self, listener: LinkListener) -> Unsubscribe: ...

    def on_event(self, listener: EventListener) -> Unsubscribe: ...

    async def connect(self) -> AuthStep: ...

    async def send_code(self, phone: str) -> CodeSent: ...

    async def resend_code(self) -> CodeSent: ...

    async def submit_code(self, code: str) -> AuthStep: ...

    async def password_hint(self) -> str: ...

    async def submit_password(self, password: str) -> AuthStep: ...

    async def me(self) -> User: ...

    def chats(self, limit: int | None = None) -> AsyncIterator[list[Chat]]:
        """Batches, most recent first. Pinned chats come first."""
        ...

    async def folders(self) -> list[Folder]: ...

    async def history(
        self, chat_id: int, before: int = 0, after: int = 0, limit: int = 50
    ) -> list[Message]:
        """The newest messages, or those next to a message id. Oldest first.

        Fewer than `limit` means there are no more in that direction.
        """
        ...

    async def around(self, chat_id: int, message_id: int, limit: int = 50) -> list[Message]:
        """Messages on both sides of one, oldest first."""
        ...

    async def mark_read(self, chat_id: int, up_to: int, mentions: bool = False) -> None:
        """With `mentions`, also mark every mention in the chat as seen."""
        ...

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
        """Trying again with the same token never sends twice; then it may return None.

        With `uploaded`, from `upload`, the text is the caption. It may also be the
        Media of a sticker or GIF from `sticker_packs`, `stickers` or `saved_gifs`.

        With `comment_to`, leave a comment on that channel post; the returned message
        belongs to the linked discussion group.
        """
        ...

    async def discussion(self, chat_id: int, message_id: int) -> tuple[Chat, int]:
        """The linked discussion chat and the root message id of the comment thread."""
        ...

    async def upload(self, attachment: Attachment | VoiceNote, progress: Progress) -> Any: ...

    async def picture(self, chat_id: int, message_id: int, side: int) -> bytes | None:
        """The picture in a message, about `side` pixels or the largest there is."""
        ...

    async def profile(self, peer_id: int) -> Profile: ...

    async def profile_picture(self, peer_id: int, side: int) -> bytes | None:
        """The profile photo of a user, group or channel, about `side` pixels.

        None when the peer has no photo.
        """
        ...

    async def download(
        self, chat_id: int, message_id: int, sink: BinaryIO, progress: Progress
    ) -> None: ...

    async def sticker_packs(self) -> list[StickerPack]:
        """Recent and favourite stickers with their stickers, then installed sets without."""
        ...

    async def stickers(self, pack: str) -> tuple[Media, ...]: ...

    async def saved_gifs(self) -> tuple[Media, ...]: ...

    async def file_picture(self, file_id: int, side: int) -> bytes | None:
        """The picture of a sticker or GIF from the lists above."""
        ...

    async def animation(self, chat_id: int, message_id: int) -> bytes | None:
        """The whole file of a GIF or sticker in a message that moves (`animation.animated`)."""
        return None

    async def file_animation(self, file_id: int) -> bytes | None:
        """The same for a sticker or GIF from the lists above."""
        return None

    async def edit(
        self,
        chat_id: int,
        message_id: int,
        text: str,
        formatting: bool = True,
        *,
        mentions: tuple[Span, ...] | None = None,
    ) -> Message:
        """Keep old formatting. Explicit `mentions` replace the old named mentions."""
        ...

    async def delete(self, chat_id: int, ids: list[int], for_everyone: bool) -> None: ...

    async def reaction_menu(self, chat_id: int) -> ReactionMenu: ...

    async def react(
        self, chat_id: int, message_id: int, keys: tuple[str, ...]
    ) -> tuple[Reaction, ...]:
        """Make these our reactions to the message. Returns everyone's."""
        ...

    async def click_button(
        self, chat_id: int, message_id: int, row: int, col: int
    ) -> ButtonResult:
        """Press an inline keyboard button. `row` and `col` start at 0."""
        ...

    async def refresh_reactions(self, chat_id: int, ids: list[int]) -> None:
        """Ask for what may have changed; it arrives as events."""
        ...

    async def typing(self, chat_id: int) -> None:
        """Tell them that we are typing. It lasts for a few seconds."""
        ...

    async def forward(
        self, from_chat: int, message_id: int, to_chat: int, token: int, with_author: bool
    ) -> Message | None:
        """Like `send`: the same token never forwards twice; then it may return None."""
        ...

    async def pinned(self, chat_id: int) -> list[Message]:
        """The chat's pinned messages, newest first."""
        ...

    async def shared_media(
        self, chat_id: int, kind: str, before: int = 0, limit: int = 50
    ) -> list[Message]:
        """Shared media in this chat, newest first.

        `kind` is photos, videos, voice, music, files or links. `before` is the oldest id
        already shown; 0 starts at the newest. Fewer than `limit` means there are no more.
        """
        ...

    async def pin(
        self, chat_id: int, message_id: int, pinned: bool, silent: bool = False,
        only_me: bool = False,
    ) -> None:
        """`silent`: without telling the members. `only_me`: in a private chat."""
        ...

    async def mute(self, chat_id: int, until: float) -> None:
        """Until that Unix time; FOREVER, or 0 to unmute."""
        ...

    async def archive(self, chat_id: int, archived: bool) -> None: ...

    async def pin_chat(self, chat_id: int, pinned: bool) -> None: ...

    async def mark_unread(self, chat_id: int, unread: bool) -> None: ...

    async def leave(self, chat_id: int) -> None:
        """Leave a group or channel. The chat is gone from this account."""
        ...

    async def chat_settings(self, chat_id: int) -> ChatSettings:
        """The settings page of a group or channel."""
        ...

    async def set_chat_title(self, chat_id: int, title: str) -> None: ...

    async def set_chat_about(self, chat_id: int, about: str) -> None: ...

    async def set_chat_photo(self, chat_id: int, path: str) -> None:
        """Set the photo from a file. An empty path removes it."""
        ...

    async def set_username(self, chat_id: int, username: str) -> None:
        """A public link. Empty makes the chat private."""
        ...

    async def invite_links(self, chat_id: int) -> list[ChatInvite]: ...

    async def create_invite(
        self, chat_id: int, *, limit: int = 0, expires: int = 0, request: bool = False,
        title: str = "",
    ) -> ChatInvite: ...

    async def revoke_invite(self, chat_id: int, link: str) -> None: ...

    async def discussion_groups(self) -> list[Chat]: ...

    async def set_discussion(self, chat_id: int, group_id: int) -> None:
        """Link a channel to a group. 0 unlinks it."""
        ...

    async def set_signatures(self, chat_id: int, on: bool, profiles: bool) -> None: ...

    async def set_permissions(self, chat_id: int, permissions: MemberPermissions) -> None: ...

    async def set_slow_mode(self, chat_id: int, seconds: int) -> None: ...

    async def set_history_hidden(self, chat_id: int, hidden: bool) -> None: ...

    async def set_noforwards(self, chat_id: int, on: bool) -> None: ...

    async def set_join_request(self, chat_id: int, on: bool) -> None: ...

    async def set_chat_reactions(self, chat_id: int, reactions: str | None, limit: int) -> None: ...

    async def set_forum(self, chat_id: int, on: bool) -> None: ...

    async def set_ttl(self, chat_id: int, seconds: int) -> None: ...

    async def admins(self, chat_id: int) -> list[ChatAdmin]: ...

    async def set_admin(
        self, chat_id: int, user_id: int, rights: AdminRights | None, rank: str = "",
    ) -> None:
        """None dismisses the admin."""
        ...

    async def chat_members(
        self, chat_id: int, query: str, *, banned: bool = False,
    ) -> list[ChatMember]: ...

    async def add_chat_member(self, chat_id: int, username: str) -> None: ...

    async def set_member(
        self, chat_id: int, user_id: int, action: str,
        permissions: MemberPermissions | None = None,
    ) -> None:
        """`action` is kick, ban, unban or restrict."""
        ...

    async def join_requests(self, chat_id: int) -> list[JoinRequest]: ...

    async def answer_request(self, chat_id: int, user_id: int, approve: bool) -> None: ...

    async def answer_all_requests(self, chat_id: int, approve: bool) -> None: ...

    async def topics(self, chat_id: int) -> list[ChatTopic]: ...

    async def create_topic(self, chat_id: int, title: str) -> ChatTopic: ...

    async def set_topic(
        self, chat_id: int, topic_id: int, *, title: str = "", closed: bool | None = None,
        delete: bool = False,
    ) -> None: ...

    async def admin_log(self, chat_id: int, kind: str) -> list[AdminAction]:
        """`kind` is all, members, settings, invites or calls."""
        ...

    async def chat_stats(self, chat_id: int) -> ChatStats: ...

    async def delete_chat(self, chat_id: int) -> None:
        """Delete a group or channel. Only the owner can."""
        ...

    async def clear_chat(self, chat_id: int, up_to: int, for_everyone: bool) -> None:
        """Delete the conversation, not only its messages. A group or channel is left."""
        ...

    async def resolve_link(self, link: ChatLink) -> Chat:
        """Resolve a Telegram chat without joining it."""
        ...

    async def find_chats(self, query: str) -> list[Chat]:
        """Contacts and chats the user knows, whether or not they are in the list."""
        ...

    async def members(self, chat_id: int, query: str, *, for_mention: bool = False) -> list[User]:
        ...

    def search(
        self, query: str, chat_id: int | None = None, sender_id: int | None = None
    ) -> AsyncIterator[list[Found]]:
        """Batches, newest first."""
        ...

    async def log_out(self) -> None:
        """Revoke the session, then delete it. Keeps it if revoking fails."""
        ...

    async def close(self) -> None: ...
