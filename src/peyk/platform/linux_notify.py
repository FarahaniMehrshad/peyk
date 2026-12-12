"""Desktop notifications over the Linux session bus."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from html import escape

from dbus_fast import Variant
from dbus_fast.aio import MessageBus
from dbus_fast.aio.proxy_object import ProxyInterface

from peyk.platform.notify import NAME

log = logging.getLogger(__name__)
_SERVICE = "org.freedesktop.Notifications"
_PATH = "/org/freedesktop/Notifications"
_TIMEOUT = 2.0


class LinuxNotifier:
    def __init__(self) -> None:
        self.on_click: Callable[[int], None] | None = None
        self._bus: MessageBus | None = None
        self._interface: ProxyInterface | None = None
        self._capabilities: list[str] = []
        self._shown: dict[int, int] = {}
        self._pending: asyncio.Task[None] | None = None
        self._closed = False

    def show(self, chat_id: int, title: str, text: str, silent: bool = False) -> None:
        async def send() -> None:
            if self._closed:
                return
            interface = await self._connect()
            body = escape(text, quote=False) if "body-markup" in self._capabilities else text
            actions = ["default", "Open chat"] if "actions" in self._capabilities else []
            notification = await interface.call_notify(
                NAME,
                self._shown.get(chat_id, 0),
                "mail-unread",
                title,
                body,
                actions,
                {"suppress-sound": Variant("b", silent)},
                -1,
            )
            self._shown[chat_id] = notification

        self._queue(send)

    def forget(self, chat_id: int) -> None:
        async def remove() -> None:
            if self._interface and (notification := self._shown.pop(chat_id, 0)):
                await self._interface.call_close_notification(notification)

        if self._pending is not None:
            self._queue(remove)

    def clear(self, for_good: bool = False) -> None:
        if self._pending is not None:
            self._queue(self._clear)

    async def shutdown(self) -> None:
        self.clear()
        self._closed = True
        try:
            if self._pending is not None:
                await self._pending
        finally:
            if self._bus is not None:
                self._bus.disconnect()
                self._bus = None

    def _queue(self, work: Callable[[], Awaitable[None]]) -> None:
        if self._closed:
            return
        previous = self._pending

        async def run() -> None:
            if previous is not None:
                await previous
            try:
                async with asyncio.timeout(_TIMEOUT):
                    await work()
            except Exception as error:
                log.info("desktop notification unavailable: %s", type(error).__name__)

        self._pending = asyncio.create_task(run())

    async def _connect(self) -> ProxyInterface:
        if self._interface is not None:
            return self._interface
        bus = MessageBus()
        try:
            await bus.connect()
            schema = await bus.introspect(_SERVICE, _PATH)
            interface = bus.get_proxy_object(_SERVICE, _PATH, schema).get_interface(_SERVICE)
            self._capabilities = await interface.call_get_capabilities()
            interface.on_action_invoked(self._action)
            interface.on_notification_closed(self._dismissed)
        except (Exception, asyncio.CancelledError):
            bus.disconnect()
            raise
        self._bus, self._interface = bus, interface
        return interface

    async def _clear(self) -> None:
        if self._interface:
            ids = tuple(self._shown.values())
            self._shown.clear()
            await asyncio.gather(
                *(self._interface.call_close_notification(notification) for notification in ids),
                return_exceptions=True,
            )

    def _action(self, notification: int, action: str) -> None:
        if self._closed or action != "default" or self.on_click is None:
            return
        for chat_id, shown in self._shown.items():
            if shown == notification:
                self.on_click(chat_id)
                self.forget(chat_id)
                break

    def _dismissed(self, notification: int, reason: int) -> None:
        for chat_id, shown in self._shown.items():
            if shown == notification:
                del self._shown[chat_id]
                break
