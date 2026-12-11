"""Can the terminal dim colour emoji? Plain prints, no Textual.

Run inside WezTerm:  uv run python spikes/emoji_dim.py
Each row: a label, text and emoji drawn one way, then `|` where the row should end (12 cells).
"""

EMOJI = "😀🔥👍"  # 3 x 2 cells
ROWS = [
    ("plain", "", EMOJI),
    ("dim fg", "\x1b[38;2;80;80;80m", EMOJI),
    ("faint", "\x1b[2m", EMOJI),
    ("faint+fg", "\x1b[2;38;2;80;80;80m", EMOJI),
    ("vs15", "\x1b[38;2;80;80;80m", "".join(c + "︎" for c in EMOJI)),
    ("vs15 pad", "\x1b[38;2;80;80;80m", "".join(c + "︎ " for c in EMOJI)),
    ("conceal", "\x1b[8m", EMOJI),
]

print("\x1b[2J\x1b[H", end="")
for name, sgr, text in ROWS:
    print(f"{name:10}abc {sgr}{text}\x1b[0m   |")
input("\nEnter to close")
