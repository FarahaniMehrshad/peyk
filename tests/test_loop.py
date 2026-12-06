"""Textual runs real apps with eager tasks, which silently break Telethon.

run_test() does not, so these tests recreate what App.run() does.
"""

import asyncio
import signal
import socket
import sys
from threading import Timer

import pytest
from telethon import functions
from telethon.crypto import AuthKey
from telethon.network.mtprotosender import MTProtoSender

from peyk.backend.base import AuthStep
from peyk.backend.fake import FakeBackend
from peyk.backend.telegram import TelegramBackend
from peyk.config import Config
from peyk.loop import use_lazy_tasks
from peyk.ui.app import PeykApp


class Wire:
    """A connection that records what is sent and never answers."""

    def __init__(self):
        self.sent = []

    async def connect(self, timeout=None, ssl=None):
        pass

    async def send(self, data):
        self.sent.append(data)

    async def recv(self):
        await asyncio.sleep(60)

    async def disconnect(self):
        pass


class Loggers(dict):
    def __missing__(self, name):
        import logging

        return logging.getLogger("telethon")


async def bytes_sent_by_telethon():
    sender = MTProtoSender(AuthKey(data=bytes(range(256))), loggers=Loggers())
    wire = Wire()
    await sender.connect(wire)
    sender.send(functions.help.GetConfigRequest())
    await asyncio.sleep(0.1)
    await sender.disconnect()
    return len(wire.sent)


async def test_the_problem_exists_in_this_telethon():
    """If this starts failing, Telethon fixed it and loop.py can go."""
    asyncio.get_running_loop().set_task_factory(asyncio.eager_task_factory)
    assert await bytes_sent_by_telethon() == 0


async def test_lazy_tasks_fix_it():
    asyncio.get_running_loop().set_task_factory(asyncio.eager_task_factory)
    use_lazy_tasks()
    assert await bytes_sent_by_telethon() > 0


async def test_backend_never_connects_with_eager_tasks(home):
    loop = asyncio.get_running_loop()
    loop.set_task_factory(asyncio.eager_task_factory)
    seen = []

    def factory(*_):
        seen.append(loop.get_task_factory())
        raise RuntimeError

    with pytest.raises(Exception, match="RuntimeError"):
        await TelegramBackend(home.session, 1, "h", client_factory=factory).connect()
    assert seen == [None]


async def test_app_started_for_real_uses_lazy_tasks():
    """run_async is what App.run() uses, unlike run_test."""
    seen = []

    class Probe(FakeBackend):
        async def connect(self) -> AuthStep:
            seen.append(asyncio.get_running_loop().get_task_factory())
            asyncio.get_running_loop().call_later(0.1, app.exit)
            return await super().connect()

    app = PeykApp(Config(), None, backend=Probe())
    await app.run_async(headless=True)
    assert seen == [None]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows proactor wakeup sockets")
@pytest.mark.parametrize("failure", ["reset", "eof"])
def test_windows_loop_restores_thread_wakeups(failure, monkeypatch):
    from peyk.platform.windows_loop import WindowsEventLoop

    errors = []

    async def probe():
        loop = asyncio.get_running_loop()
        loop.set_exception_handler(lambda _, context: errors.append(context))
        await asyncio.sleep(0)  # let the initial wakeup read start
        old_reader, old_writer = loop._ssock, loop._csock
        if failure == "reset":
            recv = loop._proactor.recv

            def reset_old_socket(sock, size):
                if sock is old_reader:
                    raise ConnectionResetError(0, "Connection reset", None, 10054)
                return recv(sock, size)

            monkeypatch.setattr(loop._proactor, "recv", reset_old_socket)
            loop._write_to_self()
        else:
            old_writer.shutdown(socket.SHUT_WR)

        entered = asyncio.Event()
        input_thread = Timer(0.05, loop.call_soon_threadsafe, (entered.set,))
        input_thread.start()
        try:
            await asyncio.wait_for(entered.wait(), 2)
        finally:
            input_thread.join()

        assert old_reader.fileno() == old_writer.fileno() == -1
        registered = signal.set_wakeup_fd(-1)
        signal.set_wakeup_fd(registered)
        assert registered == loop._csock.fileno()

    asyncio.run(probe(), loop_factory=WindowsEventLoop)
    assert not errors
