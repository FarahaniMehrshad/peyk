"""File names from strangers, saving, opening, and pictures."""

import base64
import io
import json
import random
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
import rich.cells
from PIL import Image

from peyk import files, images
from peyk.__main__ import _run_app
from peyk.backend import sample_files
from peyk.backend.base import BackendError, ErrorKind
from peyk.files import Sink, Source, can_open, existing, finish, safe_name
from peyk.images import Box
from peyk.models import Media
from peyk.platform import opener, terminal
from peyk.platform.graphics import Graphics, detect
from peyk.platform.opener import CannotOpen

SENT = datetime(2026, 11, 22, 10, 0, tzinfo=UTC)
RLO = chr(0x202E)
ZWNJ = chr(0x200C)


# -- names


@pytest.mark.parametrize(
    ("name", "safe"),
    [
        ("notes.pdf", "notes.pdf"),
        ("..\\..\\Startup\\x.bat", "x.bat"),
        ("C:/Windows/x.txt", "x.txt"),
        ("a:b.txt", "a_b.txt"),
        ("x.txt:stream", "x.txt_stream"),
        (f"photo{RLO}gpj.exe", "photogpj.exe"),
        ("a\x00b\x1b[31m.txt", "ab[31m.txt"),
        ("CON", "_CON"),
        ("nul.txt", "_nul.txt"),
        ("com1.tar.gz", "_com1.tar.gz"),
        ("report.pdf. . ", "report.pdf"),
        ("evil.exe .", "evil.exe"),
        (".hidden", "hidden"),
        ("", "file"),
        ("...", "file"),
        ("???", "___"),
        (f"می{ZWNJ}خواهم.pdf", f"می{ZWNJ}خواهم.pdf"),
        ("a" * 400 + ".jpg", "a" * files.MAX_NAME + ".jpg"),
    ],
)
def test_safe_names(name, safe):
    assert safe_name(name) == safe


def test_any_name_can_be_written(tmp_path):
    rng = random.Random(4)
    pool = [chr(i) for i in range(0, 0x250)] + [RLO, ZWNJ, "می", "😀", "..", "\\", "/", "con", "."]
    folder = tmp_path / "in"
    folder.mkdir()
    for _ in range(400):
        name = safe_name("".join(rng.choices(pool, k=rng.randint(0, 12))))
        path = folder / name
        path.write_bytes(b"x")
        assert path.resolve().parent == folder.resolve() and path.is_file(), repr(name)
        assert [p.name for p in folder.iterdir()] == [name]
        path.unlink()


def test_only_harmless_types_open():
    for name in ("a.jpg", "a.PDF", "b.mp4", "c.docx"):
        assert can_open(Path(name))
    for name in ("a.exe", "a.bat", "a.jpg.exe", "a.lnk", "a.js", "a.ps1", "a.html", "a.svg",
                 "a.url", "a.docm", "a.msi", "a.scr", "a.iso", "a", "exe"):  # fmt: skip
        assert not can_open(Path(name))


# -- saving


def saved(folder, name="a.txt", data=b"hello"):
    part = folder / "x.part"
    sink = Sink(part)
    sink.write(data)
    sink.close()
    return finish(part, name, SENT)


def test_finished_downloads_never_replace_anything(tmp_path):
    folder = tmp_path / "new" / "folder"
    first, second, third = (saved(folder) for _ in range(3))
    assert [p.name for p in (first, second, third)] == ["a.txt", "a (2).txt", "a (3).txt"]
    assert not (folder / "x.part").exists()


def test_downloads_are_marked_as_from_the_web(tmp_path):
    path = saved(tmp_path)
    zone = Path(f"{path}:Zone.Identifier")
    if sys.platform == "win32":
        assert "ZoneId=3" in zone.read_text()
    else:
        assert not zone.exists()
    assert path.read_bytes() == b"hello"


@pytest.mark.skipif(sys.platform != "linux", reason="Linux filename byte limit")
def test_long_unicode_downloads_fit_with_collision_suffix(tmp_path):
    name = safe_name("📎" * 100 + ".txt")
    before = saved(tmp_path, name)
    after = saved(tmp_path, name, b"another file")
    assert after.name.endswith(" (2).txt")
    assert before.read_bytes() == b"hello" and after.read_bytes() == b"another file"


def test_a_file_already_there_is_found(tmp_path):
    path = saved(tmp_path)
    assert existing(tmp_path, "a.txt", 5, SENT) == path
    assert existing(tmp_path, "a.txt", 6, SENT) is None
    assert existing(tmp_path, "a.txt", 5, SENT.replace(hour=11)) is None
    other = saved(tmp_path, data=b"other one")
    assert existing(tmp_path, "a.txt", 9, SENT) == other


def test_disk_trouble_is_not_network_trouble(tmp_path):
    (tmp_path / "file").write_text("x")
    with pytest.raises(BackendError) as found:
        Sink(tmp_path / "file" / "a.part")
    assert found.value.kind is ErrorKind.DISK
    with pytest.raises(BackendError) as found:
        Source(tmp_path / "missing")
    assert found.value.kind is ErrorKind.DISK


# -- opening


def test_opening(launched, tmp_path):
    opener.open_file(Path("a.jpg"))
    opener.open_link("https://example.com/?a=1&b=2")
    opener.show(tmp_path)
    opener.show(tmp_path / "a b.exe")
    if sys.platform == "win32":
        assert launched == [
            "a.jpg",
            "https://example.com/?a=1&b=2",
            f'explorer.exe "{tmp_path}"',
            f'explorer.exe /select,"{tmp_path / "a b.exe"}"',
        ]
    else:
        assert launched == [
            str(Path("a.jpg").absolute()), "https://example.com/?a=1&b=2",
            str(tmp_path), str(tmp_path),
        ]  # fmt: skip


def test_programs_and_odd_links_are_refused(launched):
    with pytest.raises(CannotOpen):
        opener.open_file(Path("a.exe"))
    for url in ("file:///C:/Windows/System32/calc.exe", "calc.exe", "javascript:alert(1)",
                "ms-x:y", "http://", "https://a b", 'https://a"b', "\\\\host\\share",
                "https://[x"):  # fmt: skip
        with pytest.raises(CannotOpen):
            opener.open_link(url)
    assert launched == []


@pytest.mark.skipif(sys.platform == "win32", reason="VTE terminal mode")
def test_vte_shapes_text_and_restores_terminal_mode(monkeypatch, capsys):
    monkeypatch.setenv("VTE_VERSION", "7600")
    monkeypatch.setenv("TERM", "xterm-256color")
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    assert terminal.rtl_mode("auto") == "shape"
    _run_app(SimpleNamespace(run=lambda: print("app", end="")), "auto")
    assert capsys.readouterr().out == "\x1b[8lapp\x1b[8h"

    _run_app(SimpleNamespace(run=lambda: print("app", end="")), "terminal")
    assert capsys.readouterr().out == "app"


# -- pictures


def jpeg(width, height, **extra):
    out = io.BytesIO()
    Image.new("RGB", (width, height), (200, 30, 40)).save(out, "JPEG", **extra)
    return out.getvalue()


def test_decoding():
    assert max(images.decode(jpeg(800, 400), 100).size) == 100
    for junk in (b"", b"nonsense", jpeg(80, 80)[:100], b"%!PS-Adobe-3.0 EPSF-3.0\n"):
        images.decode(junk, 100)  # does not raise
    assert images.decode(b"nonsense", 100) is None


def test_huge_pictures_are_not_decoded():
    out = io.BytesIO()
    Image.new("1", (12_000, 12_000)).save(out, "PNG")
    assert images.decode(out.getvalue(), 100) is None


def test_fitting():
    cell = (10, 20)
    assert images.fit(1280, 960, 36, 12, cell) == Box(32, 12)
    assert images.fit(100, 100, 36, 12, cell) == Box(10, 5)  # never larger than it is
    assert images.fit(100, 100, 36, 12, cell, grow=2) == Box(20, 10)
    assert images.fit(5000, 10, 36, 12, cell) == Box(36, 1)
    assert images.fit(10, 5000, 36, 12, cell) == Box(2, 12)
    assert images.fit(0, 10, 36, 12, cell) is None
    assert images.fit(10, 10, 1, 12, cell) is None


def test_blocks_fill_their_box():
    image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    for half in (True, False):
        rows = images.blocks(image, Box(7, 3), (1, 2, 3), half)
        assert len(rows) == 3
        assert all(sum(s.cell_length for s in row) == 7 for row in rows)
        assert rows[0][0].style.bgcolor.triplet == (1, 2, 3)  # the background shows through
    assert "▀" not in "".join(s.text for row in rows for s in row)


def test_sixels():
    data = images.sixel(Image.new("RGB", (50, 50)), Box(5, 3), (10, 20), (0, 0, 0), 0, 3)
    part = images.sixel(Image.new("RGB", (50, 50)), Box(5, 3), (10, 20), (0, 0, 0), 1, 2)
    assert data.startswith("\x1bP") and data.endswith("\x1b\\")
    assert "50;60" in data and "50;20" in part


def iterm_parts(data: str) -> tuple[dict[str, str], Image.Image]:
    assert data.startswith("\x1b]1337;File=") and data.endswith("\x07")
    header, payload = data[len("\x1b]1337;File=") : -1].split(":", 1)
    fields = dict(field.split("=") for field in header.split(";"))
    raw = base64.b64decode(payload)
    assert int(fields["size"]) == len(raw)
    return fields, Image.open(io.BytesIO(raw))


def test_iterm_pictures():
    picture = Image.new("RGB", (50, 60), (200, 10, 10))
    fields, whole = iterm_parts(images.iterm(picture, Box(5, 3), (0, 0, 0), 0, 3))
    assert fields["width"] == "5" and fields["height"] == "3"
    assert fields["doNotMoveCursor"] == "1" and fields["preserveAspectRatio"] == "0"
    assert whole.format == "JPEG" and whole.size == (50, 60)
    fields, part = iterm_parts(images.iterm(picture, Box(5, 3), (0, 0, 0), 1, 2))
    assert fields["height"] == "1" and part.size == (50, 20)  # the middle third


def test_iterm_pictures_keep_their_transparency():
    picture = Image.new("RGBA", (40, 40), (0, 0, 0, 0))
    picture.paste((255, 0, 0, 255), (0, 0, 20, 40))
    _, kept = iterm_parts(images.iterm(picture, Box(4, 2), None, 0, 2))
    assert kept.format == "PNG" and kept.mode == "RGBA"
    assert sorted(kept.getchannel("A").getextrema()) == [0, 255]
    _, flat = iterm_parts(images.iterm(picture, Box(4, 2), (0, 0, 0), 0, 2))
    assert flat.format == "JPEG"  # blended into a known background


def test_photos_lose_their_metadata(tmp_path):
    exif = Image.Exif()
    exif[0x010F] = "SecretCamera"
    exif[0x0112] = 6  # turned on its side
    path = tmp_path / "a.jpg"
    path.write_bytes(jpeg(4000, 1000, exif=exif))
    data = images.as_photo(path)
    assert b"SecretCamera" not in data and not Image.open(io.BytesIO(data)).getexif()
    assert Image.open(io.BytesIO(data)).size == (640, 2560)


def test_what_cannot_be_a_photo(tmp_path):
    long, junk = tmp_path / "long.jpg", tmp_path / "junk.jpg"
    long.write_bytes(jpeg(2100, 100))
    junk.write_bytes(b"junk")
    assert images.as_photo(long) is images.as_photo(junk) is None
    assert images.is_photo(long) and not images.is_photo(tmp_path / "a.gif")


def test_sample_pictures_decode():
    for kind, size in (("photo", (300, 200)), ("sticker", (512, 512))):
        media = Media(kind, "", 1, picture=True, width=size[0], height=size[1])
        assert images.decode(sample_files.picture(media), 512).size == size


def test_graphics_settings(monkeypatch):
    monkeypatch.delenv("WT_SESSION", raising=False)
    assert detect("off") == Graphics(on=False)
    assert detect("blocks") == Graphics()
    monkeypatch.setenv("WT_SESSION", "1")
    assert detect("blocks") == Graphics(half=False)
    monkeypatch.setenv("TERM_PROGRAM", "WezTerm")  # started from a Windows Terminal tab
    assert detect("blocks") == Graphics()


def no_answer():
    raise OSError("the terminal did not answer")


def test_wezterm_gets_iterm_pictures(monkeypatch):
    monkeypatch.setattr("textual_image._terminal.probe_terminal", no_answer)
    monkeypatch.delenv("WT_SESSION", raising=False)
    monkeypatch.setenv("TERM_PROGRAM", "WezTerm")
    assert detect("auto") == Graphics(iterm=True, half=False)
    assert detect("auto").sharp
    assert detect("blocks") == Graphics()  # asked for
    monkeypatch.setenv("TERM_PROGRAM", "vscode")
    assert not detect("auto").sharp
    assert detect("iterm").iterm


def test_wezterm_says_its_cell_size(monkeypatch):
    panes = [{"pane_id": 3, "size": {"rows": 42, "cols": 140, "pixel_width": 1400,
                                     "pixel_height": 924}}]  # fmt: skip
    asked = []

    def run(command, **options):
        asked.append(command)
        return SimpleNamespace(stdout=json.dumps(panes).encode())

    monkeypatch.setattr(terminal.subprocess, "run", run)
    assert terminal.wezterm_cell() is None and not asked  # not inside WezTerm
    monkeypatch.setenv("WEZTERM_PANE", "3")
    monkeypatch.setenv("WEZTERM_EXECUTABLE_DIR", "C:/WezTerm")
    assert terminal.wezterm_cell() == (10, 22)
    assert "--no-auto-start" in asked[0]  # never starts a server of its own
    monkeypatch.setenv("WEZTERM_PANE", "4")
    assert terminal.wezterm_cell() is None
    monkeypatch.setattr(terminal.subprocess, "run", lambda command, **options: no_answer())
    assert terminal.wezterm_cell() is None


def test_wezterm_cell_size_wins(monkeypatch):
    monkeypatch.setattr("textual_image._terminal.probe_terminal", no_answer)
    monkeypatch.setattr("peyk.platform.graphics.wezterm_cell", lambda: (10, 22))
    monkeypatch.setenv("TERM_PROGRAM", "WezTerm")
    assert detect("auto") == Graphics(iterm=True, cell=(10, 22), half=False)


def test_lam_alef_follows_the_terminal(monkeypatch):
    monkeypatch.setenv("TERM_PROGRAM", "WezTerm")
    assert terminal.lam_alef("auto") == "font" and terminal.lam_alef("split") == "split"
    monkeypatch.delenv("TERM_PROGRAM")
    assert terminal.lam_alef("auto") == "stretch"


def test_drawn_without_vs16_after_narrow_characters():
    widened = rich.cells.load_cell_table().narrow_to_wide
    text = "☀️ ❤️‍🔥 1️⃣ 😀️ x️"
    assert terminal.without_vs16(text, widened) == "☀ ❤‍🔥 1⃣ 😀️ x️"
    assert terminal.without_vs16("plain", widened) == "plain"


@pytest.mark.skipif(sys.platform != "win32", reason="Textual's Windows driver")
def test_narrow_emoji_only_in_wezterm(monkeypatch):
    from textual.drivers.windows_driver import WindowsDriver

    monkeypatch.setattr(rich.cells, "load_cell_table", rich.cells.load_cell_table)
    monkeypatch.setattr(WindowsDriver, "write", WindowsDriver.write)
    real = WindowsDriver.write
    terminal.narrow_emoji()
    assert WindowsDriver.write is real and rich.cells.cell_len("☀️") == 2
    monkeypatch.setenv("TERM_PROGRAM", "WezTerm")
    try:
        terminal.narrow_emoji()
        patched = WindowsDriver.write
        terminal.narrow_emoji()
        assert WindowsDriver.write is patched  # once only
        assert rich.cells.cell_len("☀️ ❤️") == 3
        written = []
        driver = SimpleNamespace(_writer_thread=SimpleNamespace(write=written.append))
        WindowsDriver.write(driver, "☀️ 😀")
        assert written == ["☀ 😀"]
    finally:
        rich.cells.cached_cell_len.cache_clear()


def test_paste_image_temp_file():
    data = jpeg(32, 24)
    path = files.save_paste_image(data)
    assert path.name == "clipboard.png" and path.read_bytes() == data
    assert path.parent.name.startswith("peyk-paste-")
    files.drop_paste(path)
    assert not path.exists() and not path.parent.exists()
    files.drop_paste(Path("C:/Windows/notepad.exe"))  # not ours: left alone
