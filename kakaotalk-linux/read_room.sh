#!/bin/bash
# usage: read_room.sh "<exact room name>" [SINCE=YYYY-MM-DD, default 2 days ago] [OUTFILE]
# Opens the room via chat-list search (pasted name), copies the conversation text through the clipboard, prints it.
# READ-ONLY. See SAFETY-RULES.txt. Prerequisite: KakaoTalk running & logged in, main window on the chat tab.
source /workspace/kakaotalk-linux/kt_lib.sh
NAME=$1; SINCE=${2:-$(date -d '2 days ago' +%F)}; OUT=${3:-$KT_DIR/dumps/latest_$(safe_name "$NAME").txt}
raise_main
if ! open_room_by_name "$NAME"; then echo "ERROR: could not open room '$NAME' (title mismatch)" >&2; close_chat; clear_search; exit 1; fi
copy_chat_text "$OUT" "$SINCE" >&2
close_chat; clear_search
python3 $KT_DIR/recent.py "$OUT" "$SINCE"
