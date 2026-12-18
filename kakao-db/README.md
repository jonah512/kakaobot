# kakao-db — read-only Python access to KakaoTalk PC chat DBs (on this box)

Run with the bundled venv (shebang already points to it):

    /workspace/kakao-db/kakao_db.py rooms -n 20            # recent rooms, all 1,368 rooms work
    /workspace/kakao-db/kakao_db.py messages '원니젤' --since 2h -n 50   # name (exact or substring) or chatId
    /workspace/kakao-db/kakao_db.py messages 465720206791433 --since '2026-12-02 17:48'
    /workspace/kakao-db/kakao_db.py search '400불' [--room NAME]
    /workspace/kakao-db/kakao_db.py coverage              # how many rooms have a message key
    /workspace/kakao-db/kakao_db.py harvest               # grab keys from running KakaoTalk now
    add --json to rooms/messages/search for machine-readable output

Python: `sys.path.insert(0,'/workspace/kakao-db'); import kakao_db` (must run under
/workspace/kakao-db/venv/bin/python, which has sqlcipher3). Functions: `room_rows()`,
`messages(room, since_epoch, limit)`, `search(text, room=None, limit)`, `harvest()`.
Times are America/Toronto. `is_me` / sender `me` = Josh (TalkUser.type = -10).

Output of `rooms`: time, K (= full messages readable) or -, unread count, chatId, type, name,
then the last message (from chatListInfo, available for every room even without a key).

## How it works / how the key is obtained
* KakaoTalk 26.10 (Wine) encrypts every `.edb` with **SQLCipher 4** (AES-256-CBC, 4096-byte
  pages, HMAC-SHA512), using a **separate raw 32-byte key per file**. The old (<25.7.2)
  registry "pragma"(sys_uuid|hdd_model|hdd_serial)+userId derivation no longer applies;
  simple hash/HMAC/PBKDF2 guesses from device id, user id, chatId, salt did not match, and the
  keys are not stored in any decrypted DB, the registry or appstate.dat.
* While a DB is open, KakaoTalkUI.exe keeps the SQLCipher raw-key string
  `x'<64 hex key><32 hex salt>'` in memory. `harvest` reads the process memory read-only via
  `/proc/<pid>/mem` (same uid, no ptrace/injection), matches the salt to the first 16 bytes of
  each `.edb`, and stores `{relpath: {key, salt}}` in `.secret/keys.json` (mode 600, dir 700).
  Keys stay valid as long as the file is not recreated (salt changes → re-harvest).
* Every read copies the db + `-wal` into `work/` (re-copied only if size/mtime changed) and
  opens the copy with sqlcipher3, so WAL contents are included. Originals are never opened.
* Names: friend nickname you set (Profiles.detail.friend_nickname) > profile nickname;
  room name: custom title > chatMetas type 3 title > open-chat link name > direct partner >
  member list.

## Background harvester
`harvester.sh` (flock-guarded, runs every 60 s, ~1.3 s CPU per scan of ~1.4 GB) records new keys
to `harvester.log`. Start (e.g. after a box restart):

    setsid nohup /workspace/kakao-db/harvester.sh >/dev/null 2>&1 &

## Limits
* Full message history only for rooms whose key has been harvested. KakaoTalk opens a room's DB
  (→ key appears) when a new message arrives in it or the room is opened in the GUI, so active
  rooms get covered automatically over time; old idle rooms show only their last message.
  Initial coverage: 13 / 1,368 rooms (all of today's active rooms).
* System DBs (talkUser, chatListInfo, openLinkListInfo, ...) are open all the time, so the
  room list, names and last messages always work while KakaoTalk is running/has run.
* Needs KakaoTalk running for harvesting new keys (not for reading with stored keys).
* Read-only: no sending, no reactions. Reactions/hearts are not decoded.
* A KakaoTalk update may change the format; `harvest` would then find nothing.
