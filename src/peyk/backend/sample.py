"""Made-up chats for --demo and tests."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta

from peyk.backend import sample_files
from peyk.models import (
    FOREVER,
    Button,
    Chat,
    Folder,
    Kind,
    Media,
    Message,
    Reaction,
    ReactionChoice,
    Reply,
    Span,
    StickerPack,
)
from peyk.text.format import emoji

ME = 1
SARA, BOT, GROUP, NEWS, LONG, HEBREW, MUTED, OLD = 10, 11, -20, -1_000_000_000_030, -21, 12, 13, 14
BIG = -1_000_000_000_040
DISCUSS = -1_000_000_000_031  # linked discussion group of NEWS
PHOTOS = -22
COMMENT_ROOTS: dict[int, int] = {}  # NEWS post id → root message id in DISCUSS
_REACTIONS = (
    ("❤", "Red Heart"), ("👍", "Thumbs Up"), ("🔥", "Fire"), ("😁", "Beaming Face"),
    ("🎉", "Party Popper"), ("👏", "Clapping Hands"), ("😢", "Crying Face"),
    ("🤔", "Thinking Face"), ("🙏", "Folded Hands"), ("👎", "Thumbs Down"), ("🥰", "Loving Face"),
    ("🤯", "Exploding Head"), ("😱", "Screaming Face"), ("🤬", "Cursing Face"),
    ("🤩", "Star-Struck"), ("💩", "Pile of Poo"), ("👌", "Ok Hand"), ("🕊", "Dove"),
    ("🤡", "Clown Face"), ("🥱", "Yawning Face"), ("🥴", "Woozy Face"), ("😍", "Heart Eyes"),
    ("🐳", "Whale"), ("❤\u200d🔥", "Heart on Fire"), ("🌚", "New Moon"), ("🌭", "Hot Dog"),
    ("💯", "Hundred Points"), ("🤣", "Rolling on the Floor"), ("⚡", "High Voltage"),
    ("🍌", "Banana"), ("🏆", "Trophy"), ("💔", "Broken Heart"), ("🤨", "Raised Eyebrow"),
    ("😐", "Neutral Face"), ("🍓", "Strawberry"), ("🍾", "Champagne"), ("💋", "Kiss Mark"),
    ("😈", "Smiling Devil"), ("😴", "Sleeping Face"), ("😭", "Loudly Crying"),
    ("🤓", "Nerd Face"), ("👻", "Ghost"), ("👨\u200d💻", "Technologist"), ("👀", "Eyes"),
    ("🎃", "Pumpkin"), ("🙈", "See-No-Evil"), ("😇", "Halo"), ("🤝", "Handshake"),
    ("✍", "Writing Hand"), ("🤗", "Hugging Face"), ("☃", "Snowman"), ("💅", "Nail Polish"),
    ("🗿", "Moai"), ("🆒", "Cool"), ("🦄", "Unicorn"), ("💊", "Pill"),
    ("🤷\u200d♂", "Man Shrugging"), ("😡", "Pouting Face"),
)  # fmt: skip
REACTIONS = tuple(ReactionChoice(key, emoji(key), name) for key, name in _REACTIONS)


def reacted(*given: tuple[str, int, bool]) -> tuple[Reaction, ...]:
    return tuple(Reaction(key, emoji(key), count, mine) for key, count, mine in given)


def _sticker(media_id: int, emoji_: str) -> Media:
    return Media("sticker", f"Sticker {emoji(emoji_)}", media_id, "", "image/webp", 20_000, True,
                 512, 512)  # fmt: skip


def _moving(media_id: int, emoji_: str, mime: str) -> Media:
    """A sticker that moves: TGS (Lottie) or WebM."""
    return Media("sticker", f"Sticker {emoji(emoji_)}", media_id, "", mime, 30_000, True, 512,
                 512)  # fmt: skip


def _gif(media_id: int, width: int, height: int) -> Media:
    media = Media("gif", "GIF", media_id, "", "video/mp4", 400_000, True, width, height)
    return replace(media, preview=sample_files.tiny(media))


_FACES = "😀😂😍😎😴😡🤔😭😇🤩😱🥳"
_HEARTS = "❤💖💙💚💛💜⭐🌟"
_CATS = "😺😸😹😻😼😽🙀😿😾🐱"
FACES = tuple(_sticker(7000 + i, e) for i, e in enumerate(_FACES))
HEARTS = tuple(_sticker(7100 + i, e) for i, e in enumerate(_HEARTS))
CATS = tuple(_sticker(7200 + i, e) for i, e in enumerate(_CATS))
MOVING = (
    _moving(7300, "💓", "application/x-tgsticker"), _moving(7301, "💗", "application/x-tgsticker"),
    _moving(7310, "⭐", "video/webm"), _moving(7311, "🌟", "video/webm"),
)  # fmt: skip
STICKER_PACKS = (
    StickerPack("recent", "Recent", 4, (FACES[3], HEARTS[0], CATS[1], FACES[0])),
    StickerPack("faved", "Favourites", 2, (CATS[3], FACES[5])),
    StickerPack("set:1", "Sunny faces", len(FACES), FACES),
    StickerPack("set:2", "Hearts and stars", len(HEARTS), HEARTS),
    StickerPack("set:3", "گربه‌ها Cats", len(CATS), CATS),
    StickerPack("set:4", "Moving", len(MOVING), MOVING),
)
GIFS = tuple(
    _gif(8000 + i, w, h)
    for i, (w, h) in enumerate([(320, 180), (300, 300), (480, 270), (240, 320), (400, 225),
                                (360, 360), (320, 240)])
)  # fmt: skip

_LOCKED = "This chat does not allow saving files."


class _Writer:
    """Builds one chat's messages, a few minutes apart, ending near `end`."""

    def __init__(self, chat_id: int, end: datetime, step: timedelta, first_id: int = 100) -> None:
        self.chat_id = chat_id
        self.end = end
        self.step = step
        self.next_id = first_id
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


def _voice(media_id: int, seconds: int) -> Media:
    """Its sound is made when asked for; `size` gives its length."""
    size = seconds * sample_files.VOICE_BYTES
    return Media("voice", f"Voice message 0:{seconds:02}", media_id, "", "audio/ogg", size)


def _photo(media_id: int, width: int, height: int, **extra) -> Media:
    media = Media("photo", f"Photo {width}x{height}", media_id, "", "image/jpeg", 90_000,
                  True, width, height, **extra)  # fmt: skip
    return replace(media, preview=sample_files.tiny(media))


def build(now: datetime | None = None) -> tuple[list[Chat], dict[int, list[Message]], list[Folder]]:
    now = (now or datetime.now()).astimezone()
    me, sara, reza, ali, mina = (
        (ME, "You"), (SARA, "سارا محمدی"), (50, "Reza"), (51, "علی"), (52, "Mina K."),
    )  # fmt: skip
    minute = timedelta(minutes=1)

    w = _Writer(SARA, now - 3 * minute, 2 * minute)
    w.say(sara, "سلام! خوبی؟")
    w.say(me, "سلام سارا، ممنون. تو چطوری؟")
    w.say(sara, "خوبم. می\u200cخواهم فردا کتاب\u200cها را بیاورم، ساعت ۱۲:۳۰ خوب است؟")
    question = w.messages[-1]
    w.say(me, "عالیه 👍🏽 لطفا کتاب Python را هم بیاور (نسخهٔ 2026).",
          reply=Reply(question.id, sara[1], question.text))  # fmt: skip
    w.say(sara, "", media=_photo(1, 1280, 960), reactions=reacted(("❤", 1, True)))
    link = "این را ببین: https://example.com/books و @mina هم می\u200cآید"
    w.say(sara, link, spans=(_span(link, "https://example.com/books", "link"),
                             _span(link, "@mina", "mention")))  # fmt: skip
    w.say(me, "مرسی! فردا می\u200cبینمت ❤️")
    w.say(sara, "باشه، خداحافظ")
    sara_messages = w.finish()

    w = _Writer(GROUP, now - minute, 3 * minute)
    w.say(reza, "created the group", service=True)
    w.say(reza, "Hey everyone, the build is green again.",
          reactions=reacted(("🎉", 3, False), ("👍", 2, True), ("❤\u200d🔥", 1, False)))
    code = "Run this first:\nuv sync\nuv run pytest"
    w.say(reza, code, spans=(_span(code, "uv sync\nuv run pytest", "pre"),))
    styled = "This is bold, italic, struck, code and a secret."
    w.say(mina, styled, spans=(
        _span(styled, "bold", "bold"), _span(styled, "italic", "italic"),
        _span(styled, "struck", "strike"), _span(styled, "code", "code"),
        _span(styled, "a secret", "spoiler"),
    ), edited=True)  # fmt: skip
    w.say(ali, "سلام بچه\u200cها، جلسهٔ امروز ساعت ۱۷ است. لطفا همه باشید!",
          reactions=reacted(("👌", 2, False)))
    w.say(me, "I'll be there.")
    w.say(me, "Can someone share the notes?")
    w.say(mina, "Sure", reply=Reply(w.messages[-1].id, "You", "Can someone share the notes?"))
    w.say(mina, "", media=Media("document", "File notes-2026.txt (2.4 KB)", 2, "notes-2026.txt",
                                "text/plain", 2400))  # fmt: skip
    w.say(reza, "Release plan", forwarded="Peyk News")
    w.say(ali, "joined", service=True)
    w.say(ali, "دیر رسیدم، ببخشید 🙏")
    group_messages = w.finish()

    w = _Writer(NEWS, now - 40 * minute, 60 * minute)
    news = (0, "Peyk News")
    for i in range(1, 26):
        count = None if i < 23 else (0 if i == 23 else i - 20)
        w.say(
            news,
            f"Update {i}: the terminal is a fine place to read.",
            reactions=reacted(("👍", 1200 + i, False), ("🔥", 48, i == 25), ("🤔", 7, False)),
            comments=count,
        )
    w.say(
        news,
        "نسخهٔ تازه منتشر شد. جزئیات بیشتر به\u200cزودی اعلام می\u200cشود.",
        comments=2,
    )
    news_messages = w.finish()

    w = _Writer(DISCUSS, now - 40 * minute, 20 * minute, first_id=10_100)
    board = (DISCUSS, "Peyk News Comments")
    # Channel Writer starts at 100: Updates 1..25 → ids 100..124, Persian post → 125.
    comment_roots: dict[int, int] = {}
    for post_id, text, n in (
        (122, "Update 23: the terminal is a fine place to read.", 0),
        (123, "Update 24: the terminal is a fine place to read.", 4),
        (124, "Update 25: the terminal is a fine place to read.", 5),
        (125, "نسخهٔ تازه منتشر شد. جزئیات بیشتر به\u200cزودی اعلام می\u200cشود.", 2),
    ):
        root = w.say(board, text, forwarded="Peyk News")
        comment_roots[post_id] = root.id
        for j in range(n):
            who = (reza, mina, ali)[j % 3]
            w.say(who, f"Comment {j + 1} on post {post_id}.", reply=Reply(root.id, "Peyk News", text))
    discuss_messages = w.finish()
    COMMENT_ROOTS.clear()
    COMMENT_ROOTS.update(comment_roots)

    w = _Writer(LONG, now - 5 * 60 * minute, 7 * minute)
    for i in range(1, 321):
        who = (reza, mina, ali, me)[i * 7 % 4]
        if i % 5 == 0:
            text = f"پیام شمارهٔ {i}: این یک متن نسبتا طولانی است که باید در چند سطر شکسته شود " * 2
        else:
            text = f"Message {i}. " + "Some filler text to wrap around. " * (i % 4)
        w.say(who, text.strip())
    long_messages = w.finish()

    w = _Writer(BIG, now - 26 * 60 * minute, 4 * minute)
    for i in range(1, 181):
        w.say((reza, mina)[i % 2], f"Channel-style group message {i}")
    big_messages = w.finish()

    w = _Writer(PHOTOS, now - 30 * 60 * minute, 5 * minute)
    park = (PHOTOS, "Photo Club")
    w.say(mina, "", media=_gif(30, 320, 180))
    w.say(ali, "", media=_moving(31, "💓", "application/x-tgsticker"))
    w.say(reza, "Pictures from the weekend:")
    w.say(reza, "", media=_photo(21, 1600, 900))
    w.say(mina, "یک عکس بلند از کوه", media=_photo(22, 720, 1280))
    w.say(mina, "", media=_photo(23, 1000, 1000, spoiler=True))
    w.say(ali, "", media=Media("sticker", "Sticker 😀", 24, "sticker.webp", "image/webp", 20_000,
                               True, 512, 512))  # fmt: skip
    w.say(ali, "", media=Media("video", "Video 0:12", 25, "", "video/mp4", 3_000_000,
                               True, 1280, 720))  # fmt: skip
    w.say(reza, "Run me!", media=Media("document", "File setup.exe (12 KB)", 26, "setup.exe",
                                       "application/octet-stream", 12_000))  # fmt: skip
    w.say(reza, "", media=Media("photo", "Photo 800x600", 27, "", "image/jpeg", 90_000, True,
                                800, 600, locked=_LOCKED))  # fmt: skip
    w.say(mina, "", media=_voice(28, 6))
    w.say(ali, "", media=Media("audio", "Audio Reza - Weekend 3:21", 29, "weekend.mp3",
                               "audio/mpeg", 3_200_000))  # fmt: skip
    links = "Two links: https://example.com/a and the docs"
    hidden = _span(links, "the docs", "link", "https://example.org/docs")
    w.say(park, links, spans=(_span(links, "https://example.com/a", "link"), hidden))
    photo_messages = w.finish()

    w = _Writer(BOT, now - timedelta(hours=8), minute)
    w.say(
        (BOT, "Weather Bot"),
        "Sunny, 24 °C ☀️",
        buttons=(
            (Button("Today", "callback"), Button("Week", "callback")),
            (
                Button("Site", "url", "https://example.com/weather"),
                Button("Share", "switch_inline", "weather"),
            ),
        ),
    )
    bot_messages = w.finish()

    def small(chat_id: int, name: str, age: timedelta, *texts: str) -> list[Message]:
        writer = _Writer(chat_id, now - age, minute)
        for text in texts:
            writer.say((chat_id, name), text)
        return writer.finish()

    histories = {
        SARA: sara_messages,
        GROUP: group_messages,
        NEWS: news_messages,
        DISCUSS: discuss_messages,
        LONG: long_messages,
        BIG: big_messages,
        HEBREW: small(HEBREW, "דנה", timedelta(hours=3), "שלום! מה שלומך? (test)"),
        BOT: bot_messages,
        PHOTOS: photo_messages,
        MUTED: small(MUTED, "Noisy Nick", timedelta(days=2), "hello?", "anyone?", "HELLO"),
        OLD: small(OLD, "Old Friend", timedelta(days=400), "Long time no see"),
        ME: small(ME, "You", timedelta(days=1), "Remember: buy milk"),
    }

    def chat(chat_id: int, title: str, kind: Kind, unread: int = 0, **extra) -> Chat:
        messages = histories[chat_id]
        seen = messages[-1 - unread].id if unread < len(messages) else 0
        return Chat(id=chat_id, title=title, kind=kind, last=messages[-1], unread=unread,
                    read_inbox=seen, read_outbox=messages[-1].id, **extra)  # fmt: skip

    chats = [
        chat(SARA, "سارا محمدی", Kind.USER, unread=1, pin=1, contact=True),
        chat(GROUP, "Peyk Developers", Kind.GROUP, unread=3, mentions=1),
        chat(NEWS, "Peyk News", Kind.CHANNEL, unread=12, can_write=False),
        chat(HEBREW, "דנה", Kind.USER, contact=True),
        chat(LONG, "گروه بزرگ با یک نام بسیار طولانی که جا نمی\u200cشود", Kind.GROUP),
        chat(BOT, "Weather Bot", Kind.BOT),
        chat(ME, "Saved Messages", Kind.SAVED),
        chat(BIG, "Big Supergroup", Kind.GROUP, unread=30),
        chat(PHOTOS, "Photo Club", Kind.GROUP),
        chat(MUTED, "Noisy Nick", Kind.USER, unread=3, muted_until=FOREVER),
        chat(OLD, "Old Friend", Kind.USER, archived=True, contact=True),
    ]
    folders = [
        Folder(2, "Personal", contacts=True, non_contacts=True, exclude_archived=True),
        Folder(3, "گروه\u200cها", groups=True),
        Folder(4, "Unread", contacts=True, non_contacts=True, groups=True, channels=True,
               bots=True, exclude_read=True, exclude_muted=True),
        Folder(5, "Empty"),
    ]  # fmt: skip
    return chats, histories, folders
