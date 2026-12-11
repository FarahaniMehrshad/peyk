import pytest

from peyk.text.sanitize import sanitize, sanitize_line, sanitize_map


@pytest.mark.parametrize(
    "payload", ["\x1b[31mred", "\x1b]0;title\x07", "\x9b31m", "\x1bP0q\x1b\\", "a\x00b\x7f"]
)
def test_escape_sequences_lose_their_introducers(payload):
    assert all(ord(c) >= 32 and not 0x7F <= ord(c) <= 0x9F for c in sanitize(payload))


def test_useful_characters_survive():
    assert sanitize("می\u200cخواهم 👨\u200d👩\u200d👧") == "می\u200cخواهم 👨\u200d👩\u200d👧"


def test_newlines_tabs_and_surrogates():
    assert sanitize("a\r\nb\rc\td\u2028e") == "a\nb\nc    d\ne"
    assert sanitize("x\ud800y") == "xy"


def test_single_line():
    assert sanitize_line(" a\nb\x1b ") == "a b"


def test_styled_letters_and_digits_become_plain():
    assert sanitize("\U0001d7de\U0001d7d9 \U0001d400\U0001d5ba\U0001d6c2") == "61 Aaα"
    clean, where = sanitize_map("x\U0001d7de\U0001d401y")
    assert clean == "x6By"
    assert where == [0, 1, 2, 3, 4]
