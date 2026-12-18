#!/bin/bash
# usage: attach.sh "<room title>" <filename in /workspace/kt-outbox>
source /workspace/kakaotalk-linux/kt_lib.sh
c=$(chat_window); id=${c%%$'\t'*}; title=${c#*$'\t'}
[ "$title" = "$1" ] || { echo "TITLE_MISMATCH $c"; exit 2; }
xdotool windowfocus $id; sleep 0.3
xdotool mousemove 22 615 click 1; sleep 1       # + menu
xdotool mousemove 86 615 click 1; sleep 2.5     # file icon -> Open File dialog
for i in $(seq 1 10); do wmctrl -l | grep -q 'Open File' && break; sleep 0.5; done
wmctrl -l | grep -q 'Open File' || { echo NO_OPEN_DIALOG; shot /tmp/bless/err.png; exit 3; }
xdotool mousemove 430 474 click 1; sleep 0.4
xdotool key ctrl+a
xdotool type --delay 15 "Z:\\workspace\\kt-outbox\\$2"; sleep 0.6
xdotool key Return
for i in $(seq 1 10); do wmctrl -l | grep -q '파일 전송' && break; sleep 0.5; done
wmctrl -l | grep -q '파일 전송' || { echo NO_CONFIRM_DIALOG; shot /tmp/bless/err.png; exit 4; }
sleep 1; shot /tmp/bless/pre_confirm.png
xdotool mousemove 188 362 click 1; sleep 4
wmctrl -l; shot /tmp/bless/attach_done.png; echo attached
