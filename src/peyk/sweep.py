"""Chats that have been quiet long enough to sweep away."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime

from peyk.models import Chat, Kind


def years_ago(now: datetime, years: int) -> datetime:
    """The same moment `years` earlier. A 29 February lands on the 28th."""
    try:
        return now.replace(year=now.year - years)
    except ValueError:
        return now.replace(year=now.year - years, day=28)


def quiet_chats(chats: Iterable[Chat], years: int, now: datetime) -> list[Chat]:
    """Chats whose last message is more than `years` old. Oldest first.

    Saved Messages stays: it is a notebook, not a conversation that went quiet.
    """
    cutoff = years_ago(now, years)
    found = [
        chat
        for chat in chats
        if chat.kind is not Kind.SAVED and chat.last is not None and chat.last.date < cutoff
    ]
    return sorted(found, key=lambda chat: chat.last.date if chat.last else cutoff)
