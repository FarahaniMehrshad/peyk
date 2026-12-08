"""What the terminal answers, as Peyk sees it through the console. Prints the raw replies."""

import os
import sys

from textual_image._terminal import capture_until_primary_da

QUERIES = {
    "cell size (16t)": "\x1b[16t",
    "window pixels (14t)": "\x1b[14t",
    "text area cells (18t)": "\x1b[18t",
    "background (OSC 11)": "\x1b]11;?\x1b\\",
    "version (XTVERSION)": "\x1b[>q",
}
for name in ("TERM_PROGRAM", "TERM_PROGRAM_VERSION", "WEZTERM_PANE", "WT_SESSION", "TERM"):
    print(f"{name:22}{os.environ.get(name)!r}")
for name, query in QUERIES.items():
    with capture_until_primary_da(1.0) as reply:
        sys.__stdout__.write(query + "\x1b[c")
        sys.__stdout__.flush()
    print(f"{name:22}{reply.sequence!r}")
from peyk.platform import graphics, palette  # noqa: E402

print(f"{'Peyk graphics':22}{graphics.detect('auto')}")
print(f"{'Peyk palette':22}{palette.query()}")
input("Enter to close")
