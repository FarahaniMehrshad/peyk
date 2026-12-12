"""Command line entry point."""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import tempfile
from dataclasses import replace
from typing import TYPE_CHECKING

from peyk import __version__
from peyk import config as configuration
from peyk.instance import AlreadyRunning, InstanceLock
from peyk.paths import Paths

if TYPE_CHECKING:
    from peyk.ui.app import PeykApp


def _arguments(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="peyk", description="Telegram in your terminal.")
    parser.add_argument("--version", action="version", version=f"peyk {__version__}")
    parser.add_argument(
        "--demo",
        nargs="?",
        const="main",
        choices=("main", "login"),
        help="run offline on made-up data; 'login' starts at the sign-in screen",
    )
    return parser.parse_args(argv)


def _run_app(app: PeykApp, rtl: str) -> None:
    if sys.platform != "win32":
        from peyk.platform.terminal import vte

        # In VTE, keep text in the screen order Peyk supplies across the whole row.
        explicit = vte() and rtl != "terminal" and sys.stdout.isatty()
        if explicit:
            print("\x1b[8l", end="", flush=True)
        try:
            app.run()
        finally:
            if explicit:
                print("\x1b[8h", end="", flush=True)
        return

    from peyk.platform.windows_loop import WindowsEventLoop

    asyncio.run(app.run_async(), loop_factory=WindowsEventLoop)


def main(argv: list[str] | None = None) -> int:
    arguments = _arguments(argv)
    paths = Paths.default()
    demo = arguments.demo is not None
    if not demo and not (sys.stdin.isatty() and sys.stdout.isatty()):
        print("peyk: needs an interactive terminal", file=sys.stderr)
        return 2
    try:
        config = configuration.load(paths.config, create=not demo)
    except configuration.ConfigError as error:
        print(f"peyk: {paths.config}: {error}", file=sys.stderr)
        return 2

    # Esc followed quickly by another key would be taken for Alt and that key.
    os.environ.setdefault("ESCDELAY", "25")
    # Imported late so --help and config errors stay fast.
    from peyk.platform import graphics, palette, terminal
    from peyk.platform.console import fix_input
    from peyk.ui.app import PeykApp

    pictures = graphics.detect(config.images)
    # Always ask: :theme can switch to terminal later in the same run.
    colours = palette.query()
    fix_input()
    terminal.narrow_emoji()
    if demo:
        from peyk.backend.fake import FakeBackend

        fake = FakeBackend(signed_in=arguments.demo == "main", chatter=8.0)
        with tempfile.TemporaryDirectory(prefix="peyk-demo-", ignore_cleanup_errors=True) as folder:
            config = replace(config, folder=folder)
            app = PeykApp(config, None, backend=fake, graphics=pictures, palette=colours)
            _run_app(app, config.rtl)
        return 0

    from peyk import logs
    from peyk.backend.telegram import TelegramBackend
    from peyk.platform.notify import Notifier, Toaster

    lock = InstanceLock(paths.lock)
    try:
        lock.acquire()
    except AlreadyRunning:
        print("peyk: already running in another window", file=sys.stderr)
        return 1
    try:
        logs.setup(paths.log)
        notifier: Notifier  # also when off: they can be turned on in Peyk
        if sys.platform == "linux":
            from peyk.platform.linux_notify import LinuxNotifier

            notifier = LinuxNotifier()
        else:
            toaster = Toaster()
            toaster.start()
            notifier = toaster
        app = PeykApp(
            config,
            paths,
            factory=lambda secrets, proxy: TelegramBackend(
                paths.session, secrets.api_id, secrets.api_hash, proxy
            ),
            graphics=pictures,
            palette=colours,
            notifier=notifier,
        )
        _run_app(app, config.rtl)
    finally:
        lock.release()
    return 0


if __name__ == "__main__":
    sys.exit(main())
