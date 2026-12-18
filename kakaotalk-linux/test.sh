#!/bin/bash
# usage: test.sh TAG [extra env assignments...]
TAG=$1; shift
S=/workspace/kakaotalk-linux/shots
export DISPLAY=:4 WINEPREFIX=/home/box/.wine-kakaotalk LANG=ko_KR.UTF-8 LC_ALL=ko_KR.UTF-8 WINEDEBUG=fixme-all
pkill -f KakaoTalkUI.exe; wineserver -k 2>/dev/null; sleep 2
KT=$WINEPREFIX/drive_c/users/box/AppData/Local/Programs/Kakao/KakaoTalk/bin
cd $KT
env "$@" ${WINECMD:-wine} $KT/KakaoTalkUI.exe > /tmp/kt-$TAG.log 2>&1 &
for i in $(seq 1 60); do sleep 1; L=$(wmctrl -lG | awk '$8 ~ /카카오톡|KakaoTalk/ && $5>300 {print; exit}'); [ -n "$L" ] && break; done
sleep 4; L=$(wmctrl -lG | awk '$8 ~ /카카오톡|KakaoTalk/ && $5>300 {print; exit}')
shot(){ ffmpeg -y -hide_banner -loglevel error -f x11grab -draw_mouse 0 -video_size 1920x1200 -i :4.0 -frames:v 1 $S/$TAG-$1.png; }
read W _ X Y WIDTH HEIGHT _ <<<"$L"; echo "win $W $X $Y $WIDTH $HEIGHT"
echo "$X $Y $WIDTH $HEIGHT" > /tmp/kt-geo
shot 1start
# email field ~ (195,243) rel in 390x640 window
xdotool mousemove $((X+195)) $((Y+243)) click 1; sleep 0.7
xdotool type --delay 120 'test'; sleep 1.5; shot 2typed
xdotool key ctrl+a BackSpace; sleep 1.5; shot 3cleared
xdotool mousemove $((X+195)) $((Y+405)) click 1; sleep 5; shot 4qr
xdotool windowminimize $W; sleep 2; wmctrl -ia $W; sleep 2; shot 5qr-repaint
