"""Make untrusted text safe to write to a terminal."""

from __future__ import annotations

from unicodedata import category, normalize

# Mathematical Alphanumeric Symbols: styled letters and digits (𝐀, 𝘢, 𝟞) that names written
# in "fancy fonts" use. Few terminal fonts have them, so WezTerm draws placeholders and warns.
MATH_ALPHANUMERICS = range(0x1D400, 0x1D800)


def sanitize_map(text: str) -> tuple[str, list[int]]:
    """Sanitized text, and for each index of `text` (and its end) where it went."""
    out: list[str] = []
    where: list[int] = []
    length = 0
    for i, char in enumerate(text):
        where.append(length)
        if char == "\r":
            char = "" if text[i + 1 : i + 2] == "\n" else "\n"
        elif char == "\t":
            char = "    "
        elif category(char) in ("Zl", "Zp"):
            char = "\n"
        elif char != "\n" and category(char) in ("Cc", "Cs"):
            char = ""
        elif ord(char) in MATH_ALPHANUMERICS:
            char = normalize("NFKC", char)  # always one plain character, so offsets hold
        out.append(char)
        length += len(char)
    where.append(length)
    return "".join(out), where


def sanitize(text: str) -> str:
    """Drop control characters (so no escape sequences survive) and lone surrogates.

    Format characters such as ZWNJ and ZWJ are kept: Persian and emoji need them.
    Bidi controls are consumed by the layout engine rather than the terminal.
    Styled mathematical letters and digits become plain ones: `𝟞` reads `6`.
    """
    return sanitize_map(text)[0]


def sanitize_line(text: str) -> str:
    """Single-line variant for names and titles."""
    return " ".join(sanitize(text).split("\n")).strip()
