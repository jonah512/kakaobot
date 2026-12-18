# KakaoTalk (Wine) read-only reader — notes (2026-12-02)

SAFETY: see SAFETY-RULES.txt (never delete/leave/clear/hide/block; right-click only 복사; room menu only 대화 내보내기;
no Delete key outside message input; never press Enter in an input without Josh's explicit approval; never click links/ads).

## Working method: clipboard (primary)
Open room -> click empty right margin of the message list at (366,330) of the 380x640 chat window (NOT x>=372 = scrollbar)
-> PageUp x12 repeatedly to load history -> ctrl+a, ctrl+c -> `xclip -o -selection clipboard`. UTF-8 Korean is exact.
Format per line: `[sender] [오전/오후 H:MM] text`, date separators `--------------- 2026년 12월 2일 수요일 ---------------`.
Own messages show as `[조혁래(Josh)]`. Images/files appear as 사진 / 동영상 / 파일: name. Sender name = room-specific nickname.
History available on PC ~ since 2026-06 (older not synced).

## Method 2: official export (works, but heavy rooms can hang the UI -> use sparingly)
In chat window: ctrl+s (대화 내보내기) -> Wine "다른 이름으로 저장" -> type `Z:\path\file.txt` + Enter -> UTF-8 CRLF file with header
"<room> 님과 카카오톡 대화". Then a modal "완료" popup: close with its X at (309,244). Exporting a 7.4k-line room ("The road less
travelled") was followed by a UI freeze that needed an app restart. Don't minimize chat windows either (froze too).
Never open the ≡ menu's 대화 내용 > "대화 내용 모두 삭제" (adjacent item!).

## Room names
chat window title (wmctrl -l) == exact room name; export header too. Search box (magnifier at 1815,47 on maximized main window)
accepts pasted Korean (xclip + ctrl+v); first result at (560,150).

## Scripts
- kt_lib.sh        helpers (open_row, open_room_by_name, copy_chat_text, close_chat, shot ...)
- read_room.sh "<room>" [SINCE] [OUT]   open by pasted name, copy, print messages since date
- dump_rows.sh SCROLLCLICKS:Y ...       open list rows by pixel position (skips ad/service names; refuses y>1040 = ad banner)
- list_rooms.sh [N]                     titles of first N visible rows
- recent.py FILE SINCE / brief.py FILE SINCE MAXCHARS   filters/compact views
Dumps: dumps/2026-12-02/<room>.txt (recent ~2d+), 가족기도방_long.txt (clipboard, since 6/28), gajok_export.txt (official export).
Main window must be MAXIMIZED on :4 (wmctrl -b add,maximized_vert,maximized_horz) for the fixed coordinates.
BEWARE: bottom ~y>1050 of the screen is an ad banner on the chat list -> clicking it opens Chrome (happened once, closed).

## Sending Korean (NOT executed; documented only)
Verified without sending: paste via `printf '%s' "한글 메시지" | xclip -selection clipboard`, click the input ("메시지 입력", ~ (190,570)
in the chat window), ctrl+v -> text appears correctly (emoji render as box under Wine but are pasted). Cleared with ctrl+a + BackSpace;
input empty, 전송 disabled. To SEND (only with Josh's explicit approval of exact text): same paste, then press Return (Enter) once;
verify afterwards by copying the room text. xdotool `type` of Hangul is broken (repeats first jamo) -> always paste.
Korean typing from VNC keyboard is unreliable for the same reason (Wine keymap) -> paste via noVNC clipboard.

## Hearts (공감 ❤️ reactions) on Bible-verse messages — heart_verses.sh (added 2026-12-02)
REACTIONS ONLY: never types/sends text, never deletes, never leaves a room. Room: "2부경찬팀 Sola Scriptura" (exact window title).
Usage:  ./heart_verses.sh [--dry-run] [--since "YYYY-MM-DD HH:MM"] [--keep-open]   (takes .kt.lock itself, timeout 600, pkill xclip after)
        default "since" = state/hearts.json:last_ts (messages with ts >= last_ts are examined; idempotent). Prints JSON of what it did.
State:  state/hearts.json {last_ts, row_hint, hearted[], skipped[], last_run}. last_ts advances to the newest parsed message,
        or to (earliest failed target - 1 min) so failures are retried next run.  Proof shots: shots/heart_YYYYMMDD_HHMM.png.
Flow:   1) ensure main window (relaunch if hidden), click chat icon (32,105), make sure list tab is '전체' (pill pixel (92,98) black).
        2) open the room by trying list rows (row_hint first) and checking the chat window title == room; wrong rooms are closed.
        3) copy_chat_text (clipboard) -> parse "[sender] [오전/오후 H:MM] text" entries, date separators give the date.
        4) VERSE DETECTION (heart_verses.py is_verse): message not from Josh (sender has "(Josh)"/조혁래) and text matches
           <Korean book name (full, e.g. 시편/욥기/잠언/요한복음…; 1-2 char abbreviations only at a line start)|English book name> + "장:절" (\d+:\d+),
           or "N편/장 M절". Invisible bidi marks (U+202A..) are stripped first (English verses from Josh's app contain them).
        5) Map text -> screen bubble by ORDER FROM THE BOTTOM: photo/video/emoticon entries are excluded (they have no bubble).
           Bubbles are found by pixel scan of the 380x640 chat window (white bubble = others, yellow = Josh; x=67/69 column);
           End key = newest; mouse wheel up (1 click ~= 120 px) + image-shift measurement to walk upward; bubbles with clipped bottom are ignored.
        6) Already hearted? The chip row under the bubble: red-heart cluster whose chip background is (241,245,249) = MINE
           (others' chips are (210,223,235)). If mine -> skip (never toggles off).
        7) Add heart: chip row exists -> click its second-to-last segment (the smiley+ button); no row -> hover bubble, click hover pill
           at (bubble right edge+35, bubble bottom-9). A window "리액션 보내기" opens (verified by title; abort otherwise); the heart is the
           first red blob (최근 사용 row if present, else 기본 row); click it.
        8) CONFIRM: re-screenshot; a chip row below that bubble (±30px) must now contain my heart (bright chip bg). Only then it is logged "hearted".
           Manual confirm possible: click the person icon at the end of the chip row -> "리액션" window -> ❤ tab lists 조혁래(Josh) (done once).
        9) Close chat with Escape, relaunch/raise main if it got hidden, leave list on '전체'.
Limits: only works with the chat window at 380x640 and main window maximized (fixed coordinates); needs >=1 free lock; photo-heavy
        spans could mis-map (bubble detection by white pixels); the no-chip-row (hover pill) path was verified manually, the chip-row path by script;
        a message taller than the view (386px) is OK if its bottom is visible; reactions from others never matter; tiny risk of clicking a wrong room
        row while hunting for the room (only opens/closes chat windows).

## Login watchdog — login_watchdog.sh (added 2026-12-02)

Keeps the Wine KakaoTalk session on DISPLAY :4 logged in. It is read-only with
respect to chats: it never opens rooms, never sends, never reacts.

Every 90 seconds it looks at the window list (`wmctrl -lGx`) and, if needed,
a screenshot of the auth or error window:

- Logged in: a large window titled `카카오톡` (the chat list), no error dialog.
- Logged out: the process is gone, or a ~390x640 `카카오톡` password form is
  showing, or the small error dialog ("일시적인 장애이거나 네트워크 문제일 수
  있습니다…") with a yellow 확인 button is up — even if the main window has
  not disappeared yet.
- QR / 2FA / captcha / unknown auth screen: treated as "needs a human".

On logout / password form / QR / network-error popup it takes `.kt.lock`
(timeout 120s, single UI actor) and its **first** action is a full restart:
`WINEPREFIX=/home/box/.wine-kakaotalk wineserver -k`, a short wait, then
relaunch via `/home/box/.local/bin/kakaotalk`, waiting up to ~60s for a
window. It allows up to **2 restarts per logout episode**, with about 3
minutes between them. The lock is held for the kill/relaunch (so it cannot
collide with a send) and released during the inter-restart wait. The
harvester is checked after each restart and started again if it is not
running.

Only if the session is still logged out after those restarts does it try the
password **once** (clipboard paste into the password field, then the clipboard
is cleared and xclip is killed). The password lives only in `.secret/kakao_pw`
(mode 600, directory 700) and is never written to the script, the log, or this
README. If a QR screen remains after the restarts, the password is not tried.

If the session is still logged out after the restarts (and the one password
try, when a password form is showing), or a QR / 2FA / captcha /
device-verification screen remains, the watchdog **stops** and writes
`state/LOGIN_NEEDS_HUMAN` with the reason. It does not click or refresh the
QR. While the flag exists, the watchdog only observes. After a human (or QR)
login succeeds, it clears the flag, makes sure the chat-list tab is 전체, and
starts `kakao-db/harvester.sh` if it is not running.

Events go to `state/login_watchdog.log` (time, detected state, any error-dialog
text, action, result). The process is a single instance via
`.login_watchdog.lock`.

Start / restart:

    pkill -f /workspace/kakaotalk-linux/login_watchdog.sh || true
    pkill -f /workspace/kakaotalk-linux/login_watchdog.py || true
    setsid nohup /workspace/kakaotalk-linux/login_watchdog.sh >/dev/null 2>&1 &

Useful one-shots (do not start the loop):

    /workspace/kakaotalk-linux/login_watchdog.sh --detect
    /workspace/kakaotalk-linux/login_watchdog.sh --status
