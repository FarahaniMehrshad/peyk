"""Group and channel settings, in the order Telegram shows them."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace

from textual import events, on
from textual.app import ComposeResult
from textual.containers import Vertical, VerticalScroll
from textual.screen import ModalScreen

from peyk.backend.base import Backend, BackendError
from peyk.keys import hints
from peyk.models import Chat, ChatSettings, Kind
from peyk.ui.keymap import action_for, pressed
from peyk.ui.screens.confirm import Answer, ChoiceScreen, ConfirmScreen
from peyk.ui.screens.picker import FilePicker
from peyk.ui.widgets.bidi_label import BidiLabel
from peyk.ui.widgets.edit_box import EditBox
from peyk.ui.widgets.hints import Hints
from peyk.ui.widgets.strips import TextOptions

SLOW = (
    (0, "off"),
    (10, "10 seconds"),
    (30, "30 seconds"),
    (60, "1 minute"),
    (300, "5 minutes"),
    (900, "15 minutes"),
    (3600, "1 hour"),
)
TTL = ((0, "off"), (86400, "1 day"), (604800, "1 week"), (2592000, "1 month"))
PERMISSIONS = (
    ("send_text", "Send text"),
    ("send_photos", "Send photos"),
    ("send_videos", "Send videos"),
    ("send_files", "Send files"),
    ("send_music", "Send music"),
    ("send_voice", "Send voice"),
    ("send_round", "Send video messages"),
    ("send_stickers", "Send stickers"),
    ("send_gifs", "Send GIFs"),
    ("send_polls", "Send polls"),
    ("embed_links", "Embed links"),
    ("invite", "Add members"),
    ("pin", "Pin messages"),
    ("change_info", "Change chat info"),
)


@dataclass(frozen=True, slots=True)
class SettingsDone:
    deleted: bool = False
    title: str = ""
    username: str = ""
    photo_changed: bool = False


@dataclass(frozen=True, slots=True)
class _Row:
    key: str
    label: str
    value: str


def _on(value: bool) -> str:
    return "on" if value else "off"


def _slow(seconds: int) -> str:
    return next((label for span, label in SLOW if span == seconds), f"{seconds}s")


def _ttl(seconds: int) -> str:
    return next((label for span, label in TTL if span == seconds), f"{seconds}s")


def page_rows(settings: ChatSettings) -> list[_Row]:
    """The rows this chat is allowed to show."""
    rows = [
        _Row("name", "Name", settings.title),
        _Row("about", "Description", settings.about or "none"),
        _Row("photo", "Photo", "set" if settings.photo else "none"),
    ]
    full = not settings.basic
    if full:
        kind = f"public · t.me/{settings.username}" if settings.username else "private"
        rows.append(_Row("type", "Type", kind))
    rows.append(_Row("invites", "Invite links", settings.invite or "none"))
    if settings.kind is Kind.CHANNEL:
        linked = settings.linked_title or "none"
        rows.append(_Row("discussion", "Discussion", linked))
        rows.append(_Row("signatures", "Sign messages", _on(settings.signatures)))
        rows.append(_Row("profiles", "Author profiles", _on(settings.signature_profiles)))
    if settings.kind is Kind.GROUP and full:
        rows.append(_Row("permissions", "Permissions", "member rights"))
        rows.append(_Row("slow", "Slow mode", _slow(settings.slowmode)))
        history = "hidden" if settings.prehistory_hidden else "visible"
        rows.append(_Row("history", "History for new members", history))
    if full:
        rows.append(_Row("protect", "Protect content", _on(settings.noforwards)))
        rows.append(_Row("approve", "Approve new members", _on(settings.join_request)))
        limit = settings.reactions_limit
        reactions = settings.reactions + (f" · {limit} unique per message" if limit else "")
        rows.append(_Row("reactions", "Reactions", reactions))
    if settings.kind is Kind.GROUP and full:
        rows.append(_Row("topics", "Topics", _on(settings.forum)))
    noun = "Subscribers" if settings.kind is Kind.CHANNEL else "Members"
    rows.append(_Row("admins", "Administrators", str(settings.admins or 0)))
    rows.append(_Row("members", noun, str(settings.members or 0)))
    if full:
        rows.append(_Row("requests", "Join requests", str(settings.requests_pending)))
        rows.append(_Row("log", "Recent actions", ""))
        rows.append(_Row("ttl", "Auto-delete", _ttl(settings.ttl)))
        if settings.can_view_stats:
            rows.append(_Row("stats", "Statistics", ""))
    rows.append(_Row("delete", "Delete", "" if settings.can_delete else "owner only"))
    return rows


def _show_selection(page: VerticalScroll, index: int) -> None:
    for i, row in enumerate(page.query(".setting-row")):
        row.set_class(i == index, "selected")
        if i == index:
            row.scroll_visible(animate=False)


def _working(screen: ModalScreen) -> bool:
    return any(worker.node is screen and not worker.is_finished for worker in screen.workers)


class TextPrompt(ModalScreen[str | None]):
    """One line of text. Esc leaves it unchanged."""

    def __init__(self, question: str, initial: str, options: TextOptions) -> None:
        super().__init__()
        self._question = question
        self._initial = initial
        self._options = options

    def compose(self) -> ComposeResult:
        with Vertical(classes="frame small"), Vertical(classes="dialog"):
            yield BidiLabel(
                self._question, mode=self._options.mode, lam_alef=self._options.lam_alef
            )
            yield EditBox(self._options, "prompt", maps=False)
            yield Hints("Enter: save    Esc: cancel", markup=False, classes="hints")

    def on_mount(self) -> None:
        box = self.query_one(EditBox)
        box.editor.set(self._initial)
        box.focus()

    @on(EditBox.Submitted)
    def _done(self) -> None:
        self.dismiss(self.query_one(EditBox).text)

    @on(EditBox.Left)
    def _left(self) -> None:
        self.dismiss(None)


class FlagScreen(ModalScreen[dict[str, bool] | None]):
    """A list of switches. Space flips the selected one. Enter saves."""

    def __init__(
        self,
        title: str,
        flags: list[tuple[str, str, bool]],
        options: TextOptions,
        keys: dict[str, str],
    ) -> None:
        super().__init__()
        self._title = title
        self._flags = flags
        self._options = options
        self._keys = keys
        self._index = 0

    def compose(self) -> ComposeResult:
        with Vertical(classes="frame"), Vertical(classes="finder"):
            yield BidiLabel(self._title, id="flag-title", mode=self._options.mode,
                            lam_alef=self._options.lam_alef)  # fmt: skip
            yield VerticalScroll(id="line-list")
            yield Hints(f"{hints(self._keys, ('down up', 'move'))}  Space toggle  Enter save  "
                        "Esc cancel", markup=False, classes="finder-hints")  # fmt: skip

    def on_mount(self) -> None:
        self.query_one(".finder").border_title = self._title
        self.run_worker(self._paint())

    async def _paint(self) -> None:
        page = self.query_one("#line-list", VerticalScroll)
        await page.remove_children()
        for key, label, enabled in self._flags:
            mark = _on(enabled)
            await page.mount(
                BidiLabel(
                    f"{label}  {mark}",
                    id=f"flag-{key}",
                    classes="setting-row",
                    mode=self._options.mode,
                    lam_alef=self._options.lam_alef,
                )
            )
        self._mark()

    def _mark(self) -> None:
        _show_selection(self.query_one("#line-list", VerticalScroll), self._index)

    def on_key(self, event: events.Key) -> None:
        action = action_for(event, self._keys)
        key = pressed(event)
        if key in ("escape", "q"):
            self.dismiss(None)
        elif action == "up":
            self._index = max(0, self._index - 1)
            self._mark()
        elif action == "down":
            self._index = min(len(self._flags) - 1, self._index + 1)
            self._mark()
        elif key == " " and self._flags:
            name, label, enabled = self._flags[self._index]
            self._flags[self._index] = (name, label, not enabled)
            self.query_one(f"#flag-{name}", BidiLabel).update(f"{label}  {_on(not enabled)}")
        elif key == "enter":
            self.dismiss({name: on for name, _, on in self._flags})
        else:
            return
        event.stop()
        event.prevent_default()


class LineScreen(ModalScreen[bool]):
    """A scrollable list. Enter acts on the selected line. Esc closes."""

    def __init__(self, title: str, options: TextOptions, keys: dict[str, str]) -> None:
        super().__init__()
        self._title = title
        self._options = options
        self._keys = keys
        self._index = 0
        self._count = 0
        self._changed = False

    def compose(self) -> ComposeResult:
        with Vertical(classes="frame"), Vertical(classes="finder"):
            yield BidiLabel(
                "", id="line-head", mode=self._options.mode, lam_alef=self._options.lam_alef
            )
            yield VerticalScroll(id="line-list")
            yield Hints("", id="line-hints", markup=False, classes="finder-hints")

    def on_mount(self) -> None:
        self.query_one(".finder").border_title = self._title
        self.query_one("#line-hints", Hints).update(self._hint())
        self.run_worker(self.reload())

    def _hint(self) -> str:
        return f"{hints(self._keys, ('down up', 'move'))}  Enter open  Esc close"

    def _note(self, text: str) -> None:
        self.query_one(".finder").border_title = text

    async def reload(self) -> None:
        return None

    async def fill(self, lines: list[str]) -> None:
        self._count = len(lines)
        self._index = min(self._index, max(0, self._count - 1))
        page = self.query_one("#line-list", VerticalScroll)
        await page.remove_children()
        if not lines:
            await page.mount(BidiLabel("Nothing here.", classes="setting-row"))
        for i, line in enumerate(lines):
            await page.mount(
                BidiLabel(
                    line,
                    id=f"line-{i}",
                    classes="setting-row",
                    mode=self._options.mode,
                    lam_alef=self._options.lam_alef,
                )
            )
        self._mark()

    def _mark(self) -> None:
        if self._count:
            _show_selection(self.query_one("#line-list", VerticalScroll), self._index)

    def on_key(self, event: events.Key) -> None:
        if _working(self):
            event.stop()
            event.prevent_default()
            return
        action = action_for(event, self._keys)
        key = pressed(event)
        if key in ("escape", "q"):
            self.dismiss(self._changed)
        elif action == "up" and self._count:
            self._index = max(0, self._index - 1)
            self._mark()
        elif action == "down" and self._count:
            self._index = min(self._count - 1, self._index + 1)
            self._mark()
        elif self._act(key, action):
            pass
        else:
            return
        event.stop()
        event.prevent_default()

    def _act(self, key: str, action: str | None) -> bool:
        return False


class DiscussionScreen(LineScreen):
    def __init__(
        self,
        backend: Backend,
        chat_id: int,
        linked_id: int,
        options: TextOptions,
        keys: dict[str, str],
    ) -> None:
        super().__init__("Discussion group", options, keys)
        self._backend = backend
        self._chat_id = chat_id
        self._linked_id = linked_id
        self._groups: list[Chat] = []

    async def reload(self) -> None:
        try:
            groups = await self._backend.discussion_groups()
        except BackendError as error:
            self._note(error.message)
            return
        self._groups = [group for group in groups if group.id != self._linked_id]
        labels = ["Unlink the current group"] if self._linked_id else []
        await self.fill(labels + [group.title for group in self._groups])

    def _act(self, key: str, action: str | None) -> bool:
        if key != "enter" or not self._count:
            return False
        if self._linked_id and self._index == 0:
            group_id = 0
        else:
            group_id = self._groups[self._index - bool(self._linked_id)].id
        self.run_worker(self._link(group_id))
        return True

    async def _link(self, group_id: int) -> None:
        try:
            await self._backend.set_discussion(self._chat_id, group_id)
        except BackendError as error:
            self._note(f"Not changed. {error.message}")
            return
        self.dismiss(True)


class SettingsScreen(ModalScreen[SettingsDone | None]):
    def __init__(
        self,
        backend: Backend,
        chat_id: int,
        options: TextOptions,
        keys: dict[str, str],
    ) -> None:
        super().__init__()
        self._backend = backend
        self._chat_id = chat_id
        self._options = options
        self._keys = keys
        self._settings: ChatSettings | None = None
        self._rows: list[_Row] = []
        self._index = 0
        self._photo_changed = False

    def compose(self) -> ComposeResult:
        with Vertical(classes="frame"), Vertical(classes="finder"):
            yield BidiLabel("Loading...", id="settings-head", mode=self._options.mode,
                            lam_alef=self._options.lam_alef)  # fmt: skip
            yield VerticalScroll(id="settings-list")
            yield Hints(
                f"{hints(self._keys, ('down up', 'move'))}  Enter change  Esc close",
                markup=False,
                classes="finder-hints",
            )

    def on_mount(self) -> None:
        self.query_one(".finder").border_title = "Settings"
        self.run_worker(self._reload())

    async def _reload(self) -> None:
        try:
            self._settings = await self._backend.chat_settings(self._chat_id)
        except BackendError as error:
            self._note(error.message)
            return
        self._rows = page_rows(self._settings)
        self._index = min(self._index, max(0, len(self._rows) - 1))
        head = self.query_one("#settings-head", BidiLabel)
        count = self._settings.members
        noun = "subscribers" if self._settings.kind is Kind.CHANNEL else "members"
        extra = f" · {count} {noun}" if count is not None else ""
        head.update(self._settings.title + extra)
        page = self.query_one("#settings-list", VerticalScroll)
        await page.remove_children()
        for i, row in enumerate(self._rows):
            text = f"{row.label}  {row.value}".rstrip()
            await page.mount(
                BidiLabel(
                    text,
                    id=f"row-{i}",
                    classes="setting-row",
                    mode=self._options.mode,
                    lam_alef=self._options.lam_alef,
                )
            )
        self._mark()

    def _mark(self) -> None:
        _show_selection(self.query_one("#settings-list", VerticalScroll), self._index)

    def _note(self, text: str) -> None:
        self.query_one(".finder").border_title = text

    def _need(self) -> ChatSettings | None:
        settings = self._settings
        if settings is None:
            return None
        if not settings.can_edit:
            self._note("Not changed. Only admins of this chat can do that.")
            return None
        return settings

    def on_key(self, event: events.Key) -> None:
        if _working(self):
            event.stop()
            event.prevent_default()
            return
        action = action_for(event, self._keys)
        key = pressed(event)
        if key in ("escape", "q"):
            settings = self._settings
            done = (
                None
                if settings is None
                else SettingsDone(
                    title=settings.title,
                    username=settings.username,
                    photo_changed=self._photo_changed,
                )
            )
            self.dismiss(done)
        elif action == "up" and self._rows:
            self._index = max(0, self._index - 1)
            self._mark()
        elif action == "down" and self._rows:
            self._index = min(len(self._rows) - 1, self._index + 1)
            self._mark()
        elif key == "enter" and self._rows:
            self._open(self._rows[self._index].key)
        else:
            return
        event.stop()
        event.prevent_default()

    def _open(self, key: str) -> None:
        settings = self._settings
        if settings is None:
            return
        if key == "name":
            self._ask_text("Name", settings.title, self._save_title)
        elif key == "about":
            self._ask_text("Description", settings.about, self._save_about)
        elif key == "photo":
            self._ask_photo()
        elif key == "type":
            self._ask_text("Public username, or empty for private", settings.username,
                           self._save_username)  # fmt: skip
        elif key == "invites":
            self._push_list("invites")
        elif key == "discussion":
            self._ask_discussion()
        elif key == "signatures":
            self._ask_bool("Sign messages?", settings.signatures, self._save_signatures)
        elif key == "profiles":
            self._ask_bool(
                "Show author profiles?", settings.signature_profiles, self._save_profiles
            )
        elif key == "permissions":
            self._ask_permissions()
        elif key == "slow":
            self._ask_choice("Slow mode", SLOW, settings.slowmode, self._save_slow)
        elif key == "history":
            self._ask_bool("Hide history from new members?", settings.prehistory_hidden,
                           self._save_history)  # fmt: skip
        elif key == "protect":
            self._ask_bool("Restrict saving content?", settings.noforwards, self._save_protect)
        elif key == "approve":
            self._ask_bool("Approve new members?", settings.join_request, self._save_approve)
        elif key == "reactions":
            self._ask_reactions()
        elif key == "topics":
            self._ask_topics()
        elif key == "admins":
            self._push_people("admins")
        elif key == "members":
            self._push_people("members")
        elif key == "requests":
            self._push_people("requests")
        elif key == "log":
            self._push_list("log")
        elif key == "ttl":
            self._ask_choice("Auto-delete", TTL, settings.ttl, self._save_ttl)
        elif key == "stats":
            self._push_list("stats")
        elif key == "delete":
            self._ask_delete()

    def _ask_text(self, question: str, initial: str, save) -> None:
        if self._need() is None:
            return
        self.app.push_screen(TextPrompt(question, initial, self._options), save)

    def _save_title(self, text: str | None) -> None:
        self._run(text, lambda value: self._backend.set_chat_title(self._chat_id, value))

    def _save_about(self, text: str | None) -> None:
        self._run(text, lambda value: self._backend.set_chat_about(self._chat_id, value))

    def _save_username(self, text: str | None) -> None:
        self._run(text, lambda value: self._backend.set_username(self._chat_id, value.strip()))

    def _run(self, text: str | None, call: Callable[[str], Awaitable[None]]) -> None:
        if text is None:
            return
        self.run_worker(self._apply_direct(call(text)))

    def _ask_photo(self) -> None:
        if self._need() is None:
            return
        answers = [Answer("s", "set a photo", "set"), Answer("r", "remove the photo", "remove")]
        self.app.push_screen(ChoiceScreen("Photo", answers, stacked=True), self._photo_chosen)

    def _photo_chosen(self, value: str | None) -> None:
        if value == "remove":
            self.run_worker(self._save_photo(""))
        elif value == "set":
            self.app.push_screen(FilePicker(self._options), self._photo_file)

    def _photo_file(self, attachment) -> None:
        if attachment is None:
            return
        self.run_worker(self._save_photo(str(attachment.path)))

    async def _save_photo(self, path: str) -> None:
        await self._apply_direct(self._backend.set_chat_photo(self._chat_id, path), photo=True)

    def _ask_bool(self, question: str, current: bool, save) -> None:
        if self._need() is None:
            return
        answers = [Answer("y", "on", "on"), Answer("n", "off", "off")]
        self.app.push_screen(
            ChoiceScreen(question, answers, stacked=True),
            lambda value: save(None if value is None else value == "on", current),
        )

    def _save_signatures(self, on: bool | None, current: bool) -> None:
        settings = self._settings
        if on is None or settings is None or on == current:
            return
        self.run_worker(
            self._apply_direct(
                self._backend.set_signatures(self._chat_id, on, on and settings.signature_profiles),
            )
        )

    def _save_profiles(self, on: bool | None, current: bool) -> None:
        settings = self._settings
        if on is None or settings is None or on == current:
            return
        self.run_worker(
            self._apply_direct(
                self._backend.set_signatures(self._chat_id, settings.signatures or on, on),
            )
        )

    def _save_history(self, hidden: bool | None, current: bool) -> None:
        if hidden is None or hidden == current:
            return
        self.run_worker(self._apply_direct(self._backend.set_history_hidden(self._chat_id, hidden)))

    def _save_protect(self, on: bool | None, current: bool) -> None:
        if on is None or on == current:
            return
        self.run_worker(self._apply_direct(self._backend.set_noforwards(self._chat_id, on)))

    def _save_approve(self, on: bool | None, current: bool) -> None:
        if on is None or on == current:
            return
        self.run_worker(self._apply_direct(self._backend.set_join_request(self._chat_id, on)))

    async def _apply_direct(self, work: Awaitable[None], *, photo: bool = False) -> None:
        try:
            await work
        except BackendError as error:
            self._note(f"Not changed. {error.message}")
            return
        self._photo_changed |= photo
        self._note("Settings")
        await self._reload()

    def _ask_choice(
        self, title: str, options: tuple[tuple[int, str], ...], current: int, save
    ) -> None:
        if self._need() is None:
            return
        answers = [
            Answer(str(i), label + (" (current)" if span == current else ""), str(span))
            for i, (span, label) in enumerate(options, 1)
        ]
        self.app.push_screen(ChoiceScreen(title, answers, stacked=True), save)

    def _save_slow(self, value: str | None) -> None:
        if value is None:
            return
        self.run_worker(self._apply_direct(self._backend.set_slow_mode(self._chat_id, int(value))))

    def _save_ttl(self, value: str | None) -> None:
        if value is None:
            return
        self.run_worker(self._apply_direct(self._backend.set_ttl(self._chat_id, int(value))))

    def _ask_permissions(self) -> None:
        settings = self._need()
        if settings is None:
            return
        flags = [
            (name, label, bool(getattr(settings.permissions, name))) for name, label in PERMISSIONS
        ]
        self.app.push_screen(
            FlagScreen("Permissions", flags, self._options, self._keys),
            self._save_permissions,
        )

    def _save_permissions(self, flags: dict[str, bool] | None) -> None:
        if not flags or self._settings is None:
            return
        permissions = replace(self._settings.permissions, **flags)
        self.run_worker(
            self._apply_direct(self._backend.set_permissions(self._chat_id, permissions))
        )

    def _ask_reactions(self) -> None:
        if self._need() is None:
            return
        answers = [
            Answer("a", "all", "all"),
            Answer("n", "none", "none"),
            Answer("c", "choose emoji", "choose"),
            Answer("l", "unique reaction limit", "limit"),
        ]
        self.app.push_screen(ChoiceScreen("Reactions", answers, stacked=True), self._reactions)

    def _reactions(self, value: str | None) -> None:
        settings = self._settings
        if value is None or settings is None:
            return
        if value == "choose":
            initial = "" if settings.reactions in {"all", "none"} else settings.reactions
            self._ask_text("Emoji separated by spaces", initial, self._save_reactions)
            return
        if value == "limit":
            initial = str(settings.reactions_limit) if settings.reactions_limit else ""
            self._ask_text("Unique reactions per message", initial, self._save_reaction_limit)
            return
        self._save_reactions(value)

    def _save_reactions(self, text: str | None) -> None:
        settings = self._settings
        if text is None or settings is None:
            return
        self.run_worker(
            self._apply_direct(
                self._backend.set_chat_reactions(self._chat_id, text.strip() or "none", 0),
            )
        )

    def _save_reaction_limit(self, text: str | None) -> None:
        settings = self._settings
        if text is None or settings is None:
            return
        try:
            limit = int(text)
            if not 0 < limit < 2**31:
                raise ValueError
        except ValueError:
            self._note("Not changed. Enter a positive whole number.")
            return
        self.run_worker(
            self._apply_direct(
                self._backend.set_chat_reactions(self._chat_id, None, limit),
            )
        )

    def _ask_topics(self) -> None:
        settings = self._settings
        if settings is None:
            return
        answers = [
            Answer("t", "turn topics on" if not settings.forum else "turn topics off", "toggle")
        ]
        if settings.forum:
            answers.append(Answer("l", "topic list", "list"))
        self.app.push_screen(ChoiceScreen("Topics", answers, stacked=True), self._topics)

    def _topics(self, value: str | None) -> None:
        settings = self._settings
        if value is None or settings is None:
            return
        if value == "list":
            self._push_list("topics")
            return
        if self._need() is None:
            return
        self.run_worker(
            self._apply_direct(self._backend.set_forum(self._chat_id, not settings.forum))
        )

    def _ask_discussion(self) -> None:
        settings = self._need()
        if settings is not None:
            screen = DiscussionScreen(
                self._backend,
                self._chat_id,
                settings.linked_id,
                self._options,
                self._keys,
            )
            self.app.push_screen(screen, self._reload_if)

    def _ask_delete(self) -> None:
        settings = self._settings
        if settings is None:
            return
        if not settings.can_delete:
            self._note("Not changed. Only the owner can delete this chat.")
            return

        def answered(yes: bool | None) -> None:
            if yes:
                self.run_worker(self._delete())

        self.app.push_screen(ConfirmScreen(f"Delete {settings.title}?", "delete"), answered)

    async def _delete(self) -> None:
        try:
            await self._backend.delete_chat(self._chat_id)
        except BackendError as error:
            self._note(f"Not changed. {error.message}")
            return
        self.dismiss(SettingsDone(deleted=True))

    def _push_people(self, kind: str) -> None:
        from peyk.ui.screens.settings_people import AdminsScreen, MembersScreen, RequestsScreen

        basic = bool(self._settings and self._settings.basic)
        if kind == "admins":
            screen = AdminsScreen(
                self._backend, self._chat_id, self._options, self._keys, basic=basic
            )
        elif kind == "members":
            screen = MembersScreen(
                self._backend, self._chat_id, self._options, self._keys, basic=basic
            )
        else:
            screen = RequestsScreen(self._backend, self._chat_id, self._options, self._keys)
        self.app.push_screen(screen, lambda changed: self._reload_if(changed))

    def _push_list(self, kind: str) -> None:
        from peyk.ui.screens.settings_lists import (
            InvitesScreen,
            LogScreen,
            StatsScreen,
            TopicsScreen,
        )

        if kind == "invites":
            screen = InvitesScreen(
                self._backend,
                self._chat_id,
                self._options,
                self._keys,
                basic=bool(self._settings and self._settings.basic),
            )
        elif kind == "topics":
            screen = TopicsScreen(self._backend, self._chat_id, self._options, self._keys)
        elif kind == "log":
            screen = LogScreen(self._backend, self._chat_id, self._options, self._keys)
        else:
            screen = StatsScreen(self._backend, self._chat_id, self._options, self._keys)
        self.app.push_screen(screen, lambda changed: self._reload_if(changed))

    def _reload_if(self, changed: bool | None) -> None:
        if changed:
            self.run_worker(self._reload())
