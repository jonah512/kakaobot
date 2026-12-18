#!/bin/bash
# Shared helpers for read-only KakaoTalk (Wine, DISPLAY :4) automation. NEVER sends messages.
export DISPLAY=${DISPLAY:-:4}
KT_DIR=/workspace/kakaotalk-linux
EXP_TMP=/tmp/ktexp; mkdir -p "$EXP_TMP"
MAIN_TITLE='카카오톡'
shot(){ ffmpeg -y -hide_banner -loglevel error -f x11grab -draw_mouse 0 -video_size 1920x1200 -i $DISPLAY.0 -frames:v 1 "${1:-/tmp/kt.png}"; }
# echo "<winid>\t<title>" of the open chat window (any top-level whose title != main/dialogs), else empty
chat_window(){ wmctrl -l | awk '{id=$1; $1=$2=$3=""; sub(/^ +/,""); t=$0; if (t!="카카오톡" && t!~/panel|Chrome|다른 이름으로|대화 내보내기|^$/ ) print id"\t"t}' | tail -1; }
wait_chat(){ for i in $(seq 1 20); do c=$(chat_window); [ -n "$c" ] && { echo "$c"; return 0; }; sleep 0.5; done; return 1; }
close_chat(){ for i in 1 2 3; do [ -z "$(chat_window)" ] && return 0; xdotool key Escape; sleep 0.7; done; }
# Export currently open chat window (Ctrl+S) to a Linux path (UTF-8, CRLF). Read-only action.
export_chat(){ # $1 = linux output path (ASCII)
  local out=$1 wpath="Z:${1//\//\\}"; rm -f "$out"
  local c; c=$(chat_window); local id=${c%%$'\t'*}
  xdotool windowfocus "$id" 2>/dev/null; sleep 0.3
  xdotool key ctrl+s; 
  for i in $(seq 1 20); do wmctrl -l | rg -q '다른 이름으로 저장' && break; sleep 0.5; done
  sleep 0.8; xdotool key ctrl+a; xdotool type --delay 15 "$wpath"; sleep 0.5; xdotool key Return
  for i in $(seq 1 60); do [ -s "$out" ] && break; sleep 0.5; done
  sleep 1.5
  xdotool mousemove 309 244 click 1; sleep 0.8   # dismiss modal "대화 내보내기 완료" popup (X)
  [ -s "$out" ]
}
# Open row N (1-based) of the chat list (visible rows only; list should be scrolled to top)
open_row(){ local n=$1; local y=$((141 + 706*(n-1)/10)); xdotool mousemove 400 $y click --repeat 2 --delay 120 1; }
# Search by pasted name and open first hit; verifies title == name. Returns 0 on success
open_room_by_name(){
  local name=$1
  xdotool windowfocus $(wmctrl -l | awk '$NF=="카카오톡"{print $1}' | head -1) 2>/dev/null
  xdotool mousemove 1815 47 click 1; sleep 1.2
  printf '%s' "$name" | xclip -selection clipboard; xdotool key ctrl+a; xdotool key ctrl+v; sleep 2
  xdotool mousemove 560 150 click --repeat 2 --delay 120 1
  local c; c=$(wait_chat) || return 1
  [ "${c#*$'\t'}" = "$name" ]
}
clear_search(){ xdotool mousemove 1890 90 click 1; sleep 1; }
raise_main(){ local id; id=$(wmctrl -l | awk '$NF=="카카오톡"{print $1}' | head -1); wmctrl -i -a $id; sleep 0.5; }
scroll_list_top(){ raise_main; xdotool mousemove 900 500; for i in $(seq 25); do xdotool click 4; done; sleep 1; }

# ---- clipboard-based reader (preferred; no dialogs, no hangs) ----
# Copy loaded history of the open chat window to $1 (UTF-8). Scrolls up (PageUp) until earliest date <= $2 (YYYY-MM-DD)
# or no more history loads or max rounds. READ-ONLY: only clicks near right margin, PageUp, ctrl+a, ctrl+c.
copy_chat_text(){
  local out=$1 since=${2:-2026-12-01} prev=0 id
  id=$(chat_window | cut -f1); xdotool windowfocus "$id" 2>/dev/null; sleep 0.3
  xdotool mousemove 366 330 click 1; sleep 0.5
  for round in $(seq 1 10); do
    for i in $(seq 1 12); do xdotool key Prior; sleep 0.2; done; sleep 1.5
    printf 'SENTINEL' | xclip -selection clipboard
    xdotool key ctrl+a; sleep 0.4; xdotool key ctrl+c; sleep 1
    xclip -o -selection clipboard > "$out.tmp"
    local n; n=$(wc -c < "$out.tmp")
    local first; first=$(python3 - "$out.tmp" <<'PY'
import re,sys
t=open(sys.argv[1],encoding='utf-8',errors='replace').read()
m=re.search(r'-{5,} (\d{4})년 (\d+)월 (\d+)일',t)
print('%04d-%02d-%02d'%tuple(map(int,m.groups())) if m else '0000-00-00')
PY
)
    [ "$first" != "0000-00-00" ] && [[ ! "$first" > "$since" ]] && break
    [ "$n" -le "$prev" ] && break
    prev=$n
  done
  mv "$out.tmp" "$out"; echo "$first $(wc -l < "$out") lines"
}
safe_name(){ printf '%s' "$1" | tr '/\\:*?"<>|' '_' ; }
