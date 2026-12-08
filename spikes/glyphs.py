"""Glyphs Peyk works around in Windows Terminal. Plain prints, no Textual.

Run inside WezTerm:  uv run python spikes/glyphs.py
Each row ends in `|`; the bars should line up in one column. The rows are printed three times:
with the terminal's own Unicode version, after WezTerm's `UnicodeVersion=14`, and after a pop.
"""

ROWS = [
    ("ascii", "abcdefgh  "),
    ("flags", "\U0001f1ee\U0001f1f7\U0001f1e9\U0001f1ea\U0001f1fa\U0001f1f8    "),  # 3 x 2 cells
    ("keycaps", "1️⃣2️⃣#️⃣    "),  # 3 x 2 cells
    ("sun+vs16", "☀️☔❤️    "),  # 3 x 2 cells
    ("box+zwsp", "│​سلام│    "),  # Windows Terminal shifts this row
    ("box+zwnj", "│‌سلام│    "),
]  # every row is 10 cells


def show(title: str) -> None:
    print(title)
    for name, text in ROWS:
        print(f"{name:10}{text}|")


print("\x1b[2J\x1b[H", end="")
show("as configured")
print("\x1b]1337;UnicodeVersion=push\x07\x1b]1337;UnicodeVersion=14\x07", end="")
show("UnicodeVersion=14")
print("\x1b]1337;UnicodeVersion=pop\x07", end="")
show("after pop")
input("\nEnter to close")
