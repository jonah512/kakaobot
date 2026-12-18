# kakaobot

Scripts for running the KakaoTalk PC client on Linux under Wine, reading the local KakaoTalk chat databases, and sending text messages with checks before and after the send.

Kakao does not ship an official Linux client. This bundle runs the official Windows KakaoTalk PC client (26.x) with Wine, then reads chat history from the local encrypted databases or from the desktop UI.

## What is included

| Path | Role |
| --- | --- |
| `launcher/kakaotalk` | Starts KakaoTalk under Wine. On the original machine this lives at `/home/box/.local/bin/kakaotalk`. |
| `kakaotalk-linux/` | Wine install notes, UI helpers, login watchdog, text sender, and safety rules. |
| `kakao-db/` | Read-only Python reader for the local KakaoTalk databases on Linux/Wine. |
| `kakao-db-windows/` | Windows port of the same database reader. The command-line interface matches `kakao-db`. |
| `README.txt` | Short Korean inventory of the bundle. |

The bundle intentionally leaves out the login password file, database decryption keys, chat dumps, logs, and the KakaoTalk installer.

## Requirements

Linux/Wine setup, as recorded in `kakaotalk-linux/INSTALL-NOTES.txt`:

- Debian 13 (trixie) amd64, with a desktop on `DISPLAY=:4`
- Wine 10.0, including 32-bit support
- Korean locale `ko_KR.UTF-8` and Korean fonts (Noto Sans CJK KR)
- The official Windows KakaoTalk installer
- `wmctrl`, `xdotool`, and `xclip` for window and clipboard automation

Database reader on Linux:

- Python with `sqlcipher3` (the original setup uses a virtualenv next to `kakao_db.py`)
- KakaoTalk running at least once, so database keys can be collected

Windows reader:

- Windows 10/11
- 64-bit Python 3.11 or later
- Dependencies in `kakao-db-windows/requirements.txt`
- KakaoTalk PC running and signed in when collecting keys

## Layout

### Launcher

`launcher/kakaotalk` starts the Wine KakaoTalk UI. The install notes also record the equivalent direct Wine command, the Wine prefix `/home/box/.wine-kakaotalk`, and the rendering settings needed so typed text and the QR login screen are visible:

- `QSG_RHI_BACKEND=opengl`
- `QSG_RENDER_LOOP=basic`

Hangul typed with `xdotool type` is unreliable under Wine. Korean text is pasted through the clipboard instead.

### Linux UI tools (`kakaotalk-linux/`)

| File | Purpose |
| --- | --- |
| `INSTALL-NOTES.txt` | How KakaoTalk was installed under Wine, and the rendering and keyboard fixes. |
| `README-READER.md` | How chat text is read from the UI, mainly by copying the message list to the clipboard. |
| `SAFETY-RULES.txt` | Rules for operating the KakaoTalk UI. |
| `kt_lib.sh` | Shared helpers for opening rooms, copying chat text, and screenshots. |
| `send_text.sh` | Sends one text message after checking the window title, the pasted input, and the local database. |
| `login_watchdog.sh`, `login_watchdog.py` | Checks whether KakaoTalk is logged in. After a logout it fully restarts the app first, because auto-login usually restores the session. |
| `list_rooms.sh`, `read_room.sh`, `dump_rows.sh` | List visible chats and read a room through the UI. |
| `brief.py`, `recent.py`, `strip.sh` | Compact or filter exported chat text. |
| `xshot.py` | Screenshot helper. |
| `heart_verses.py`, `heart_verses.sh` | Earlier tool for reacting to Bible-verse messages. It is kept in the bundle; reactions are not the current workflow. |
| `korean-fonts.reg` | Wine font substitution so Hangul renders. |
| `notes/` | Notes on attaching a file. |
| `state/hourly_check.py` | Helper used by the hourly chat check. |
| `test.sh` | Local test helper. |

### Database reader (`kakao-db/`)

`kakao_db.py` is read-only. It does not send messages or add reactions.

```bash
./venv/bin/python kakao_db.py harvest
./venv/bin/python kakao_db.py rooms -n 20
./venv/bin/python kakao_db.py messages "<room name or chatId>" --since "2026-12-18 07:00"
./venv/bin/python kakao_db.py search "<text>"
./venv/bin/python kakao_db.py coverage
```

Add `--json` to `rooms`, `messages`, or `search` for machine-readable output.

KakaoTalk 26.x encrypts each `.edb` file with SQLCipher 4 and a separate key per file. While a database is open, the KakaoTalk process holds that key in memory. `harvest` reads the process memory read-only, matches each key to a database file, and stores the keys in a local secrets file that is not part of this repository.

Reads copy the database and its `-wal` file into a work directory and open the copy. The original database files are not opened for writing.

Full message history is available only for rooms whose key has been collected. KakaoTalk opens a room database when a new message arrives or when the room is opened in the UI. The room list, room names, and each room's last message are available even without that room's key.

`harvester.sh` repeats key collection about once a minute.

Times printed by the Linux reader are America/Toronto.

### Windows database reader (`kakao-db-windows/`)

This is the Windows-native version of the same reader. Its README says the database reading and parsing matched the Linux tool, but the Windows memory-reading code was reviewed rather than run on a real Windows machine.

```powershell
python -m pip install -r requirements.txt
python kakao_db_win.py harvest
python kakao_db_win.py rooms -n 20
python kakao_db_win.py messages "<room name or chatId>" --since 2h -n 50
python kakao_db_win.py search "<text>"
python kakao_db_win.py coverage
```

`harvester.bat` starts background key collection. Keys are stored under `%LOCALAPPDATA%\kakao-db\`, not in this repository.

## Sending a text message

`kakaotalk-linux/send_text.sh` sends at most one message:

```bash
./send_text.sh "<search text>" "<text file>" <chatId> ["<exact chat window title>"]
```

Before sending, it finds a chat window whose title exactly matches the target, checks the database for the same text already sent today, pastes the text, and reads the input back. It presses Return only when the active window title and the input text both match.

Useful exit codes:

| Code | Meaning |
| --- | --- |
| 0 | Sent and confirmed in the database. |
| 4 | The target chat window was not found, or the title did not match. |
| 6 | Return was pressed, but the message was not yet confirmed in the database. Check the database before sending again. |
| 10 | The same text was already sent today, so nothing was sent again. |

The search click inside this script does not always filter the chat list. If the target window is already open, the script reuses it. Otherwise the room may need to be opened from the chat-list search first.

## Safety

The rules in `kakaotalk-linux/SAFETY-RULES.txt` are part of how these scripts are meant to be used:

- Never delete a chat or a message.
- Never leave a chat room, clear history, hide a chat, or block anyone.
- On a right-click menu, use only copy.
- In the room menu, use only chat export. Do not use the nearby "delete all chat history" item.
- Do not press Enter in a message box unless that exact message has been approved.
- Do not click links or ads in the chat list.

Database keys can decrypt chat history. Do not commit `keys.json`, password files, chat dumps, or logs.

Use the database readers only on a computer and KakaoTalk account you are allowed to read. On Windows, reading another process's memory can trigger antivirus or endpoint-protection warnings.


## Detailed usage

The paths below are the paths used by the scripts themselves. Several scripts hard-code `/workspace/kakaotalk-linux` and `/workspace/kakao-db`. If you place the bundle somewhere else, update those paths before running them.

### 1. Start KakaoTalk on Linux

1. Install Wine and the official Windows KakaoTalk client as described in `kakaotalk-linux/INSTALL-NOTES.txt`.
2. Import the Korean font substitution if Hangul does not render:

```bash
wine regedit kakaotalk-linux/korean-fonts.reg
```

3. Start the client with the launcher:

```bash
launcher/kakaotalk
```

The launcher sets `WINEPREFIX` to `$HOME/.wine-kakaotalk` unless you override it, uses `DISPLAY=:4` unless you override it, sets the Korean UTF-8 locale, and enables the OpenGL renderer so typed text and the QR screen repaint. It also resets the X keyboard map to US before Wine starts.

4. Sign in to KakaoTalk. The launcher does not sign in by itself.
5. Keep the main `카카오톡` window maximized. The UI scripts use fixed screen coordinates that assume a maximized main window on a 1920x1200 display.

Check that the app is up:

```bash
DISPLAY=:4 wmctrl -l
```

A logged-in session shows a large window titled `카카오톡`.

### 2. Keep the login session up

The login watchdog checks the window list about every 90 seconds. It does not open rooms or send messages.

```bash
kakaotalk-linux/login_watchdog.sh --detect
kakaotalk-linux/login_watchdog.sh --status
setsid nohup kakaotalk-linux/login_watchdog.sh >/dev/null 2>&1 &
```

If KakaoTalk is logged out, shows the password form, or shows the temporary network-error dialog, the watchdog fully quits Wine KakaoTalk and starts it again, up to two times for that logout. Auto-login usually restores the session after that restart.

Only if it is still logged out after those restarts does it try the saved password once. The password is read from a local secret file that is not in this repository, and it is never written to the log.

If a QR, two-factor, captcha, or device-verification screen remains, the watchdog stops and writes `kakaotalk-linux/state/LOGIN_NEEDS_HUMAN`. It does not click or refresh the QR code. A person has to finish that login. After login succeeds, the flag is cleared.

Stop the loop with:

```bash
pkill -f /workspace/kakaotalk-linux/login_watchdog.sh || true
pkill -f /workspace/kakaotalk-linux/login_watchdog.py || true
```

### 3. Read chats from the local database on Linux

Prefer the database reader over clicking through the UI. It is read-only.

The original environment runs it with the virtualenv beside the script:

```bash
cd /workspace/kakao-db
./venv/bin/python kakao_db.py harvest
./venv/bin/python kakao_db.py rooms -n 20
./venv/bin/python kakao_db.py messages "<room name or chatId>" --since "2026-12-18 07:00" -n 50
./venv/bin/python kakao_db.py search "<text>" --room "<room name or chatId>" -n 50
./venv/bin/python kakao_db.py coverage
```

| Command | What it does |
| --- | --- |
| `harvest` | Reads keys from the running KakaoTalk process and saves any new ones locally. |
| `rooms` | Lists recent rooms. `K` means the full message history of that room can be read. `-` means only the last message is available. |
| `messages` | Prints messages in one room. The room can be an exact name, a substring, or a numeric chat id. |
| `search` | Searches message text. `--room` limits the search to one room. |
| `coverage` | Reports how many rooms have a collected key. |

`--since` accepts `30m`, `2h`, `1d`, `YYYY-MM-DD HH:MM`, or epoch seconds. `-n` limits how many rows are returned. `--json` works on `rooms`, `messages`, and `search`.

Typical reading order:

1. Run `harvest` while KakaoTalk is running.
2. Run `rooms -n 20` and copy the chat id of the room you want. A chat id is safer than a name when several rooms have similar names.
3. Run `messages <chatId> --since "<time>"`.
4. If the room shows only its last message, open that room once in KakaoTalk, run `harvest` again, and retry.

Start the background harvester so newly opened rooms become readable over time:

```bash
setsid nohup /workspace/kakao-db/harvester.sh >/dev/null 2>&1 &
```

It is lock-guarded, so starting it twice does not create two loops. It checks about once a minute.

From Python, use the same virtualenv:

```python
import sys
sys.path.insert(0, "/workspace/kakao-db")
import kakao_db
rows = kakao_db.room_rows()
room, messages = kakao_db.messages("430446160375154", since=0, limit=50)
```

`sender` value `me` and `is_me: true` mean the signed-in account. Times are America/Toronto.

Limits:

- A room's full history is readable only after its key has been collected.
- KakaoTalk must be running to collect new keys. Already saved keys can still be used to read.
- If KakaoTalk recreates a database file, its salt changes and the key must be collected again.
- A KakaoTalk update can change the storage format, and `harvest` may then find nothing.
- Reactions are not decoded.

### 4. Read chats from the desktop UI

Use this only when the database reader cannot see the room, or when you need the on-screen text.

`read_room.sh` opens a room by pasting its exact name into chat-list search, copies the loaded history through the clipboard, and prints messages since a date:

```bash
kakaotalk-linux/read_room.sh "<exact room name>" 2026-12-16
kakaotalk-linux/read_room.sh "<exact room name>" 2026-12-16 /tmp/room.txt
```

If the second argument is omitted, it defaults to two days ago. The copied text uses lines like `[sender] [오전/오후 H:MM] text`, with date separators such as `--------------- 2026년 12월 2일 수요일 ---------------`.

Filter a saved export:

```bash
python3 kakaotalk-linux/recent.py /tmp/room.txt 2026-12-16
python3 kakaotalk-linux/brief.py /tmp/room.txt 2026-12-16 120
```

`recent.py` keeps messages on or after the date. `brief.py` prints one shortened line per message, cut to the given character count.

Other UI helpers:

```bash
kakaotalk-linux/list_rooms.sh 13
kakaotalk-linux/dump_rows.sh 0:141 0:211
python3 kakaotalk-linux/xshot.py /tmp/kt.png
```

`list_rooms.sh` opens visible chat-list rows and prints their window titles. Opening a room marks it read, and ad or service rows can be opened too.

`dump_rows.sh` takes `SCROLLCLICKS:Y` pairs: how many wheel clicks to scroll down from the top, then the row's y coordinate. It skips known ad and service chats, and it skips y values in the bottom ad banner.

`xshot.py` captures a window through X11. Use it when an ffmpeg screen grab shows KakaoTalk as black.

Search notes:

- The chat-list search is the magnifier near the top right of the maximized main window.
- Paste the room name. Do not type Hangul with `xdotool type`.
- Search is fuzzy. The first result can be a different room that merely contains the name.
- Always check that the opened window title is exactly the room you meant.
- Clicking the magnifier toggles search. If search is already open, another click closes it.
- If the friends tab is active, a misplaced click can open the "친구 추가" dialog. Close that dialog with Escape. It does not add a friend unless the add action is confirmed.

### 5. Send a text message

Do this only for a message whose exact text and recipient have been approved.

1. Find the chat id and the exact window title with the database reader:

```bash
cd /workspace/kakao-db
./venv/bin/python kakao_db.py rooms -n 40
```

2. Put the exact message in a UTF-8 text file. Do not add a trailing explanation.

```bash
printf '%s' 'message text' > /tmp/message.txt
```

3. If the target chat window is not already open, open it and confirm the title:

```bash
DISPLAY=:4 wmctrl -l
```

4. Send once:

```bash
/workspace/kakaotalk-linux/send_text.sh "<search text>" /tmp/message.txt <chatId> "<exact chat window title>"
```

The fourth argument is optional and defaults to the search text. Pass it whenever the search text and the window title differ.

What the script checks:

- It sends at most once.
- It reuses a chat window whose title already matches exactly.
- Otherwise it tries to open the room from the chat list. That search step does not always filter the list, so a room that is not near the top can fail with exit 4.
- It checks whether the same text was already sent by this account today.
- It pastes the text and compares the input readback with the file.
- It presses Return only if the active window title and the input text both match.
- It then looks for the message in the local database.

| Exit code | Meaning | What to do |
| --- | --- | --- |
| 0 | Sent and confirmed in the database. | Done. |
| 2 | The text file was empty. | Fix the file. Nothing was sent. |
| 3 | Another KakaoTalk UI action holds the lock. | Wait and retry only if nothing was sent. |
| 4 | The main window or the exact target window was not found. | Open the correct room, verify the title, then retry. |
| 5 | The pasted input did not match the file. | Nothing should be sent. Check the clipboard and the input box. |
| 6 | Return was pressed, but the database did not confirm the message yet. | Read the room in the database. Do not resend until you know it is absent. |
| 7 | The database key is missing, so a duplicate cannot be ruled out. | Collect the key, or do not send. |
| 8 | The active window was not the target window. | Nothing should be sent. Focus the correct window. |
| 10 | The same text was already sent today. | Do not send it again. |

After any send, verify with:

```bash
cd /workspace/kakao-db
./venv/bin/python kakao_db.py messages <chatId> --since "2026-12-18 00:00" -n 20
```

A reply to a specific earlier message is not a normal send. In the chat window, right-click that message, choose `답장`, confirm the quoted text above the input, then paste and send. Afterwards, the stored message type is a reply, and its attachment records the original message id. Check that id before treating the reply as attached to the right comment.

### 6. Attach a file

`kakaotalk-linux/notes/attach_file.sh` attaches a file that is already in `/workspace/kt-outbox`. The target chat window must already be open, and its title must match exactly.

```bash
flock -w 30 /workspace/kakaotalk-linux/.kt.lock \
  /workspace/kakaotalk-linux/notes/attach_file.sh "<exact room title>" file.mp3 </dev/null
```

The script opens the file button, types the Wine path `Z:\workspace\kt-outbox\<filename>`, and confirms the `파일 전송` dialog. Sending a file is still a send: do it only for an approved file and recipient. Verify afterwards in the database, where a file message appears as `[파일]` plus the file name.

### 7. Read chats on Windows

The Windows reader is in `kakao-db-windows/`. Its own README says the database parsing matched the Linux reader, but the Windows memory-reading code was reviewed and not run on a real Windows machine.

```powershell
cd kakao-db-windows
python -m pip install -r requirements.txt
python kakao_db_win.py harvest
python kakao_db_win.py rooms -n 20
python kakao_db_win.py messages "<room name or chatId>" --since 2h -n 50
python kakao_db_win.py search "<text>" --room "<room name or chatId>"
python kakao_db_win.py coverage
```

Use 64-bit Python. For Korean console output, run `chcp 65001`, or write JSON to a file:

```powershell
python kakao_db_win.py rooms --json > rooms.json
```

Common options:

| Option | Default |
| --- | --- |
| `--data-dir PATH` | Detected `%LOCALAPPDATA%\Kakao\Talk\users\<hash>` |
| `--keys-file PATH` | `%LOCALAPPDATA%\kakao-db\keys.json` |
| `--work-dir PATH` | `%LOCALAPPDATA%\kakao-db\work` |
| `--tz NAME` | The PC's local time zone |
| `--no-harvest` | Skip the automatic key collection before a read |

`harvest` also accepts `--loop SEC`, `--log FILE`, and `--scan-all`. `harvester.bat` starts the loop in a hidden window.

If `OpenProcess` fails with access denied, run the reader with the same privilege level as KakaoTalk. Antivirus software may warn because the tool reads another process's memory.

### 8. Other helpers

`heart_verses.sh` is an older reaction tool:

```bash
kakaotalk-linux/heart_verses.sh --dry-run
kakaotalk-linux/heart_verses.sh --since "2026-12-18 06:00" --room "<exact title>"
```

It was written to add a heart reaction to Bible-verse messages. It does not send text. The current workflow does not add those reactions.

`kakaotalk-linux/state/hourly_check.py` is a local hourly-check helper. It looks at recent rooms and notes a missing login flag or a stopped watchdog. Its `since` time is written in the file, so review that value before relying on its output.

`test.sh` and `strip.sh` are rendering tests from the Wine setup. `test.sh` restarts KakaoTalk, so do not run it while a send or a read is in progress.

### 9. Troubleshooting

| Symptom | Check |
| --- | --- |
| `KakaoTalk not installed` from the launcher | The Wine prefix does not contain `KakaoTalkUI.exe`. See `INSTALL-NOTES.txt`. |
| Typed text or the QR code is invisible | Confirm the launcher set `QSG_RHI_BACKEND=opengl` and `QSG_RENDER_LOOP=basic`. |
| Hangul is garbled or repeated | Paste through the clipboard. Do not use `xdotool type` for Korean. |
| `send_text.sh` exits 4 | The exact chat window is not open, or search opened a different room. Open the room yourself and compare the window title. |
| `send_text.sh` exits 6 | The send may already have happened. Check the database before any retry. |
| `send_text.sh` exits 10 | That exact text is already in today's messages from this account. |
| A room shows only its last message | Open the room in KakaoTalk, run `harvest`, and read it again. |
| `KakaoTalk user dir not found` | KakaoTalk has not created its local user database in the expected Wine profile. |
| The next UI script waits on a lock | A leftover `xclip` process can keep the lock. The send script tries to stop its own clipboard holder when it finishes. |
| `LOGIN_NEEDS_HUMAN` exists | Finish the QR or verification login yourself. Do not keep restarting in a loop. |

## License

This project is licensed under the Apache License, Version 2.0. See [LICENSE](LICENSE).
