import pytest

from peyk.text.telegram_links import ChatLink, chat_link


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://T.ME/News/", ChatLink(username="News")),
        ("http://telegram.me/s/news/42?single", ChatLink(username="news", post=42)),
        ("https://t.me/c/1234/5/42", ChatLink(channel_id=1234, post=42)),
        ("https://t.me/+aB_c-d", ChatLink(invite="aB_c-d")),
        ("https://t.me/joinchat/AbC", ChatLink(invite="AbC")),
        ("tg://resolve?domain=news&post=42", ChatLink(username="news", post=42)),
        ("https://t.me.example.org/news", None),
        ("https://t.me@other.org/news", None),
        ("https://t.me/share/url?url=example.com", None),
        ("https://t.me/proxy?server=host", None),
        ("https://t.me/examplebot?start=payload", None),
        ("https://t.me/+123456789", None),
        ("https://t.me/news/2147483648", None),
        ("tg://resolve?domain=news&start=payload", None),
    ],
)
def test_chat_link(url, expected):
    assert chat_link(url) == expected
