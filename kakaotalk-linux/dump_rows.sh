#!/bin/bash
# usage: dump_rows.sh SCROLLCLICKS:Y [SCROLLCLICKS:Y ...]   (real-pixel y of the row on the chat list after scrolling down N wheel clicks from top)
# Opens each row, copies full recent text via clipboard (until >= since date), saves dumps/<date>/<room>.txt, closes room. READ-ONLY.
source /workspace/kakaotalk-linux/kt_lib.sh
SINCE=${SINCE:-2026-12-01}; OUT=$KT_DIR/dumps/2026-12-02; mkdir -p $OUT
SKIP='카카오쇼핑라이브|카카오페이|톡딜|삼성카드|카카오워크|카카오비즈니스|선물하기|ChatGPT for Kakao|카카오톡 지갑|카카오모빌리티'
for spec in "$@"; do
  clicks=${spec%%:*}; y=${spec##*:}
  scroll_list_top; [ "$clicks" -gt 0 ] && { xdotool mousemove 900 500; for i in $(seq $clicks); do xdotool click 5; done; sleep 1.5; }
  [ "$y" -gt 1040 ] && { echo "[$spec] y too low (ad banner zone), skipped"; continue; }
  xdotool mousemove 400 $y click --repeat 2 --delay 120 1
  c=$(wait_chat) || { echo "[$spec] no chat window"; continue; }
  title=${c#*$'\t'}
  if echo "$title" | rg -q "$SKIP"; then echo "[$spec] SKIP $title"; close_chat; continue; fi
  f="$OUT/$(safe_name "$title").txt"; [ -e "$f" ] && f="$OUT/$(safe_name "$title")_$clicks-$y.txt"
  r=$(copy_chat_text "$f" "$SINCE"); echo "[$spec] $title -> $(basename "$f") : $r"
  close_chat
done
