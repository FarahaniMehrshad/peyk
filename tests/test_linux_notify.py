"""Linux notifications, with a stand-in for the desktop session bus."""

import sys
from unittest.mock import AsyncMock, Mock

import pytest

if sys.platform != "linux":
    pytest.skip("Linux notification service", allow_module_level=True)

from peyk.platform import linux_notify


@pytest.fixture
def desktop(monkeypatch):
    interface = Mock()
    interface.call_get_capabilities = AsyncMock(return_value=["actions", "body-markup"])
    interface.call_notify = AsyncMock(side_effect=[10, 10, 20, 30])
    interface.call_close_notification = AsyncMock()
    bus = Mock()
    bus.connect = AsyncMock()
    bus.introspect = AsyncMock()
    bus.get_proxy_object.return_value.get_interface.return_value = interface
    monkeypatch.setattr(linux_notify, "MessageBus", lambda: bus)
    return interface, bus


async def test_linux_notifications_replace_open_and_close_by_chat(desktop):
    interface, bus = desktop
    notifier = linux_notify.LinuxNotifier()
    clicked = []
    notifier.on_click = clicked.append
    notifier.show(5, "Sara", "<b>&", silent=True)
    notifier.show(5, "Sara", "again")
    notifier.show(8, "Group", "hello")
    await notifier._pending

    first, replacement, other = (call.args for call in interface.call_notify.await_args_list)
    assert [arguments[1] for arguments in (first, replacement, other)] == [0, 10, 0]
    assert first[4:6] == ("&lt;b&gt;&amp;", ["default", "Open chat"])
    assert first[6]["suppress-sound"].value is True
    assert replacement[6]["suppress-sound"].value is False
    on_close = interface.on_notification_closed.call_args.args[0]
    on_close(20, 2)
    on_action = interface.on_action_invoked.call_args.args[0]
    on_action(10, "default")
    assert clicked == [5]
    await notifier.shutdown()
    interface.call_close_notification.assert_awaited_once_with(10)
    bus.disconnect.assert_called_once()


async def test_linux_notifications_recover_after_missing_session_bus(desktop):
    interface, bus = desktop
    bus.connect.side_effect = [OSError("no session bus"), None]
    notifier = linux_notify.LinuxNotifier()
    notifier.show(5, "Sara", "first")
    notifier.show(5, "Sara", "second")
    await notifier._pending
    await notifier.shutdown()
    assert interface.call_notify.await_args.args[4] == "second"
    interface.call_close_notification.assert_awaited_once_with(10)
