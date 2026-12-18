"""Invite links, topics, the admin log and statistics."""

from __future__ import annotations

import time
from datetime import UTC, datetime

from peyk.backend.base import Backend, BackendError
from peyk.models import GENERAL_TOPIC_ID, ChatInvite, ChatTopic
from peyk.platform import clipboard
from peyk.ui.screens.confirm import Answer, ChoiceScreen, ConfirmScreen
from peyk.ui.screens.settings import LineScreen, TextPrompt
from peyk.ui.widgets.strips import TextOptions

_FILTERS = (
    Answer("a", "all", "all"),
    Answer("m", "members", "members"),
    Answer("s", "settings", "settings"),
    Answer("i", "invites", "invites"),
    Answer("c", "calls", "calls"),
)


def _invite_line(invite: ChatInvite) -> str:
    bits = [invite.link]
    if invite.primary:
        bits.append("primary")
    if invite.title:
        bits.append(invite.title)
    if invite.request:
        bits.append("approval")
    if invite.limit:
        bits.append(f"{invite.uses}/{invite.limit}")
    if invite.expires:
        expiry = datetime.fromtimestamp(invite.expires, UTC)
        bits.append(f"expires {expiry:%Y-%m-%d %H:%M} UTC")
    return "  ".join(bits)


class InvitesScreen(LineScreen):
    def __init__(
        self,
        backend: Backend,
        chat_id: int,
        options: TextOptions,
        keys: dict[str, str],
        *,
        basic: bool,
    ) -> None:
        super().__init__("Invite links", options, keys)
        self._backend = backend
        self._chat_id = chat_id
        self._invites: list[ChatInvite] = []
        self._basic = basic

    def _hint(self) -> str:
        return super()._hint() + "  n new link"

    async def reload(self) -> None:
        try:
            self._invites = await self._backend.invite_links(self._chat_id)
        except BackendError as error:
            self._note(error.message)
            return
        await self.fill([_invite_line(invite) for invite in self._invites])

    def _act(self, key: str, action: str | None) -> bool:
        if key == "n":
            if self._basic:
                if self._invites:
                    self.app.push_screen(
                        ConfirmScreen("Replace the current invite link?", "replace"),
                        lambda yes: self.run_worker(self._create()) if yes else None,
                    )
                else:
                    self.run_worker(self._create())
                return True
            answers = [
                Answer("u", "unlimited uses", "plain"),
                Answer("l", "limit uses", "limit"),
                Answer("a", "ask to join", "request"),
            ]
            self.app.push_screen(ChoiceScreen("New invite link", answers, stacked=True), self._new)
            return True
        if key != "enter" or not self._invites:
            return False
        invite = self._invites[self._index]
        self.app.push_screen(
            ChoiceScreen(
                invite.link,
                [Answer("y", "copy link", "copy"), Answer("r", "revoke", "revoke")],
                stacked=True,
            ),
            lambda value: self._invite_action(invite, value),
        )
        return True

    def _new(self, value: str | None) -> None:
        if value == "limit":
            self.app.push_screen(TextPrompt("Maximum uses", "", self._options), self._uses)
        elif value is not None:
            self._ask_expiry(0, request=value == "request")

    def _uses(self, text: str | None) -> None:
        if text is None:
            return
        try:
            limit = int(text)
            if not 0 < limit < 2**31:
                raise ValueError
        except ValueError:
            self._note("Not changed. Enter a positive whole number of uses.")
            return
        self._ask_expiry(limit)

    def _ask_expiry(self, limit: int, *, request: bool = False) -> None:
        self.app.push_screen(
            TextPrompt("Expires in hours (blank for no expiry)", "", self._options),
            lambda text: self._expiry(text, limit, request),
        )

    def _expiry(self, text: str | None, limit: int, request: bool) -> None:
        if text is None:
            return
        try:
            hours = int(text) if text.strip() else 0
            expires = int(time.time()) + hours * 3600 if hours else 0
            if hours < 0 or expires >= 2**31:
                raise ValueError
        except ValueError:
            self._note("Not changed. Enter a valid number of hours.")
            return
        self.run_worker(self._create(limit=limit, expires=expires, request=request))

    async def _create(self, *, limit: int = 0, expires: int = 0, request: bool = False) -> None:
        try:
            await self._backend.create_invite(
                self._chat_id,
                limit=limit,
                expires=expires,
                request=request,
            )
        except BackendError as error:
            self._note(f"Not changed. {error.message}")
            return
        self._changed = True
        self._note("Invite links")
        await self.reload()

    def _invite_action(self, invite: ChatInvite, value: str | None) -> None:
        if value == "copy":
            self._note("Copied link." if clipboard.copy(invite.link) else "Clipboard unavailable.")
        elif value == "revoke":
            self.app.push_screen(
                ConfirmScreen(f"Revoke {invite.link}?", "revoke"),
                lambda yes: self._revoke(invite, yes),
            )

    def _revoke(self, invite: ChatInvite, yes: bool | None) -> None:
        if yes:
            self.run_worker(self._drop(invite.link))

    async def _drop(self, link: str) -> None:
        try:
            await self._backend.revoke_invite(self._chat_id, link)
        except BackendError as error:
            self._note(f"Not changed. {error.message}")
            return
        self._changed = True
        self._note("Invite links")
        await self.reload()


class TopicsScreen(LineScreen):
    def __init__(
        self, backend: Backend, chat_id: int, options: TextOptions, keys: dict[str, str]
    ) -> None:
        super().__init__("Topics", options, keys)
        self._backend = backend
        self._chat_id = chat_id
        self._topics: list[ChatTopic] = []

    def _hint(self) -> str:
        return super()._hint() + "  n new topic"

    async def reload(self) -> None:
        try:
            self._topics = await self._backend.topics(self._chat_id)
        except BackendError as error:
            self._note(error.message)
            return
        lines = [f"{topic.title}  {'closed' if topic.closed else 'open'}" for topic in self._topics]
        await self.fill(lines)

    def _act(self, key: str, action: str | None) -> bool:
        if key == "n":
            self.app.push_screen(TextPrompt("Topic name", "", self._options), self._create)
            return True
        if key != "enter" or not self._topics:
            return False
        topic = self._topics[self._index]
        close = "reopen" if topic.closed else "close"
        answers = [
            Answer("r", "rename", "rename"),
            Answer("c", close, "close"),
        ]
        if topic.id != GENERAL_TOPIC_ID:
            answers.append(Answer("d", "delete", "delete"))
        self.app.push_screen(
            ChoiceScreen(topic.title, answers, stacked=True),
            lambda value: self._chosen(topic, value),
        )
        return True

    def _create(self, title: str | None) -> None:
        if title and title.strip():
            self.run_worker(self._add(title.strip()))

    async def _add(self, title: str) -> None:
        try:
            await self._backend.create_topic(self._chat_id, title)
        except BackendError as error:
            self._note(f"Not changed. {error.message}")
            return
        self._changed = True
        await self.reload()

    def _chosen(self, topic: ChatTopic, value: str | None) -> None:
        if value is None:
            return
        if value == "rename":
            self.app.push_screen(
                TextPrompt("Topic name", topic.title, self._options),
                lambda title: self._rename(topic, title),
            )
            return
        if value == "delete":
            self.app.push_screen(
                ConfirmScreen(f"Delete {topic.title}?", "delete"),
                lambda yes: self.run_worker(self._save(topic, delete=True)) if yes else None,
            )
            return
        self.run_worker(self._save(topic, closed=not topic.closed))

    def _rename(self, topic: ChatTopic, title: str | None) -> None:
        if title and title.strip():
            self.run_worker(self._save(topic, title=title.strip()))

    async def _save(
        self, topic: ChatTopic, *, title: str = "", closed: bool | None = None, delete: bool = False
    ) -> None:
        try:
            await self._backend.set_topic(
                self._chat_id,
                topic.id,
                title=title,
                closed=closed,
                delete=delete,
            )
        except BackendError as error:
            self._note(f"Not changed. {error.message}")
            return
        self._changed = True
        await self.reload()


class LogScreen(LineScreen):
    def __init__(
        self, backend: Backend, chat_id: int, options: TextOptions, keys: dict[str, str]
    ) -> None:
        super().__init__("Recent actions", options, keys)
        self._backend = backend
        self._chat_id = chat_id
        self._kind = "all"

    def _hint(self) -> str:
        return super()._hint() + "  f filter"

    async def reload(self) -> None:
        try:
            actions = await self._backend.admin_log(self._chat_id, self._kind)
        except BackendError as error:
            self._note(error.message)
            return
        self.query_one("#line-head").update(f"Filter: {self._kind}")
        lines = [f"{item.when}  {item.text}".strip() for item in actions]
        await self.fill(lines)

    def _act(self, key: str, action: str | None) -> bool:
        if key != "f":
            return False
        self.app.push_screen(
            ChoiceScreen("Recent actions", list(_FILTERS), stacked=True),
            self._filter,
        )
        return True

    def _filter(self, value: str | None) -> None:
        if value:
            self._kind = value
            self.run_worker(self.reload())


class StatsScreen(LineScreen):
    def __init__(
        self, backend: Backend, chat_id: int, options: TextOptions, keys: dict[str, str]
    ) -> None:
        super().__init__("Statistics", options, keys)
        self._backend = backend
        self._chat_id = chat_id

    async def reload(self) -> None:
        try:
            stats = await self._backend.chat_stats(self._chat_id)
        except BackendError as error:
            self._note(error.message)
            return
        await self.fill(list(stats.lines))
