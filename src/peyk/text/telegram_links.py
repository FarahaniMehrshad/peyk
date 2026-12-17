"""Telegram destinations that Peyk can display without performing an action."""

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit

_HOSTS = {"t.me", "telegram.me", "telegram.dog"}
_RESERVED = set(
    "addemoji addlist addstickers addtheme apps bg boost confirmphone contact giftcode "
    "invoice iv joinchat login m nft premium_offer proxy setlanguage share socks "
    "addlicense addstyle passport premium_multigift publiclinks referral".split()
)


@dataclass(frozen=True)
class ChatLink:
    username: str = ""
    channel_id: int = 0
    invite: str = ""
    post: int = 0


def chat_link(url: str) -> ChatLink | None:
    if any(c <= " " or c in '"<>' for c in url):
        return None
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    host = parts.netloc.lower().removeprefix("www.")
    if parts.scheme == "tg" and host == "resolve" and not parts.path:
        params = parse_qs(parts.query, keep_blank_values=True)
        if set(params) - {"domain", "post"} or any(len(v) != 1 for v in params.values()):
            return None
        return _public(params.get("domain", [""])[0], params.get("post", [""])[0])
    if parts.scheme not in ("http", "https") or host not in _HOSTS:
        return None
    actions = {"start", "startgroup", "startchannel", "startapp", "game", "attach", "voicechat"}
    if actions.intersection(parse_qs(parts.query, keep_blank_values=True)):
        return None
    path = parts.path.removeprefix("/").removesuffix("/")
    if re.fullmatch(r"\+[0-9]+", path):
        return None  # phone number
    if match := re.fullmatch(r"(?:\+|joinchat/)([a-zA-Z0-9_-]+)", path):
        return ChatLink(invite=match[1])
    if match := re.fullmatch(r"c/([1-9][0-9]{0,11})/(?:[0-9]+/)?([0-9]+)", path):
        if post := _post(match[2]):
            return ChatLink(channel_id=int(match[1]), post=post)
    if match := re.fullmatch(r"(?:s/)?([^/]+)(?:/(?:[0-9]+/)?([0-9]+))?", path):
        return _public(match[1], match[2] or "")
    return None


def _post(value: str) -> int:
    if re.fullmatch(r"[1-9][0-9]{0,9}", value) and int(value) < 2**31:
        return int(value)
    return 0


def _public(name: str, message: str) -> ChatLink | None:
    if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]{2,31}", name) or name.lower() in _RESERVED:
        return None
    post = _post(message)
    if message and not post:
        return None
    return ChatLink(username=name, post=post)
