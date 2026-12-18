# Sending files in KakaoTalk (Wine, DISPLAY :4) — WORKS (verified 2026-12-05)

Method: chat window's file icon -> Wine "Open File" dialog -> type path -> "파일 전송" confirm dialog -> "1개 전송".
Script: /workspace/kakaotalk-linux/notes/attach_file.sh "<exact room title>" <filename in /workspace/kt-outbox>
Run: flock -w 30 /workspace/kakaotalk-linux/.kt.lock ./attach_file.sh "<title>" file.mp3 </dev/null

Coordinates (real 1920x1200; chat window at x=1,y=0 size 380x640):
- "+" menu (22,615); file icon (4th icon, "파일 전송") (86,615) -- NOT inside the + menu.
- Open File dialog: filename field (430,474). Type Windows path Z:\workspace\kt-outbox\NAME then Return.
- Confirm dialog "파일 전송": "1개 전송" button (188,362).
- Wait ~4s before screenshot; the bubble appears after upload. Verify with kakao_db.py messages <chatId> --since <date> ([파일] name).

Text send: click input (190,570), xclip -i msgfile (2-line text keeps newline with plain ctrl+v), verify screenshot, Return once.

Gotchas:
- Opening room by search: search is fuzzy; first hit may be wrong room (e.g. Sola Scriptura). Screenshot results and double-click the exact row; always check chat_window title.
- Click search field (500,90) before pasting; ctrl+v with no focus can land in a "친구 추가" dialog.
- xclip daemons inherit the flock fd and HOLD .kt.lock after the script ends. Always `pkill -f "xclip -selection clipboard"` at the end of scripts (or use `</dev/null`/ `-loops 1`), else the next flock hangs.
- Close search bar with its X (1890,90), close chat with Escape (chat window only).
- Screenshots are downscaled 1920->1024 when viewed: multiply viewed coords by 1.875.
