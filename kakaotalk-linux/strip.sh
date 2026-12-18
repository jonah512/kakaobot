#!/bin/bash
# strip.sh TAG -> crop the 4 shots (window region recorded in /tmp/kt-geo) and hstack
T=$1; cd /workspace/kakaotalk-linux/shots; read X Y W H < /tmp/kt-geo
for f in 1start 2typed 3cleared 4qr; do ffmpeg -y -hide_banner -loglevel error -i $T-$f.png -vf crop=$W:$H:$X:$Y c-$T-$f.png; done
ffmpeg -y -hide_banner -loglevel error -i c-$T-1start.png -i c-$T-2typed.png -i c-$T-3cleared.png -i c-$T-4qr.png -filter_complex hstack=4 $T-strip.png
