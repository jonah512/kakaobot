#!/bin/bash
# One-shot KakaoTalk text send: (reuse open window | 채팅 tab -> search -> try result rows) -> verify exact title
#   -> DB duplicate check -> paste -> input readback -> Return once -> DB verify.
# Usage: send_text.sh "<search text>" "<text file>" <chatId> ["<exact chat window title>" (default = search text)]
# Sends at most once. Never deletes anything, never leaves a room. Never presses Return unless the
# active window's title == the exact target title and the input readback == the text.
set -u
export DISPLAY=${DISPLAY:-:4}
KT=/workspace/kakaotalk-linux
source $KT/kt_lib.sh
ROOM=${1:?search text}; TEXTFILE=${2:?text file}; CHATID=${3:?chatId}; TITLE_WANT=${4:-$1}
DB="/workspace/kakao-db/venv/bin/python /workspace/kakao-db/kakao_db.py"
LOG=$KT/send/$(date +%Y%m%d-%H%M%S)-$(printf '%s' "$TITLE_WANT" | tr ' /,:' '____').log
T0=$(date +%s.%N)
mark(){ printf '[%6.2fs] %s\n' "$(awk -v a="$(date +%s.%N)" -v b="$T0" 'BEGIN{printf "%.2f", a-b}')" "$*" | tee -a "$LOG"; }
TEXT=$(cat "$TEXTFILE")
[ -n "$TEXT" ] || { echo "empty text"; exit 2; }

# screen coords (main window at +0+24): 채팅 tab icon in left sidebar; chat-list search box; search result rows
TAB_CHAT_X=33; TAB_CHAT_Y=110
SEARCH_X=300; SEARCH_Y=90
ROW_X=560; ROW1_Y=149; ROW_STEP=70; MAX_ROWS=12   # the 1:1 "정진관 장로님 밀알" is the 7th hit when searching its own name

exec 9>$KT/.kt.lock
flock -w 60 9 || { echo "lock busy"; exit 3; }
mark "start search='$ROOM' want_title='$TITLE_WANT' chatId=$CHATID"

# list top-level windows: "<id> <title>"
winlist(){ wmctrl -l | awk '{id=$1; $1=$2=$3=""; sub(/^ +/,""); print id"\t"$0}'; }
find_title(){ winlist | awk -F'\t' -v t="$TITLE_WANT" '$2==t{print $1}' | tail -1; }
title_of(){ xdotool getwindowname "$1" 2>/dev/null; }

# DB duplicate check: count of my messages exactly equal to TEXT today
dbcount(){ $DB messages "$CHATID" --since "$(date +%Y-%m-%d) 00:00" -n 200 --json 2>/dev/null | python3 -c '
import json,sys
t=open(sys.argv[1],encoding="utf-8").read()
try: d=json.load(sys.stdin)
except Exception: print("NOKEY"); sys.exit()
ms=[m for m in d["messages"] if m.get("is_me") and m.get("text")==t]
print(len(ms))
for m in ms: print(m["time"], m["logId"])
' "$TEXTFILE"; }
PRE=$(dbcount); mark "db pre-check: $(echo "$PRE" | tr '\n' ' ')"
if [ "$(echo "$PRE" | head -1)" != "NOKEY" ] && [ "$(echo "$PRE" | head -1)" -ge 1 ]; then mark "ALREADY SENT -> not sending"; exit 10; fi

BEFORE=$(winlist | cut -f1)
WIN=$(find_title)
if [ -n "$WIN" ]; then
  mark "reuse already-open window $WIN title='$(title_of $WIN)'"
else
  MAIN=$(wmctrl -l | awk '$NF=="카카오톡"{print $1}' | head -1)
  [ -n "$MAIN" ] || { mark "FAIL: main 카카오톡 window not found"; exit 4; }
  wmctrl -i -a $MAIN; sleep 0.3
  # (a) make sure the main window shows the 채팅 tab
  xdotool mousemove $TAB_CHAT_X $TAB_CHAT_Y click 1; sleep 0.4
  mark "clicked 채팅 tab"
  # chat-list search box (left, under the 채팅 header)
  xdotool mousemove $SEARCH_X $SEARCH_Y click 1; sleep 0.2
  printf '%s' "$ROOM" | xclip -selection clipboard -loops 1 9>&- &
  sleep 0.15
  xdotool key ctrl+a; xdotool key ctrl+v
  sleep 1.2
  mark "searched '$ROOM'"
  # (b) try each visible result row; keep only a window whose title == TITLE_WANT exactly
  for n in $(seq 1 $MAX_ROWS); do
    Y=$((ROW1_Y + (n-1)*ROW_STEP))
    wmctrl -i -a $MAIN 2>/dev/null
    xdotool mousemove $ROW_X $Y click --repeat 2 --delay 100 1
    NEW=""
    for i in $(seq 1 12); do
      WIN=$(find_title); [ -n "$WIN" ] && break
      for w in $(winlist | cut -f1); do echo "$BEFORE" | grep -qx "$w" || NEW=$w; done
      [ -n "$NEW" ] && break
      sleep 0.15
    done
    if [ -n "$WIN" ]; then mark "row $n -> window $WIN title='$(title_of $WIN)' OK"; break; fi
    if [ -n "$NEW" ]; then
      NT=$(title_of "$NEW")
      case "$NT" in
        카카오톡|"") mark "row $n -> new window '$NT' (main/unknown), left as is" ;;
        *) # close only this newly opened, wrong chat window (Escape closes the window, does not leave the room)
           xdotool windowactivate --sync $NEW 2>/dev/null || xdotool windowactivate $NEW; sleep 0.15
           [ "$(xdotool getactivewindow | xargs printf '0x%08x')" = "$(printf '0x%08x' $NEW)" ] && xdotool key Escape
           sleep 0.3
           if winlist | cut -f1 | grep -qx "$NEW"; then mark "row $n -> wrong window '$NT' still open (not closed)"; else mark "row $n -> wrong window '$NT' closed"; fi ;;
      esac
    else
      mark "row $n -> no window opened"
    fi
  done
fi
if [ -z "$WIN" ]; then
  mark "FAIL: no chat window titled exactly '$TITLE_WANT' after $MAX_ROWS rows. open windows:"; winlist | tee -a "$LOG"
  exit 4
fi
TITLE=$(title_of $WIN)
[ "$TITLE" = "$TITLE_WANT" ] || { mark "FAIL title mismatch '$TITLE'"; exit 4; }

# duplicate check now that room DB may be open
PRE=$(dbcount)
if [ "$(echo "$PRE" | head -1)" = "NOKEY" ]; then $DB harvest >/dev/null 2>&1; PRE=$(dbcount); fi
mark "db pre-check(2): $(echo "$PRE" | tr '\n' ' ')"
if [ "$(echo "$PRE" | head -1)" = "NOKEY" ] && [ "${ALLOW_NOKEY:-0}" != "1" ]; then mark "DB key unavailable -> cannot rule out duplicate -> NOT sending (set ALLOW_NOKEY=1 to override)"; exit 7; fi
if [ "$(echo "$PRE" | head -1)" != "NOKEY" ] && [ "$(echo "$PRE" | head -1)" -ge 1 ]; then mark "ALREADY SENT -> not sending"; exit 10; fi

# focus target chat window, click input area (relative: bottom - 140px, x + 120)
eval $(xdotool getwindowgeometry --shell $WIN)
# input box is ~105px above the window bottom (640px window: input 535..616); HEIGHT-140 lands in the message list
IX=$((X+120)); IY=$((Y+HEIGHT-105))
xdotool windowactivate --sync $WIN 2>/dev/null || xdotool windowactivate $WIN
sleep 0.2
xdotool mousemove $IX $IY click 1; sleep 0.2
ACT=$(printf '0x%08x' "$(xdotool getactivewindow)")
[ "$ACT" = "$(printf '0x%08x' $WIN)" ] || { mark "FAIL: active window $ACT is not target $WIN -> NOT sending"; exit 8; }
[ "$(title_of $ACT)" = "$TITLE_WANT" ] || { mark "FAIL: active window title '$(title_of $ACT)' != '$TITLE_WANT' -> NOT sending"; exit 8; }
printf '%s' "$TEXT" | xclip -selection clipboard -loops 1 9>&- &
sleep 0.15
xdotool key ctrl+a; xdotool key ctrl+v; sleep 0.3
# read back input contents to verify pasted text
printf 'SENTINEL_%s' $RANDOM | xclip -selection clipboard -loops 1 9>&- &
sleep 0.15
xdotool key ctrl+a; xdotool key ctrl+c; sleep 0.3
GOT=$(xclip -o -selection clipboard 2>/dev/null)
if [ "$GOT" != "$TEXT" ]; then
  mark "FAIL: input readback mismatch: '$GOT' != '$TEXT' -> NOT sending"
  xdotool key ctrl+a; xdotool key BackSpace
  exit 5
fi
mark "input readback OK"
# re-check active window right before Return
ACT=$(printf '0x%08x' "$(xdotool getactivewindow)")
if [ "$ACT" != "$(printf '0x%08x' $WIN)" ] || [ "$(title_of $ACT)" != "$TITLE_WANT" ]; then
  mark "FAIL: active window changed before Return ('$(title_of $ACT)') -> NOT sending"
  xdotool key ctrl+a; xdotool key BackSpace; exit 8
fi
xdotool key End
xdotool key Return
mark "Return pressed in '$TITLE_WANT' ($WIN)"

# DB verify
OK=0
for i in $(seq 1 20); do
  POST=$(dbcount)
  if [ "$(echo "$POST" | head -1)" = "NOKEY" ]; then $DB harvest >/dev/null 2>&1; POST=$(dbcount); fi
  if [ "$(echo "$POST" | head -1)" != "NOKEY" ] && [ "$(echo "$POST" | head -1)" -ge 1 ]; then OK=1; break; fi
  sleep 0.5
done
mark "db post-check: $(echo "$POST" | tr '\n' ' ')"
pkill -f "xclip -selection clipboard"
if [ $OK = 1 ]; then mark "SENT confirmed in DB"; exit 0; else mark "NOT CONFIRMED in DB"; exit 6; fi
