#!/bin/bash
# usage: list_rooms.sh [N=20]   -> prints chat room titles in list order by opening rows 1..N (visible rows, top of list).
# Opening a room marks it read. Ad/service rows are opened too -- prefer reading screenshots (shots) for those if undesired.
source /workspace/kakaotalk-linux/kt_lib.sh
N=${1:-13}; scroll_list_top
for k in $(seq 1 $N); do y=$((141 + 706*(k-1)/10)); [ $y -gt 1040 ] && break
  xdotool mousemove 400 $y click --repeat 2 --delay 120 1; c=$(wait_chat) && echo "$k	${c#*$'\t'}"; close_chat; done
