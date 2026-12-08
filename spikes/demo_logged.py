"""The demo, with every sharp-picture write logged to a file (argument 1)."""

import sys
import time

from peyk.__main__ import main
from peyk.ui.widgets import sixels

log = open(sys.argv[1], "a", encoding="utf-8")  # noqa: SIM115
real = sixels.write


def write(widget, data: str) -> None:
    driver = widget.app._driver
    log.write(
        f"{time.monotonic():.3f} {type(widget).__name__} {len(data)} {data[:40]!r} "
        f"driver={type(driver).__name__ if driver else None}\n"
    )
    log.flush()
    real(widget, data)


sixels.write = write
sys.exit(main(["--demo"]))
