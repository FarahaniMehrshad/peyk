"""Which chats are old enough to sweep away."""

from datetime import UTC, datetime

from peyk.models import Chat, Kind, Message
from peyk.sweep import quiet_chats, years_ago

NOW = datetime(2026, 12, 17, tzinfo=UTC)


def chat(chat_id: int, when: datetime | None, kind: Kind = Kind.USER) -> Chat:
    last = None if when is None else Message(1, chat_id, when, text="hi")
    return Chat(chat_id, f"chat {chat_id}", kind, last=last)


def test_a_year_ago_on_a_leap_day_is_the_28th():
    assert years_ago(datetime(2024, 2, 29, tzinfo=UTC), 1) == datetime(2023, 2, 28, tzinfo=UTC)


def test_only_chats_quieter_than_the_cutoff_are_taken():
    older = chat(1, datetime(2025, 12, 16, tzinfo=UTC))
    exactly = chat(2, datetime(2025, 12, 17, tzinfo=UTC))
    newer = chat(3, datetime(2026, 1, 1, tzinfo=UTC))
    empty = chat(4, None)
    saved = chat(5, datetime(2020, 1, 1, tzinfo=UTC), Kind.SAVED)
    found = quiet_chats([newer, saved, exactly, empty, older], 1, NOW)
    assert [c.id for c in found] == [1]


def test_two_years_keeps_a_chat_from_last_year():
    last_year = chat(1, datetime(2025, 6, 1, tzinfo=UTC))
    two_years = chat(2, datetime(2024, 6, 1, tzinfo=UTC))
    found = quiet_chats([last_year, two_years], 2, NOW)
    assert [c.id for c in found] == [2]
