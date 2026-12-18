# 📬 Peyk

A Telegram client for the Windows terminal, used from the keyboard. No WSL, no compiler.

![Windows 10 and 11](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4)
![Keyboard first](https://img.shields.io/badge/keyboard-vim--style-111111)
![No WSL required](https://img.shields.io/badge/WSL-not%20required-2ea44f)
![No compiler required](https://img.shields.io/badge/compiler-not%20required-2ea44f)
![MIT licence](https://img.shields.io/badge/license-MIT-blue)

[Compared with Telegram](#peyk-next-to-telegram) · [Themes](#themes) · [Install](#install) · [Keys](#keys) · [Ghost mode](#ghost-mode) · [Details](#details) · [Right to left](#persian-arabic-and-hebrew)

![A group chat in Peyk, next to the chat list](docs/chat.png)

> 🖼️ Made-up chats, written in English for these pictures. Persian, Arabic and Hebrew work the same.

## ✨ Peyk next to Telegram

The everyday Telegram client, in the terminal. ✅ means it is there.

| | Telegram | Peyk |
|---|:---:|:---:|
| Private chats, groups, channels, bots, Saved Messages | ✅ | ✅ |
| Folders, archive, mute, pin a chat, mark read, typing | ✅ | ✅ |
| Several chats open at once | | ✅ tabs |
| Write, reply, edit, delete, copy, forward | ✅ | ✅ |
| Bold, italic, strike, code, spoilers, links | ✅ | ✅ |
| Reactions, pinned messages, channel comments | ✅ | ✅ |
| Buttons on messages and on a bot's keyboard | ✅ | ✅ |
| A send that failed is tried again, never twice | ✅ | ✅ |
| Photos in the chat, a full-window viewer, spoilers kept covered | ✅ | ✅ |
| Stickers, GIFs, voice messages, files, shared media | ✅ | ✅ |
| Stickers and GIFs that move | ✅ | ✅ in WezTerm |
| Search chats, messages, and people | ✅ | ✅ |
| Windows notifications | ✅ | ✅ |
| Persian, Arabic and Hebrew | ✅ | ✅ |
| Proxy | ✅ | ✅ |
| Colours | ✅ | ✅ themes, or the terminal's own |
| Vim keys, a command bar, keys by physical position | | ✅ |
| Read a chat with no second tick | | ✅ ghost mode |
| More than one account | ✅ | — |
| Secret chats | ✅ | — |
| Voice and video calls | ✅ | — |
| Stories | ✅ | — | |

![A photo, a sticker, a GIF, a voice message and a covered spoiler](docs/pictures.png)

> A photo, a sticker, a GIF, a voice message and a spoiler, in one chat.

![The sticker picker: packs on the left, a grid of stickers on the right](docs/stickers.png)

> Sticker packs, with the one you last used already open.

## 🎨 Themes

`:theme` inside Peyk, or `theme` under `[appearance]` in `config.toml`, switches the colours.
The picture is the same chat in every theme that ships with Peyk.

![The same chat in each bundled theme](docs/themes.png)

`github-dark-terminal` is not in that grid. It keeps the terminal's own background, including a
see-through one, and a flat picture cannot show the desktop behind it. In the light themes,
coloured text is a little darker than the original palettes, so that it can be read. Your own
`*.json` files go in the themes folder next to `config.toml` (same shape as the bundled ones);
`"background": "terminal"` in one keeps the terminal's own background. `:theme` lists them
(`j`/`k` move, Enter chooses).

## 📦 Install

You need Windows 10 or 11 and a terminal.

| Terminal | Pictures |
|---|---|
| [WezTerm](https://wezterm.org) nightly | Sharpest: full colour, real transparency, flags as flags |
| [Windows Terminal](https://aka.ms/terminal) 1.22 or later | Sharp (Sixel) |

Python is not needed: uv brings its own.

> 🌙 **Use WezTerm's nightly build.** The last stable release, from 2024, comes with an old Windows console layer that breaks the frames of Peyk's panes. Download `WezTerm-nightly-setup.exe`, or the `.zip` to run it without installing, from the [nightly release](https://github.com/wezterm/wezterm/releases/tag/nightly). winget's `wez.wezterm.nightly` often fails with "Installer hash does not match": the build changes every night.

1. **Install [uv](https://docs.astral.sh/uv/)** in PowerShell:

   ```powershell
   powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
   ```

2. **Install Peyk**, then open a new terminal:

   ```powershell
   uv tool install git+https://github.com/FarahaniMehrshad/peyk
   ```

   If `peyk` is then not found, run `uv tool update-shell` and open a new terminal again.

3. **Look around** with `peyk --demo`. Everything works on made-up chats, and nothing is sent anywhere.

4. **Get API keys** when you want your own chats. Telegram wants every app to have its own: sign in at <https://my.telegram.org>, open "API development tools", and create an app (any name and short name will do). Keep the page open: you need its `api_id` and `api_hash`.

5. **Run `peyk`.** It asks for the two keys (and a proxy, if you need one), then your phone number, the login code Telegram sends you, and your password if you set one.

The first start after installing takes a few seconds longer.

| | |
|---|---|
| 🔄 Update | `uv tool upgrade peyk` |
| 🗑️ Remove | `uv tool uninstall peyk` |

Your settings and login stay (see [Where things are](#where-things-are)), so log out first (`L`) if you want them gone.

## ⌨️ Keys

`j` and `k` move through the chats, `Enter` opens one, `i` starts writing and `Enter` sends.
`Esc` stops writing, `h` goes back to the list, `q` quits. In a chat, `j` and `k` select a message
to reply to (`r`), react to (`+`), open (`o`) and so on. `F1` lists every key, and `:` opens the
command bar, where typing shows what there is. `:ghost` is [ghost mode](#ghost-mode).
`:sweep` clears chats that have been quiet for years.

| Key | Action |
|---|---|
| `j` `k`, arrows | move in the list, or select a message |
| `J` `K`, PgDn PgUp, `Ctrl+D` `Ctrl+U` | ten chats, or scroll ten lines |
| `G`, End | last chat, or newest message |
| `h` `l` | go to the list, or to the conversation |
| `Enter` | open the chat, or deselect the message |
| `0`-`9` | folder (in the list) or tab (in a conversation) |
| `Tab` `Shift+Tab` | next, previous tab |
| `x` `X` | close this tab, close the others |
| `f` | fullscreen |
| `i` `r` `e` | write, reply to the selected message, edit it (or your last one) |
| `d` `y` | delete (asks first), copy |
| Mouse drag, `Ctrl+C` or `y` | highlight and copy part of a message |
| `+` | react to the selected message, or take it back |
| `b` | choose a button on the selected message or on the bot's reply keyboard |
| `F` | forward the selected message |
| `u` | go to the message the selected reply answers |
| `Ctrl+O` | back to where you were before going to a reply, a pinned message or a search result |
| `P` | go to the pinned message; again for older ones |
| `c` | mute, archive, pin, mark, open settings or leave |
| `I` or `:profile` | view the selected chat's profile. Use `:sender` for the author of a selected message |
| `y` in a profile | copy the primary `@username` when available |
| `o` `p` `m` `a` | open the file or link, show the picture, shared media, send a file |
| `s` `g` | send a sticker, a GIF |
| `v` | record a voice message (`o` plays one) |
| `/` `?` `@` | find chats, messages, people in this chat and what they wrote |
| `:` `F1` | command bar, all keys |
| `L` `q` | log out, quit |

They work on any keyboard layout: Peyk looks at the physical key.

Change them in `config.toml`, as printed on a US keyboard:

```toml
[keys]
react = "-"
find_chat = "ctrl+f"
logout = ""          # no key
```

The actions: `down` `up` `page_down` `page_up` `newest` `focus_list` `focus_chat` `open` `next_tab`
`previous_tab` `close_tab` `close_others` `fullscreen` `deselect` `write` `reply` `edit` `delete`
`copy` `react` `forward` `replied_to` `back` `pinned` `chat_menu` `profile` `open_media` `preview`
`shared_media` `attach` `stickers` `gifs` `voice` `find_chat` `find_message` `find_sender`
`command` `help` `quit` `logout`. If two have the same key, or one is not a key, Peyk says so and
does not start. Arrows, PgUp, PgDn, `Ctrl+D`, `Ctrl+U`, End and `Ctrl+Q` always work; digits are
for folders and tabs.

Letters typed quickly in a row can press a key instead, like vim's `inoremap jj <Esc>`:

```toml
[maps]
jj = "esc"           # stop writing
jk = "enter"         # send
```

Or inside Peyk, as in vim: `:map jj <Esc>` (or `:map jj esc`) makes one at once and keeps it in
`config.toml`, `:unmap jj` forgets it, `:map jj` tells what it does, and `:map` alone lists them all.

They work in every text box but the command bar, and leave no trace of the letters. A second
between them and they stay letters, so `hajj` typed slowly is safe. They can stand for `esc`,
`enter`, `ctrl+j` (new line), `backspace`, `delete`, the arrows, `home`, `end`, `ctrl+w`,
`ctrl+u`, `ctrl+k`, `ctrl+z` and `ctrl+y`. They match what you type, so with a Persian layout
write the Persian letters (`"تت" = "esc"`).

> A chat is marked read only while it is open, the terminal has focus, and the message is on screen. [Ghost mode](#ghost-mode) holds that receipt until you send, with an exception for broadcast channels.

## 👻 Ghost mode

Read the whole chat. They still see one tick.

`:ghost` turns it on. The status bar says **GHOST**. In private chats and groups, scrolling, opening a picture, or jumping to a reply leaves the unread mark on your side and the sender still sees one tick. Broadcast channels mark visible posts as read as usual.

Send a message in that chat and the lights come on. Everything you saw there is marked read at once, and the second ticks go out together, as if you had been reading in the open. A chat you only looked at stays dark until you send in that one too.

| | Ghost off | Ghost on |
|---|---|---|
| Open a private chat or group | They see ✓✓ | They still see ✓ |
| Unread badge | Clears when the message is on screen | Stays, until you send |
| Send a message | Already read | Everything you saw in this chat gets ✓✓ |
| Another chat you only opened | — | Still no second tick |

`:ghost` switches it. `:ghost on` and `:ghost off` set it. The choice is kept for next time:

```toml
[privacy]
ghost = true
```

Turn it off and the chat you have open is marked read, the same way reading normally works.

## 📖 Details

### ✍️ Writing

`Enter` sends, `Ctrl+Enter` or `Ctrl+J` starts a new line, `Esc` stops writing and keeps the text.
While you are writing, `?` is a question mark. On a Persian layout that key types `؟`.
Outside writing, the same key searches messages.
Every chat has its own draft until you quit. `**bold**`, `__italic__`, `~~strike~~`, `` `code` ``,
```` ```block``` ````, `||spoiler||` and `[text](https://...)` become formatting; set
`formatting = false` under `[text]` to send them as typed.

A message that cannot be sent stays in the chat, marked `!`. After network trouble Peyk tries again
by itself, never sending twice. If Telegram refuses it, select it: `Enter` tries again, `e` takes it
back for editing, `d` discards it. Quitting warns you; unsent messages and drafts are not kept.

### 😄 Reactions and typing

`+` on a selected message shows the reactions that this chat allows, your favourites first: `1`-`9`
gives one of the first nine, or move and press `Enter`. Choosing yours again takes it back. Yours are
highlighted under the message. Custom emoji are shown as the ordinary emoji they stand for.

Who is typing shows in the list and above the compose box. Others see when you type, unless you set
`typing = false` under `[privacy]` in `config.toml`.

### 📌 Forwarding, pinning, managing chats

`F` on a selected message asks where to (Saved Messages first, then your chats, or type a name),
then whether to keep the sender's name. Trying again after a failure never forwards twice.

A chat's newest pinned message shows above its messages; `P` or a click goes to it, and the bar then
shows the next older one. `:pin` pins the selected message: in a private chat for both of you or
only for you, in a group with or without telling the members. `:unpin` unpins the selected message,
or the one in the bar.

`c` acts on the chat selected in the list, or the open one: mute it (1 hour, 8 hours, 2 days or
until you unmute it), archive it (the Archive tab shows it), pin it to the top, or mark it read or
unread. On a group or channel, `e` opens settings and `l` asks before you leave.
Use `j` and `k` to move through settings, Enter to edit, and Esc to close. Telegram
enforces your admin permissions. `y` confirms leaving and removes the chat
from the list. `n` or `Esc` cancels. A private chat or Saved Messages has no leave.

`:sweep` deletes chats whose last message is more than 1, 2 or 3 years old. `:sweep 4` uses
another number of years. It asks whether that is only for you or for everyone, then lists every
matching chat and the date of its last message. `j` and `k` scroll that list, `y` deletes, `n` or
`Esc` cancels. Groups and channels are left as well, so they do not come back. Saved Messages is
never included.

### 🔔 Notifications

New messages are announced by Windows, one notification per chat, except in muted chats and in the
chat you are looking at. A click opens the chat. They disappear when you read the chat anywhere,
when the message is deleted, and when Peyk ends. Under `[notifications]`, `show_content = false`
hides what was written and `enabled = false` turns them off. `:notifications off` and
`:notifications on` turn them off and on at once, and save that in `config.toml`; only that line
changes. Windows only shows them from senders it knows, so Peyk registers its name for your account
(`HKCU\Software\Classes\AppUserModelId\Peyk.Telegram`); logging out or `:notifications off` removes
that.

### 🔎 Searching

`?` searches this chat, or all chats from the list; `Tab` switches. `Enter` goes to the message, and
`G` returns to the newest. Persian and Arabic spellings of the same letter match when finding chats.

### 📎 Files, stickers and GIFs

`o` downloads a file and opens it (`o` again stops the download), or opens a link; clicking a link
opens it too. Files go to `Downloads\Peyk` (`:downloads` shows it), are never replaced, and are
marked as coming from the web. Only types that show something are opened; programs, scripts and the
like are shown in their folder. A link whose text hides where it goes is shown first.

Click a Telegram chat link like `t.me/channel` or press `o` to open it in Peyk.
Post links like `t.me/channel/42` jump to the message. Press `Ctrl+O` to go back.
Private posts and invites work when Telegram allows access. Peyk never joins a chat
automatically. Only `http` and `https` links can open in the browser.

`m` opens shared media for the chat: photos and videos as a grid, voice messages, music and files as
a list. `Tab` switches the kind, `Enter` goes to the message, `o` opens or plays it, and `p` shows a
picture. Works the same in private chats, groups and channels.

`a` sends a file: type to filter, or paste a path. Pictures go as photos, without their metadata
(place, camera); `Tab` sends them as files, untouched. What you write next is the caption. `d` on the
message stops the upload.

`s` shows your stickers: recent ones, favourites, then your sets, in the order you gave them; `Tab`
goes to the next pack. `g` shows your saved GIFs. Move with `h` `j` `k` `l` and send with `Enter`; if
you were replying, the sticker is the reply. Animated stickers and GIFs show as a still picture.
Packs and GIFs are added in an official app.

### 🎙️ Voice messages

`o` on a voice message plays it inside Peyk, with `▶ 0:03 / 0:12` beside it; `o` again, or opening
another chat, stops it. It is kept in memory, not saved.

`v` records from your default microphone until `Enter` (or `v`) sends it or `Esc` throws it away.
While it records, a window shows `●`, the time and how loud it hears you, and nothing else can be
done. It stops by itself at 10 minutes. The sound is never written to disk. If only silence comes,
Windows may be keeping the microphone from desktop apps: Settings > Privacy & security > Microphone.

### 🌄 Pictures

Pictures show between the messages: sharpest in WezTerm, with all their colours and real
transparency; sharp in Windows Terminal 1.22 or later (Sixel); elsewhere as coloured blocks. `p`
fills the window with one; `h` `l` walk through the others. Spoilers stay covered until you select
them. They are kept in memory only. In `config.toml`, `[images] inline = false` leaves only `p`,
and `mode = "off"` turns them off (`"iterm"`, `"sixel"` and `"blocks"` choose a way to draw them).

In WezTerm, GIFs and stickers that move play, in messages and in the `s` and `g` pickers: each
shows still at once and starts moving when it is ready. `[images] animate = false` keeps them
still, as other terminals show them. Your own stickers and saved GIFs, and their animations, are
kept on disk (in `cache` next to the log, up to 300 MB), so the pickers open quickly after the
first time; pictures in messages are not.

## 🔤 Persian, Arabic and Hebrew

Terminals join letters but do not order them, so Peyk does. In WezTerm, leave its own
`bidi_enabled` off (the default): it would reorder whole screen rows, across Peyk's panes. WezTerm
draws lam-alef as one letter; in Windows Terminal Peyk stretches it (`lam_alef` under `[text]`).

Use a monospaced terminal font that has the letters: Cascadia Mono 2111 or later does; many Nerd
Fonts do not. A proportional font such as Segoe UI or Vazir leaves gaps between the letters.

In WezTerm, the Cascadia Mono that comes with Windows (2102) has no Persian letters, so WezTerm falls
back to Segoe UI. Unpack the `ttf/static/CascadiaMono-*.ttf` files from the
[Cascadia release](https://github.com/microsoft/cascadia-code/releases) into
`%USERPROFILE%\.config\wezterm\fonts` and add them after your font in `.wezterm.lua`. Loaded from
that folder, they win over the Windows copy of the same name:

```lua
config.font_dirs = { wezterm.home_dir .. '/.config/wezterm/fonts' }
config.font = wezterm.font_with_fallback {
  'Hack Nerd Font',
  -- Cascadia's cells are 0.586 em wide; most fonts' 0.6. Scaled, the letters fill the cells.
  { family = 'Cascadia Mono', scale = 1.024 },
}
```

Windows Terminal brings its own, newer Cascadia Mono. The profile's settings take a list too:

```json
"font": { "face": "Hack Nerd Font, Cascadia Mono" }
```

## 📁 Where things are

| What | Where |
|---|---|
| ⚙️ Settings | `%APPDATA%\peyk\config.toml` |
| 🎨 Colour themes (your own) | `%APPDATA%\peyk\themes\` |
| 🔐 API keys and proxy, encrypted | `%LOCALAPPDATA%\peyk\secrets.bin` |
| 🔑 Login, key encrypted | `%LOCALAPPDATA%\peyk\account.session` |
| 📝 Log, redacted | `%LOCALAPPDATA%\peyk\peyk.log` |

Encryption is Windows DPAPI: the files are useless to another Windows account or computer, but
not to other programs running as you. Names, usernames and phone numbers of your contacts are not
stored. Logging out revokes the session and deletes the login and the API keys.

## 🌐 Proxy

Enter one on the setup screen (`Ctrl+S` while signing in): `socks5://`, `http://`,
`tg://proxy?...`, `tg://socks?...`, a `t.me` proxy link, or `system` for the Windows proxy.
FakeTLS MTProxies (secret starting with `ee`) are not supported yet.

## 🛠️ Develop

```powershell
git clone https://github.com/FarahaniMehrshad/peyk
cd peyk
uv run peyk                # the same settings and login as the installed one
uv run peyk --demo=login   # offline, from the sign-in screen (code 12345, password demo)
uv run pytest
uv run ruff check
```

Tests never touch your account, settings, clipboard, speakers or microphone, and never open
anything or show a notification.

## 📄 Licence

Peyk is released under the [MIT licence](LICENSE).

The sticker pictures in `scripts/stickers` are [Fluent Emoji](https://github.com/microsoft/fluentui-emoji) by Microsoft, also MIT. The photographs in `scripts/photos` are from Unsplash and stay under the [Unsplash licence](https://unsplash.com/license).

## 🙏 Credits

Inspired by [telegramtui](https://github.com/k4dy/telegramtui). No code is shared.
