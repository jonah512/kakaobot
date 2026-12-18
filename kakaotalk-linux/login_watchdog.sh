#!/bin/bash
# KakaoTalk login watchdog (Wine, DISPLAY :4).
# Checks login state every 90s without opening rooms. On logout / password form /
# QR / network-error popup, takes .kt.lock and fully restarts KakaoTalk
# (wineserver -k, then relaunch) up to twice per episode with a few minutes
# between. Only if still logged out after those restarts, tries the saved
# password once. Password is read only from .secret/kakao_pw and is never
# logged or echoed. If still logged out (or a QR / 2FA / captcha screen
# remains), writes state/LOGIN_NEEDS_HUMAN and stops retrying (does not
# refresh a QR code).
set -u
export DISPLAY="${DISPLAY:-:4}"
export LANG=ko_KR.UTF-8 LC_ALL=ko_KR.UTF-8
DIR=/workspace/kakaotalk-linux
cd "$DIR" || exit 1
mkdir -p "$DIR/state" "$DIR/.secret"
chmod 700 "$DIR/.secret" 2>/dev/null || true

cmd=${1:-run}
case "$cmd" in
  detect|--detect|--once|status|--status)
    exec python3 "$DIR/login_watchdog.py" "$@"
    ;;
esac

exec 8>"$DIR/.login_watchdog.lock"
if ! flock -n 8; then
  echo "login_watchdog already running" >&2
  exit 0
fi
echo $$ > "$DIR/state/login_watchdog.pid"
# Keep this shell alive (holds the lock) so `pkill -f login_watchdog.sh` can stop it.
python3 "$DIR/login_watchdog.py" run
