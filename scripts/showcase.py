"""English stand-in chats for the README pictures. Not used by peyk --demo or the tests."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path

from peyk.backend import sample_files
from peyk.backend.fake import FakeBackend
from peyk.backend.sample import CATS, FACES, GIFS, HEARTS, MOVING, reacted
from peyk.models import (
    FOREVER,
    Button,
    Chat,
    Folder,
    Kind,
    Media,
    Message,
    Reply,
    Span,
    StickerPack,
    User,
)

ME = 1
SARA, BOT, GROUP = 10, 11, -20
NEWS = -1_000_000_000_030
LONG, DANA, MUTED, OLD = -21, 12, 13, 14
BIG = -1_000_000_000_040
PHOTOS = -22

PACKS = (
    StickerPack("recent", "Recent", 4, (FACES[3], HEARTS[0], CATS[1], FACES[0])),
    StickerPack("faved", "Favourites", 2, (CATS[3], FACES[5])),
    StickerPack("set:1", "Sunny faces", len(FACES), FACES),
    StickerPack("set:2", "Hearts and stars", len(HEARTS), HEARTS),
    StickerPack("set:3", "Cats", len(CATS), CATS),
    StickerPack("set:4", "Moving", len(MOVING), MOVING),
)
# A short GIF, so it sits above the photo instead of filling the window.
GIF = replace(
    Media("gif", "GIF", 30, "", "video/mp4", 400_000, True, 320, 140),
    preview=sample_files.tiny(Media("gif", "GIF", 30, "", "video/mp4", 400_000, True, 320, 140)),
)
PHOTO = 21
STICKER = FACES[0].id
VOICE = 28


class _Writer:
    def __init__(self, chat_id: int, end: datetime, step: timedelta) -> None:
        self.chat_id = chat_id
        self.end = end
        self.step = step
        self.next_id = 100
        self.messages: list[Message] = []

    def say(self, sender: tuple[int, str], text: str, **extra) -> Message:
        message = Message(
            id=self.next_id,
            chat_id=self.chat_id,
            date=self.end,
            text=text,
            sender_id=sender[0],
            sender=sender[1],
            outgoing=sender[0] == ME,
            **extra,
        )
        self.next_id += 1
        self.messages.append(message)
        return message

    def finish(self) -> list[Message]:
        total = len(self.messages)
        return [
            Message(**{**_fields(m), "date": self.end - self.step * (total - 1 - i)})
            for i, m in enumerate(self.messages)
        ]


def _fields(message: Message) -> dict:
    return {name: getattr(message, name) for name in Message.__dataclass_fields__}


def _span(text: str, part: str, kind: str, url: str = "") -> Span:
    start = text.index(part)
    return Span(start, start + len(part), kind, url)


def _photo(media_id: int, width: int, height: int, **extra) -> Media:
    media = Media(
        "photo", f"Photo {width}x{height}", media_id, "", "image/jpeg", 90_000, True, width, height,
        **extra,
    )  # fmt: skip
    return replace(media, preview=sample_files.tiny(media))


def _voice(media_id: int, seconds: int) -> Media:
    size = seconds * sample_files.VOICE_BYTES
    return Media("voice", f"Voice message 0:{seconds:02}", media_id, "", "audio/ogg", size)


@dataclass(frozen=True, slots=True)
class World:
    chats: list[Chat]
    messages: dict[int, list[Message]]
    folders: list[Folder]
    code_id: int
    voice_id: int


def build(now: datetime | None = None) -> World:
    now = (now or datetime.now()).astimezone()
    me, sara, reza, ali, mina = (
        (ME, "You"),
        (SARA, "Sara Mitchell"),
        (50, "Reza"),
        (51, "Ali"),
        (52, "Mina K."),
    )
    minute = timedelta(minutes=1)

    sara_box = _Writer(SARA, now - minute, 2 * minute)
    sara_box.say(sara, "Are you free tomorrow afternoon?")
    sara_box.say(me, "Yes. Any time after three works.")
    sara_box.say(sara, "I'll bring the books at half past three.")
    sara_messages = sara_box.finish()

    group = _Writer(GROUP, now - 2 * minute, 3 * minute)
    group.say(reza, "Reza created the group", service=True)
    code = "Run this first:\nuv sync\nuv run pytest"
    code_message = group.say(
        reza, code, spans=(_span(code, "uv sync\nuv run pytest", "pre"),)
    )
    styled = "This is bold, italic, struck, code and a secret."
    group.say(
        mina,
        styled,
        spans=(
            _span(styled, "bold", "bold"),
            _span(styled, "italic", "italic"),
            _span(styled, "struck", "strike"),
            _span(styled, "code", "code"),
            _span(styled, "a secret", "spoiler"),
        ),
        reactions=reacted(("🎉", 3, False), ("👍", 2, True)),
        edited=True,
    )
    asked = group.say(me, "Can someone share the notes?")
    group.say(mina, "Sure", reply=Reply(asked.id, "You", asked.text))
    group.say(
        mina,
        "",
        media=Media(
            "document", "File notes-2026.txt (2.4 KB)", 2, "notes-2026.txt", "text/plain", 2400
        ),
    )
    group.say(reza, "Release plan", forwarded="Peyk News")
    link = "See this: https://example.com/notes and @mina is coming"
    group.say(
        ali,
        link,
        spans=(_span(link, "https://example.com/notes", "link"), _span(link, "@mina", "mention")),
    )
    group.say(me, "I'll be there.", reactions=reacted(("❤", 1, True)))
    group.say(mina, "The notes are in the file.")
    group_messages = group.finish()

    news_box = _Writer(NEWS, now - 40 * minute, 60 * minute)
    news = (0, "Peyk News")
    for i in range(1, 13):
        news_box.say(news, f"Update {i}: the terminal is a fine place to read.")
    news_messages = news_box.finish()

    photos = _Writer(PHOTOS, now - timedelta(hours=5), 6 * minute)
    photos.say(mina, "", media=_photo(23, 900, 160, spoiler=True))
    voice = photos.say(mina, "", media=_voice(VOICE, 6))
    photos.say(ali, "", media=FACES[0])
    photos.say(reza, "", media=GIF)
    photos.say(reza, "The ridge at sunrise.", media=_photo(PHOTO, 1600, 900))
    photo_messages = photos.finish()

    bot = _Writer(BOT, now - timedelta(hours=8), minute)
    bot.say(
        (BOT, "Weather Bot"),
        "Sunny, 24°C",
        buttons=(
            (Button("Today", "callback"), Button("Week", "callback")),
            (Button("Site", "url", "https://example.com/weather"),),
        ),
    )
    bot_messages = bot.finish()

    def small(chat_id: int, name: str, age: timedelta, *texts: str) -> list[Message]:
        writer = _Writer(chat_id, now - age, minute)
        for text in texts:
            writer.say((chat_id, name), text)
        return writer.finish()

    big = _Writer(BIG, now - timedelta(hours=26), 4 * minute)
    for i in range(1, 31):
        big.say((reza, mina)[i % 2], f"Channel-style group message {i}")
    big_messages = big.finish()

    messages = {
        SARA: sara_messages,
        GROUP: group_messages,
        NEWS: news_messages,
        LONG: small(LONG, "Weekend plans", timedelta(hours=6), "Saturday, the park at ten?"),
        DANA: small(DANA, "Dana Levi", timedelta(hours=3), "See you Thursday."),
        BOT: bot_messages,
        PHOTOS: photo_messages,
        BIG: big_messages,
        MUTED: small(MUTED, "Noisy Nick", timedelta(days=2), "hello?", "anyone?", "HELLO"),
        OLD: small(OLD, "Old Friend", timedelta(days=400), "Long time no see"),
        ME: small(ME, "You", timedelta(days=1), "Remember: buy milk"),
    }

    def chat(chat_id: int, title: str, kind: Kind, unread: int = 0, **extra) -> Chat:
        history = messages[chat_id]
        seen = history[-1 - unread].id if unread < len(history) else 0
        return Chat(
            id=chat_id, title=title, kind=kind, last=history[-1], unread=unread,
            read_inbox=seen, read_outbox=history[-1].id, **extra,
        )  # fmt: skip

    chats = [
        chat(SARA, "Sara Mitchell", Kind.USER, unread=1, pin=1, contact=True),
        chat(GROUP, "Peyk Developers", Kind.GROUP, unread=3, mentions=1),
        chat(NEWS, "Peyk News", Kind.CHANNEL, unread=12, can_write=False),
        chat(DANA, "Dana Levi", Kind.USER, contact=True),
        chat(LONG, "Weekend plans for the whole team", Kind.GROUP),
        chat(BOT, "Weather Bot", Kind.BOT),
        chat(ME, "Saved Messages", Kind.SAVED),
        chat(BIG, "Big Supergroup", Kind.GROUP, unread=30),
        chat(PHOTOS, "Photo Club", Kind.GROUP),
        chat(MUTED, "Noisy Nick", Kind.USER, unread=3, muted_until=FOREVER),
        chat(OLD, "Old Friend", Kind.USER, archived=True, contact=True),
    ]
    folders = [
        Folder(2, "Personal", contacts=True, non_contacts=True, exclude_archived=True),
        Folder(3, "Groups", groups=True),
        Folder(
            4, "Unread", contacts=True, non_contacts=True, groups=True, channels=True,
            bots=True, exclude_read=True, exclude_muted=True,
        ),
    ]  # fmt: skip
    return World(chats, messages, folders, code_message.id, voice.id)


# Fluent Emoji 3D (MIT), used only for these pictures. The demo keeps its drawn stickers.
_STICKERS = Path(__file__).resolve().parent / "stickers"
# Photographs for the picture shot. Unsplash, used only here.
_SCENES = Path(__file__).resolve().parent / "photos"
_SCENE_FILES = {PHOTO: "ridge.jpg", GIF.id: "dusk.jpg"}


def scene_photo(media_id: int) -> bytes | None:
    name = _SCENE_FILES.get(media_id)
    if name is None:
        return None
    path = _SCENES / name
    return path.read_bytes() if path.is_file() else None


def sticker_art(media_id: int) -> bytes | None:
    path = _STICKERS / f"{media_id}.png"
    return path.read_bytes() if path.is_file() else None


class ShowcaseBackend(FakeBackend):
    """The in-memory backend, filled with the English world instead of the demo."""

    def __init__(self) -> None:
        super().__init__(signed_in=True, chatter=0.0, user=User(ME, "Alex", "alex"))
        world = build()
        self.messages = world.messages
        self.folder_list = world.folders
        self.chat_map = {c.id: c for c in world.chats}
        self.sticker_list = list(PACKS)
        self.gifs = GIFS
        self.pins = {GROUP: [world.code_id]}
        self.voice_id = world.voice_id

    async def picture(self, chat_id: int, message_id: int, side: int) -> bytes | None:
        message = self._find(chat_id, message_id)
        media = message.media if message else None
        art = scene_photo(media.id) if media else None
        if art is None and media and media.kind == "sticker":
            art = sticker_art(media.id)
        if art is not None:
            await self._step("picture", f"{chat_id}:{message_id}:{side}")
            return art
        return await super().picture(chat_id, message_id, side)

    async def file_picture(self, file_id: int, side: int) -> bytes | None:
        art = sticker_art(file_id)
        if art is not None:
            await self._step("file_picture", f"{file_id}:{side}")
            return art
        return await super().file_picture(file_id, side)
