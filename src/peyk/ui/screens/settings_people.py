"""Administrators, members and join requests."""

from __future__ import annotations

from dataclasses import replace

from peyk.backend.base import Backend, BackendError
from peyk.models import AdminRights, ChatAdmin, ChatMember, JoinRequest, MemberPermissions, User
from peyk.ui.screens.confirm import Answer, ChoiceScreen
from peyk.ui.screens.settings import PERMISSIONS, FlagScreen, LineScreen, TextPrompt
from peyk.ui.widgets.strips import TextOptions

_RIGHTS = (
    ("change_info", "Change info"),
    ("post", "Post messages"),
    ("edit", "Edit messages"),
    ("delete", "Delete messages"),
    ("ban", "Ban users"),
    ("invite", "Invite users"),
    ("pin", "Pin messages"),
    ("add_admins", "Add admins"),
    ("anonymous", "Stay anonymous"),
    ("manage_call", "Manage calls"),
    ("manage_topics", "Manage topics"),
    ("post_stories", "Post stories"),
)


def _person(user: User) -> str:
    handle = f"  @{user.username}" if user.username else ""
    return f"{user.name}{handle}"


class AdminsScreen(LineScreen):
    def __init__(
        self,
        backend: Backend,
        chat_id: int,
        options: TextOptions,
        keys: dict[str, str],
        *,
        basic: bool,
    ) -> None:
        super().__init__("Administrators", options, keys)
        self._backend = backend
        self._chat_id = chat_id
        self._admins: list[ChatAdmin] = []
        self._basic = basic

    async def reload(self) -> None:
        try:
            self._admins = await self._backend.admins(self._chat_id)
        except BackendError as error:
            self._note(error.message)
            return
        lines = []
        for admin in self._admins:
            rank = f"  {admin.rank}" if admin.rank else ""
            role = "owner" if admin.creator else "admin"
            lines.append(f"{_person(admin.user)}{rank}  {role}")
        await self.fill(lines)

    def _act(self, key: str, action: str | None) -> bool:
        if key != "enter" or not self._admins:
            return False
        admin = self._admins[self._index]
        if admin.creator:
            self._note("The owner stays an admin.")
            return True
        answers = [Answer("d", "dismiss", "dismiss")]
        if not self._basic:
            answers.insert(0, Answer("r", "change rights", "rights"))
        self.app.push_screen(
            ChoiceScreen(admin.user.name, answers, stacked=True),
            lambda value: self._chosen(admin, value),
        )
        return True

    def _chosen(self, admin: ChatAdmin, value: str | None) -> None:
        if value is None:
            return
        if value == "dismiss":
            self.run_worker(self._save(admin, None))
            return
        flags = [(name, label, bool(getattr(admin.rights, name))) for name, label in _RIGHTS]
        self.app.push_screen(
            FlagScreen(admin.user.name, flags, self._options, self._keys),
            lambda chosen: self._rights(admin, chosen),
        )

    def _rights(self, admin: ChatAdmin, flags: dict[str, bool] | None) -> None:
        if flags:
            rights = replace(admin.rights, **flags)
            if rights != admin.rights:
                self.run_worker(self._save(admin, rights))

    async def _save(self, admin: ChatAdmin, rights: AdminRights | None) -> None:
        try:
            await self._backend.set_admin(self._chat_id, admin.user.id, rights, admin.rank)
        except BackendError as error:
            self._note(f"Not changed. {error.message}")
            return
        self._changed = True
        self._note("Administrators")
        await self.reload()


class MembersScreen(LineScreen):
    def __init__(
        self,
        backend: Backend,
        chat_id: int,
        options: TextOptions,
        keys: dict[str, str],
        *,
        basic: bool,
    ) -> None:
        super().__init__("Members", options, keys)
        self._backend = backend
        self._chat_id = chat_id
        self._members: list[ChatMember] = []
        self._basic = basic
        self._query = ""
        self._banned = False

    def _hint(self) -> str:
        return super()._hint() + "  / search  n add" + ("" if self._basic else "  b banned/members")

    async def reload(self) -> None:
        try:
            self._members = await self._backend.chat_members(
                self._chat_id,
                self._query,
                banned=self._banned,
            )
        except BackendError as error:
            self._note(error.message)
            self._members = []
            await self.fill([])
            return
        self._note("Banned members" if self._banned else "Members")
        await self.fill([f"{_person(member.user)}  {member.status}" for member in self._members])

    def _act(self, key: str, action: str | None) -> bool:
        if key in ("slash", "/"):
            self.app.push_screen(
                TextPrompt("Search members", self._query, self._options), self._search
            )
            return True
        if key == "n":
            self.app.push_screen(TextPrompt("Telegram username", "", self._options), self._add)
            return True
        if key == "b" and not self._basic:
            self._banned = not self._banned
            self._query = ""
            self.run_worker(self.reload(), exclusive=True)
            return True
        if key != "enter" or not self._members:
            return False
        member = self._members[self._index]
        if member.status in {"creator", "admin"}:
            self._note("Manage administrators in the Administrators list.")
            return True
        if self._banned:
            answers = [Answer("u", "unban", "unban")]
        else:
            answers = [Answer("k", "kick", "kick"), Answer("p", "promote", "promote")]
            if not self._basic:
                answers += [Answer("b", "ban", "ban"), Answer("r", "restrict", "restrict")]
        self.app.push_screen(
            ChoiceScreen(member.user.name, answers, stacked=True),
            lambda value: self._chosen(member, value),
        )
        return True

    def _search(self, text: str | None) -> None:
        if text is not None:
            self._query = text.strip()
            self.run_worker(self.reload(), exclusive=True)

    def _add(self, text: str | None) -> None:
        if text and text.strip():
            self.run_worker(self._invite(text.strip()))

    async def _invite(self, username: str) -> None:
        try:
            await self._backend.add_chat_member(self._chat_id, username)
        except BackendError as error:
            self._note(f"Not changed. {error.message}")
            return
        self._changed = True
        self._query = ""
        self._banned = False
        await self.reload()

    def _chosen(self, member: ChatMember, value: str | None) -> None:
        if value is None:
            return
        if value == "restrict":
            rights = member.restricted or MemberPermissions()
            flags = [(name, label, getattr(rights, name)) for name, label in PERMISSIONS]
            self.app.push_screen(
                FlagScreen(member.user.name, flags, self._options, self._keys),
                lambda flags: self._restrict(member, flags),
            )
            return
        if value == "promote":
            if self._basic:
                self.run_worker(self._promote_now(member, AdminRights()))
                return
            flags = [(name, label, False) for name, label in _RIGHTS]
            self.app.push_screen(
                FlagScreen(member.user.name, flags, self._options, self._keys),
                lambda flags: self._promote(member, flags),
            )
            return
        self.run_worker(self._member(member, value, None))

    def _restrict(self, member: ChatMember, flags: dict[str, bool] | None) -> None:
        if flags:
            previous = member.restricted or MemberPermissions()
            permissions = replace(previous, **flags)
            if permissions != previous:
                self.run_worker(self._member(member, "restrict", permissions))

    def _promote(self, member: ChatMember, flags: dict[str, bool] | None) -> None:
        if flags:
            self.run_worker(self._promote_now(member, AdminRights(**flags)))

    async def _promote_now(self, member: ChatMember, rights: AdminRights) -> None:
        try:
            await self._backend.set_admin(self._chat_id, member.user.id, rights, "")
        except BackendError as error:
            self._note(f"Not changed. {error.message}")
            return
        self._changed = True
        await self.reload()

    async def _member(self, member: ChatMember, action: str, permissions) -> None:
        try:
            await self._backend.set_member(self._chat_id, member.user.id, action, permissions)
        except BackendError as error:
            self._note(f"Not changed. {error.message}")
            return
        self._changed = True
        self._note("Members")
        await self.reload()


class RequestsScreen(LineScreen):
    def __init__(
        self, backend: Backend, chat_id: int, options: TextOptions, keys: dict[str, str]
    ) -> None:
        super().__init__("Join requests", options, keys)
        self._backend = backend
        self._chat_id = chat_id
        self._requests: list[JoinRequest] = []

    def _hint(self) -> str:
        return super()._hint() + "  a approve all  d deny all"

    async def reload(self) -> None:
        try:
            self._requests = await self._backend.join_requests(self._chat_id)
        except BackendError as error:
            self._note(error.message)
            return
        lines = []
        for item in self._requests:
            about = f"  {item.about}" if item.about else ""
            lines.append(f"{_person(item.user)}{about}")
        await self.fill(lines)

    def _act(self, key: str, action: str | None) -> bool:
        if key == "a":
            self.run_worker(self._all(True))
            return True
        if key == "d":
            self.run_worker(self._all(False))
            return True
        if key != "enter" or not self._requests:
            return False
        item = self._requests[self._index]
        answers = [Answer("y", "approve", "yes"), Answer("n", "deny", "no")]
        self.app.push_screen(ChoiceScreen(item.user.name, answers, stacked=True), self._one)
        return True

    def _one(self, value: str | None) -> None:
        if value is None or not self._requests:
            return
        item = self._requests[self._index]
        self.run_worker(self._answer(item.user.id, value == "yes"))

    async def _answer(self, user_id: int, approve: bool) -> None:
        try:
            await self._backend.answer_request(self._chat_id, user_id, approve)
        except BackendError as error:
            self._note(f"Not changed. {error.message}")
            return
        self._changed = True
        await self.reload()

    async def _all(self, approve: bool) -> None:
        try:
            await self._backend.answer_all_requests(self._chat_id, approve)
        except BackendError as error:
            self._note(f"Not changed. {error.message}")
            return
        self._changed = True
        await self.reload()
