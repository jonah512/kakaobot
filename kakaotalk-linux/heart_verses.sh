#!/bin/bash
# usage: heart_verses.sh [--dry-run] [--since "YYYY-MM-DD HH:MM"] [--room "<exact title>"]
# Hearts (공감 reaction) Bible-verse messages in 2부경찬팀 Sola Scriptura newer than state/hearts.json:last_ts. Never sends text.
export DISPLAY=:4
exec 9>/workspace/kakaotalk-linux/.kt.lock
flock -w 120 9 || { echo "lock busy" >&2; exit 3; }
timeout 600 python3 /workspace/kakaotalk-linux/heart_verses.py "$@"; rc=$?
pkill -f "xclip -selection clipboard" 2>/dev/null
exit $rc
