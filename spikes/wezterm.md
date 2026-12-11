# WezTerm spike

Decides the open points before Peyk moves from Windows Terminal to WezTerm. Fill in the results,
then pick the text defaults and the picture protocol from them.

Installed here: `wezterm 20240203-110809-5046fc22` (the last stable release). Yazi reports that
pictures on Windows need the nightly; if test 2 shows nothing, install the nightly
(`winget install wez.wezterm.nightly`, or the `nightly` release on GitHub) and run it again.

## Commands (from the repository folder, in PowerShell)

```powershell
# 1. Pictures: Sixel next to iTerm2, and an animated WebP
wezterm start --cwd . -- uv run python spikes/iterm_image.py

# 2. Glyphs: flags, keycaps, box-drawing followed by a zero-width character
wezterm start --cwd . -- uv run python spikes/glyphs.py

# 3. Right-to-left, WezTerm's bidi off (default) and on
wezterm start --cwd . -- uv run python spikes/rtl_variants.py
wezterm --config bidi_enabled=true start --cwd . -- uv run python spikes/rtl_variants.py

# 4. Peyk itself, each rtl mode in turn (set [text] rtl / lam_alef in config.toml)
wezterm start --cwd . -- uv run peyk --demo
```

Run 1 to 3 in Windows Terminal as well, to compare.

## Results

| # | Check | WezTerm stable | WezTerm nightly |
|---|---|---|---|
| 1a | Sixel shows; banding/dither visible on the gradient | **No.** Nothing drawn, and the terminal does not report Sixel, so Peyk falls back to blocks | |
| 1b | iTerm2 PNG shows; soft edge around the hole is smooth | **Yes**, smooth alpha. But the cursor moves down only one row after it, so text printed next overwrites the picture: place pictures with absolute positions and `doNotMoveCursor=1` | |
| 1c | Animated WebP moves | **Yes** | |
| 2a | Flags show as flags, bars line up | **Yes** | |
| 2b | Keycaps show, bars line up | **No:** drawn 1 cell wide, Peyk counts 2. Keep a keycap workaround | |
| 2c | `box+zwsp` row not shifted | **Yes**, not shifted | |
| 3a | bidi off: which variant joins letters correctly (0–8) | 1, 2 (Peyk's `reorder`), 5, 6, 8. Variant 0 reads backwards | |
| 3b | bidi off: lam-alef forms one ligature (variants 3–7) | The plain reorder (1, 2) already draws the ligature, so `lam_alef = "font"` works. ZWJ/CGJ (3, 4, 7) break it | |
| 3c | bidi off: variant 8 (presentation forms) looks clean | **Yes** | |
| 3d | bidi on: variant 0 (raw text) reads correctly | Each word reads right, but the word order is reversed across the `\|` separators, which is the cross-pane problem. Peyk's reordered rows 1–8 are reversed back to wrong. **Keep bidi off** | |
| 4a | Demo: Persian chat name and Persian message on one row stay in their panes | The chat list draws correctly in `reorder` mode, but some rows (Hebrew `דנה`, the long Persian group name, `Reza: پیام…`) are wider or narrower than Peyk thinks: they push past the left border and break the right pane's border. Cell widths need checking (tatweel stretch, zero-width breaks) | |
| 4b | Demo: palette and background colour picked up (also with opacity < 1) | No: ConPTY blocks `OSC 11` | **Yes**, also with `window_background_opacity=0.8` |
| 4c | Demo: Persian layout, `Ctrl+D` / `Ctrl+U` scroll | | |
| 4d | Demo: `Ctrl+Enter` makes a new line while writing | | |
| 4e | Demo: mouse drag selects the right part of a Persian message | | |
| 4f | Demo: frames without the blank side columns (edit `.frame` padding in `theme.tcss`) | Not needed: kept for both terminals (see Decision) | |

## Why the stable build falls short: its ConPTY

WezTerm runs programs on Windows through ConPTY, the Windows console layer, and ships its own copy
(`OpenConsole.exe` and `conpty.dll` in its folder). The stable build's copy dates from February
2024, before Windows Terminal 1.22 rewrote ConPTY. `spikes/probe.py` shows what gets through:

| Question | Answered? |
|---|---|
| Primary device attributes | Answered by ConPTY itself, without Sixel (`4`): no Sixel |
| Cell size (`CSI 16 t`) | No answer. WezTerm's real cell is 10x22; the guess is 10x20 |
| Background colour (`OSC 11`) | No answer, so the `terminal` theme falls back to named colours |
| `TERM_PROGRAM=WezTerm`, `WEZTERM_PANE` | Yes |

Workarounds now in Peyk:

- iTerm2 pictures with the cursor shown while they are written. The old ConPTY forwards a cursor
  move only while the cursor is visible, and Textual hides it, so pictures landed where text was
  last written and were then painted over (`spikes/iterm_hidden_cursor.py`).
- The cell size comes from `wezterm cli --no-auto-start list --format json`, which reports each
  pane's size in pixels.

Ruled out on the way, each with a spike that drew pictures without Textual: the size of a
picture (145 KB in one sequence works), the alternate screen, synchronized output, coloured cells
under the picture, and text changing on the same rows. Only the hidden cursor mattered.

Not solved in the stable build: on rows that are repainted (the clocks in the chat list), the
pane borders lose cells or move. ConPTY repaints with relative cursor moves and its own idea of
character widths, and WezTerm disagrees with it on some Persian/Hebrew rows. Windows Terminal,
with the new ConPTY, does not show this, and neither does WezTerm's nightly (below).

## End-to-end, stable build, branch `feature/wezterm`

Driven from outside: `wezterm cli send-text --no-paste` for keys and `wezterm cli get-text` to
read the screen, against a separate WezTerm started for the test (its own socket,
`gui-sock-<pid>`), with window captures for pictures. Start it without `NO_COLOR` in the
environment, or Peyk goes colourless.

| Feature | Result |
|---|---|
| Start, chat list, find a chat (`/`), open (`Enter`) | Works |
| Pictures between messages (iTerm2) | Sharp, right place, right proportions |
| `p` full-screen viewer, `h` previous | Works, sharp |
| `s` stickers | Sharp, smooth transparent edges |
| `g` GIFs, `m` shared media grid | Work, sharp thumbnails. Behind the media grid the main screen is blank, not dimmed: compare with Windows Terminal |
| Writing Persian, `Enter` sends | Sent, shown in order in the chat and the list |
| `F1`, `:`, `+`, `Ctrl+U`, `Ctrl+D`, `Esc` | Work |
| Pane and popup borders | **Broken on repainted rows** (see above): stable build only, as far as known |
| Persian-layout keys (physical-key mapping) | Not tested: `send-text` cannot press physical keys |

## Nightly build (`20261206-155656-c2c5f3ed`)

It ships ConPTY 1.22.2502 (`OpenConsole.exe`, `conpty.dll`), the generation Windows Terminal 1.22
uses. `spikes/probe.py` under it: Sixel is reported (`4`), the cell size (10x22), the background
colour and `XTVERSION` all get through, and Peyk reads the real palette.

| Check | Nightly | Stable, same conditions |
|---|---|---|
| Pane borders, demo after a minute of repaints and chats moving (`borders.py`: every pane row starts and ends with a border and has `││`) | **39/39 rows** | 35/39, with a stray `ה` |
| Popup edge (`F1`, stickers), pixel scan of the cyan border per row | 31/31 rows at the same x | Broken |
| Pictures between messages, `p` viewer with `h`, stickers, media grid | Sharp, right place and size | The same, with Peyk's workarounds |
| Writing `سلام 🇮🇷 ❤️ لا کتاب‌ها` | Right to left, a real flag, lam-alef as one letter | The flag as `IR` |
| `F1`, `:`, `+`, `Ctrl+U`, `Ctrl+D`, `Esc` | Work | Work |
| Animated WebP (`iterm_image.py`) | Plays, but earlier frames stay under transparent parts | Plays cleanly |

Fixed in Peyk on the way:

- Behind the shared-media grid the main screen was blank with the `terminal` theme, in every
  terminal: `MediaBrowser` was missing from the `:ansi` rule in `theme.tcss` that leaves popup
  backdrops to the terminal. Not a WezTerm problem.
- WezTerm started from a Windows Terminal tab inherits `WT_SESSION`. `TERM_PROGRAM=WezTerm` wins.
  Not checked the other way round (Windows Terminal started from a WezTerm tab, which would pass
  on `TERM_PROGRAM=WezTerm`).

### Character widths

Each sample printed at column 1, then `X`, then `Y` at column 11; the gap in `get-text` gives the
width the terminal used (nightly, through ConPTY). rich's latest table (Unicode 17) is what Textual
and Peyk measure with.

| Sample | WezTerm | rich, latest | rich, Unicode 9 |
|---|---|---|---|
| Narrow + U+FE0F: `☀️ ❤️ ✔️ ☺️` | Broken: the `X` after it is lost | 2 | 2 |
| Wide in the BMP: `☔ ⌚ ⭐` | 2 | 2 | 2 |
| Emoji by version: 😀 🤣 (8–9), 🧑 🥰 🫠 🫆 (10–16) | 2 | 2 | 1 from 🧑 on |
| Skin tone 👍🏽, ZWJ family, flag 🇮🇷 | 2 | 2 | 2 |
| Keycap `1️⃣` | 1 | 2 | 2 |
| `é`, `الله` | 1, 4 | 1, 4 | 1, 4 |

So rich's latest table is right except for a narrow character with U+FE0F (WezTerm draws one cell,
ConPTY counts two) and keycaps. An older table (WezTerm's own `unicode_version` is 9) would get the
newer emoji wrong. In WezTerm, `terminal.narrow_emoji()` makes rich count such an emoji as one cell
and leaves U+FE0F out of what Textual writes, so Textual, ConPTY and WezTerm agree everywhere,
whatever `rtl` mode, and also for text that never goes through Peyk's bidi engine (titles,
reactions, which `format.emoji` gives U+FE0F on purpose). Keycaps then count one cell as well.
Before this, `rtl = "off"` showed the `Sunny, 24 °C ☀️` row in the chat list one cell short.

Still open (by hand):

- Persian-layout keys (physical keys): `send-text` cannot press them.
- Mouse drag selection on Persian text.

## Animation (`animation_formats.py`)

Telegram GIFs are MP4 (H.264), animated stickers TGS (gzipped Lottie) and video stickers WebM
(VP9, with alpha). Peyk decodes them (PyAV with `libvpx-vp9` for the alpha, rlottie-python for
Lottie) and writes them back for WezTerm to play:

| Written as | Over transparency in the nightly | Size, a 61-frame sticker at 160 px |
|---|---|---|
| Animated WebP | Earlier frames stay under the clear parts | 148 KB |
| Animated WebP, every frame a keyframe (`kmin=kmax=1`) | Clean | 153 KB |
| APNG, `disposal=1`, `blend=0` | Clean | 421 KB |
| GIF, `disposal=2` | Clean, but 256 colours and on/off alpha | |

WezTerm draws a WebP frame of changes over the last one, so a part that turned clear keeps
what was there; a keyframe replaces the whole picture. Peyk writes every animation as WebP,
keyframes only when it has clear parts, with the transparency at `alpha_quality=60`.

First version, measured on a real account's 37 stickers and GIFs (APNG for clear ones, decoded
at full size): 9 s of processor time, 1.1 to 1.7 MB per Lottie sticker, and a screen of
stickers over 20 MB through ConPTY. The pickers lagged and some pictures never came: the
picture layer waited for every animation before writing anything, and started over whenever
one arrived. Now: frames made smaller by FFmpeg while decoding, 20 frames a second at most,
4.7 s and 5 MB for the same 37; still pictures are written at once and each animation follows
when it is made (two at a time, the latest asked for first); own stickers' animations are kept
on disk. The event loop stalls 20 ms at most meanwhile.

Cells under a playing picture are left blank: a still frame drawn in blocks there showed
through where later frames are clear.

Checked in the nightly: the `g` picker, the `s` picker's Moving set (Lottie and WebM) and a GIF
and a sticker in Photo Club all play. Moving the selection in a picker writes only the two cells
again.

## Fading emoji on the quiet side

`spikes/emoji_dim.py` prints emoji after a dim text colour, the faint attribute (`SGR 2`), U+FE0E
and conceal. Colour emoji ignore the text colour and U+FE0E everywhere. Faint dims them by about a
quarter, but only when the emoji font is named in `config.font`, and in each `font_rules` entry
for `intensity = 'Half'`. Through WezTerm's own fallback, which is where emoji come from when no
emoji font is named, they stay bright. Peyk draws emoji on the quiet side faint and without a
colour of their own (Textual would turn faint plus a colour into a blended colour).

## Decision

- Picture protocol in WezTerm: iTerm2 (`[images] mode = "auto"` picks it).
- Default `rtl` / `lam_alef` in WezTerm: `reorder` and `font` (`lam_alef = "auto"`); WezTerm's
  own `bidi_enabled` stays off.
- Workarounds kept for Windows Terminal only: flags as letters, and emoji with U+FE0F as two
  cells. Keycaps stay digits in both. The `.frame` padding and the leading zero-width break that
  is dropped after a border stay in both: harmless in WezTerm, and one less difference.
- Build: the **nightly**. The stable build's ConPTY breaks pane borders, which Peyk cannot fix.
