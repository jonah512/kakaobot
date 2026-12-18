#!/bin/bash
# Background key harvester: every 60s scan KakaoTalk memory for newly opened DB keys.
# Start: setsid nohup /workspace/kakao-db/harvester.sh >/dev/null 2>&1 &
cd /workspace/kakao-db || exit 1
exec 9>.harvester.lock
flock -n 9 || exit 0   # already running
while true; do
  n=$(nice -n 10 timeout 60 ./kakao_db.py harvest 2>&1 | tail -1)
  case "$n" in 0\ new*) ;; *) echo "$(date '+%F %T') $n" >> harvester.log ;; esac
  sleep 60
done
