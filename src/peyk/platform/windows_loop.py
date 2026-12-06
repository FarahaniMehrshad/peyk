"""Keep Windows console input responsive if asyncio loses its wakeup socket."""

from __future__ import annotations

import asyncio
import logging
import signal
import socket
from threading import current_thread, main_thread

log = logging.getLogger(__name__)


class WindowsEventLoop(asyncio.ProactorEventLoop):
    """Recover the wakeup socket used by call_soon_threadsafe and console input."""

    def _loop_self_reading(self, future: asyncio.Future[bytes] | None = None) -> None:
        # CPython 3.13 stops reading on a socket error and spins on EOF.
        if future is not self._self_reading_future or (future is not None and future.cancelled()):
            return
        try:
            if future is None or future.result():
                self._arm_self_read()
                return
        except OSError:
            pass

        try:
            self._replace_self_pipe()
            self._arm_self_read()
        except OSError as error:
            self.call_exception_handler(
                {"message": "Could not restore the event loop wakeup socket", "exception": error}
            )
        else:
            log.info("Restored the Windows event loop wakeup socket")

    def _arm_self_read(self) -> None:
        future = self._proactor.recv(self._ssock, 4096)
        self._self_reading_future = future
        future.add_done_callback(self._loop_self_reading)

    def _replace_self_pipe(self) -> None:
        old_reader, old_writer = self._ssock, self._csock
        reader, writer = socket.socketpair()
        try:
            reader.setblocking(False)
            writer.setblocking(False)
            if current_thread() is main_thread():
                previous = signal.set_wakeup_fd(writer.fileno())
                if previous != old_writer.fileno():
                    signal.set_wakeup_fd(previous)
        except BaseException:
            reader.close()
            writer.close()
            raise

        self._ssock, self._csock = reader, writer
        self._self_reading_future = None
        old_reader.close()
        old_writer.close()
