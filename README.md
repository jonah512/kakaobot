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

## License

This project is licensed under the Apache License, Version 2.0. See [LICENSE](LICENSE).
