#!/usr/bin/env python3
"""KakaoTalk login watchdog for the Wine client on DISPLAY :4.

Detects logged-in vs logged-out from the window list and (when needed) a
screenshot of the auth window. Never opens rooms, never sends, never reacts.
On logout / password form / QR / network-error popup, the first action is a
full restart (wineserver -k, then relaunch), up to twice per episode with a
few minutes between. Only if still logged out after those restarts is the
saved password tried once. The password is read only from .secret/kakao_pw
and is never logged, printed, or written anywhere else.
"""
from __future__ import annotations

import fcntl
import json
import os
import subprocess
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageChops, ImageStat

DIR = Path("/workspace/kakaotalk-linux")
STATE_DIR = DIR / "state"
LOG = STATE_DIR / "login_watchdog.log"
STATE_FILE = STATE_DIR / "login_watchdog.state"
HUMAN_FLAG = STATE_DIR / "LOGIN_NEEDS_HUMAN"
PW_FILE = DIR / ".secret" / "kakao_pw"
KT_LOCK = DIR / ".kt.lock"
TEMPLATE = STATE_DIR / "templates" / "error_network_dialog.png"
LAUNCHER = Path("/home/box/.local/bin/kakaotalk")
HARVESTER = Path("/workspace/kakao-db/harvester.sh")
LOGIN_LIST = Path(
    "/home/box/.wine-kakaotalk/drive_c/users/box/AppData/Local/Kakao/Talk/users/login_list.json"
)
TZ = ZoneInfo("America/Toronto")
DISPLAY = os.environ.get("DISPLAY", ":4")
ENV = dict(os.environ, DISPLAY=DISPLAY, LANG="ko_KR.UTF-8", LC_ALL="ko_KR.UTF-8")
INTERVAL = 90
KT_LOCK_TIMEOUT = 120
WINEPREFIX = os.environ.get("WINEPREFIX", "/home/box/.wine-kakaotalk")
MAX_RESTARTS_PER_EPISODE = 2
RESTART_GAP_SEC = 180
RESTART_WINDOW_WAIT_SEC = 60

# Auth window (password form / QR) is 390x640. Main list is maximized ~1920x1200.
# Error dialog captured at 270x143.
# Clicks inside the auth window are relative to its top-left content origin.
PWD_FIELD = (194, 325)
ACCOUNT_FIELD = (194, 282)
LOGIN_BTN = (193, 405)
# 확인 button inside the 270x143 network-error dialog
OK_IN_DIALOG = (134, 102)

KNOWN_NETWORK_ERROR = (
    "일시적인 장애이거나 네트워크 문제일 수 있습니다. 잠시 후 다시 이용해주세요."
)

HUMAN_KEYWORDS = (
    "QR 코드로 로그인",
    "QR코드로 로그인",
    "기기 인증",
    "휴대폰 인증",
    "2단계",
    "2차 인증",
    "인증번호",
    "captcha",
    "CAPTCHA",
    "로봇이 아닙니다",
    "보안문자",
)


def now() -> datetime:
    return datetime.now(TZ)


def ts() -> str:
    return now().strftime("%Y-%m-%d %H:%M:%S %Z")


def log(msg: str) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    line = f"{ts()}  {msg}"
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")
    # Never print secrets; this logger is not given the password.
    print(line, flush=True)


def sh(cmd, timeout=30) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd,
        shell=True,
        env=ENV,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def load_state() -> dict:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {
        "consecutive_failures": 0,
        "password_attempts": 0,
        "password_attempted_this_logout": False,
        "restarts_this_episode": 0,
        "last_restart_epoch": None,
        "last_state": None,
        "last_action": None,
    }


def save_state(st: dict) -> None:
    STATE_FILE.write_text(json.dumps(st, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def seconds_since_restart(st: dict) -> float | None:
    ep = st.get("last_restart_epoch")
    if ep is None:
        return None
    try:
        return time.time() - float(ep)
    except (TypeError, ValueError):
        return None


def default_account() -> str:
    """Prefer the email Kakao itself last stored; do not invent a different spelling."""
    try:
        data = json.loads(LOGIN_LIST.read_text(encoding="utf-8"))
        emails = data.get("emails") or []
        if emails and isinstance(emails[0], str) and "@" in emails[0]:
            return emails[0].strip()
    except Exception:
        pass
    return "hyugrae.cho@gmail.com"


def process_running() -> bool:
    r = sh("pgrep -f '[K]akaoTalkUI.exe'")
    return r.returncode == 0


def windows() -> list[dict]:
    out = []
    r = sh("wmctrl -lGx")
    for line in (r.stdout or "").splitlines():
        # id desk x y w h class host title...
        p = line.split(None, 8)
        if len(p) < 8:
            continue
        title = p[8].strip() if len(p) >= 9 else ""
        out.append(
            dict(
                id=p[0],
                x=int(p[2]),
                y=int(p[3]),
                w=int(p[4]),
                h=int(p[5]),
                cls=p[6],
                title=title,
            )
        )
    return out


def is_kakao_class(cls: str) -> bool:
    c = (cls or "").lower()
    return "kakao" in c or "wine" in c


def is_auth_geom(w: dict) -> bool:
    return 330 <= w["w"] <= 470 and 560 <= w["h"] <= 720


def is_main_geom(w: dict) -> bool:
    return w["w"] >= 700 or (w["w"] >= 500 and w["h"] >= 800)


def is_dialog_geom(w: dict) -> bool:
    return 180 <= w["w"] <= 420 and 80 <= w["h"] <= 280


def kakao_windows() -> list[dict]:
    wins = []
    for w in windows():
        title = w["title"]
        if title in ("",) and not is_kakao_class(w["cls"]):
            continue
        if title in ("xfce4-panel", "Desktop", "xfce4-notifyd"):
            continue
        if "panel" in title.lower() or "xfce" in title.lower():
            continue
        if "Chrome" in title or "Chromium" in title:
            continue
        # Kakao main/auth title is 카카오톡; dialogs may have empty or short titles.
        if title == "카카오톡" or is_kakao_class(w["cls"]) or (
            is_dialog_geom(w) and is_kakao_class(w["cls"])
        ):
            wins.append(w)
            continue
        # Chat rooms have other titles and ~380x640 geometry — ignore for auth detection.
    # If class matching missed (some Wine setups), also take exact-title 카카오톡.
    if not wins:
        for w in windows():
            if w["title"] == "카카오톡":
                wins.append(w)
    return wins


def grab_screen(path: Path | None = None) -> Image.Image:
    path = path or Path("/tmp/kt_watchdog_screen.png")
    sh(
        f"ffmpeg -y -hide_banner -loglevel error -f x11grab -draw_mouse 0 "
        f"-video_size 1920x1200 -i {DISPLAY}.0 -frames:v 1 {path}"
    )
    return Image.open(path).convert("RGB")


def crop_win(img: Image.Image, w: dict) -> Image.Image:
    x, y, ww, hh = w["x"], w["y"], w["w"], w["h"]
    x = max(0, x)
    y = max(0, y)
    return img.crop((x, y, min(1920, x + ww), min(1200, y + hh)))


def _is_yellow(p) -> bool:
    r, g, b = p[:3]
    return r > 230 and g > 200 and b < 60


def _is_white(p) -> bool:
    r, g, b = p[:3]
    return r > 240 and g > 240 and b > 240


def _is_dark(p) -> bool:
    r, g, b = p[:3]
    return r < 40 and g < 40 and b < 40


def _yellow_button_center(img: Image.Image):
    px = img.load()
    w, h = img.size
    pts = [
        (x, y)
        for y in range(h)
        for x in range(w)
        if (lambda p: p[0] > 220 and p[1] > 170 and p[2] < 80)(px[x, y])
    ]
    if len(pts) < 200:
        return None
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    # Require a compact blob (the 확인 button is ~222x32)
    if max(xs) - min(xs) > 300 or max(ys) - min(ys) > 80:
        return None
    return ((min(xs) + max(xs)) // 2, (min(ys) + max(ys)) // 2)


def _white_bands(img: Image.Image, y0: int, y1: int, min_w: int = 180) -> list[tuple]:
    px = img.load()
    w, h = img.size
    rows = []
    for y in range(max(0, y0), min(h, y1)):
        xs = [x for x in range(w) if _is_white(px[x, y])]
        if len(xs) >= min_w:
            rows.append((y, min(xs), max(xs)))
    if not rows:
        return []
    bands = []
    group = [rows[0]]
    for rec in rows[1:]:
        if rec[0] == group[-1][0] + 1:
            group.append(rec)
        else:
            bands.append(group)
            group = [rec]
    bands.append(group)
    out = []
    for g in bands:
        ys = [r[0] for r in g]
        out.append((ys[0], ys[-1], min(r[1] for r in g), max(r[2] for r in g)))
    return out


def _large_dark_square(img: Image.Image) -> bool:
    """QR screen has a large high-contrast square (~270px) on a white background."""
    px = img.load()
    w, h = img.size
    rows = []
    for y in range(h):
        xs = [x for x in range(w) if _is_dark(px[x, y])]
        if len(xs) >= 80:
            rows.append((y, min(xs), max(xs), len(xs)))
    if not rows:
        return False
    # cluster
    groups = []
    g = [rows[0]]
    for rec in rows[1:]:
        if rec[0] <= g[-1][0] + 2:
            g.append(rec)
        else:
            groups.append(g)
            g = [rec]
    groups.append(g)
    for g in groups:
        y0, y1 = g[0][0], g[-1][0]
        x0, x1 = min(r[1] for r in g), max(r[2] for r in g)
        hh, ww = y1 - y0 + 1, x1 - x0 + 1
        if hh >= 180 and ww >= 180:
            return True
    return False


def _yellow_ratio(img: Image.Image) -> float:
    px = img.load()
    w, h = img.size
    n = 0
    step = 4
    total = 0
    for y in range(0, h, step):
        for x in range(0, w, step):
            total += 1
            if _is_yellow(px[x, y]):
                n += 1
    return n / max(1, total)


def _white_ratio(img: Image.Image) -> float:
    px = img.load()
    w, h = img.size
    n = 0
    step = 4
    total = 0
    for y in range(0, h, step):
        for x in range(0, w, step):
            total += 1
            if _is_white(px[x, y]):
                n += 1
    return n / max(1, total)


def classify_auth_image(img: Image.Image) -> str:
    """Return 'password_form' | 'qr' | 'unknown_auth' for a 390x640-ish crop."""
    if img.size[0] < 200 or img.size[1] < 200:
        return "unknown_auth"
    yratio = _yellow_ratio(img)
    wratio = _white_ratio(img)
    bands = _white_bands(img, 220, 360, min_w=160)
    field_like = [b for b in bands if (b[1] - b[0]) >= 24]
    has_fields = len(field_like) >= 2
    has_qr = _large_dark_square(img)
    # Password form is a yellow page with two white input fields.
    if yratio >= 0.35 and has_fields and not has_qr:
        return "password_form"
    # QR page is a white page with a large dark square; little or no yellow.
    if has_qr and wratio >= 0.35 and yratio < 0.15:
        return "qr"
    if has_qr:
        return "qr"
    if yratio >= 0.35 and has_fields:
        return "password_form"
    return "unknown_auth"


def match_network_dialog(img: Image.Image) -> bool:
    if not TEMPLATE.exists():
        return _yellow_button_center(img) is not None and img.size[0] <= 420
    try:
        tmpl = Image.open(TEMPLATE).convert("RGB")
        if img.size[0] < tmpl.size[0] or img.size[1] < tmpl.size[1]:
            # maybe the crop includes chrome; try button heuristic
            return _yellow_button_center(img) is not None
        # compare by resizing crop to template if close, or search topleft content
        cand = img
        if img.size != tmpl.size:
            # try cropping a tmpl-sized region with the yellow button
            ctr = _yellow_button_center(img)
            if ctr:
                # template button at (134, 102)
                x0 = max(0, ctr[0] - OK_IN_DIALOG[0])
                y0 = max(0, ctr[1] - OK_IN_DIALOG[1])
                cand = img.crop((x0, y0, x0 + tmpl.size[0], y0 + tmpl.size[1]))
            else:
                cand = img.resize(tmpl.size)
        if cand.size != tmpl.size:
            cand = cand.resize(tmpl.size)
        diff = ImageChops.difference(cand, tmpl)
        mean = ImageStat.Stat(diff).mean
        # mean RGB difference; template match if small
        if sum(mean) / 3 < 25:
            return True
    except Exception:
        pass
    return _yellow_button_center(img) is not None and 80 <= img.size[1] <= 280


def account_seems_filled(auth_img: Image.Image) -> bool:
    """The account field is a white band around y=265-299; filled text is dark."""
    w, h = auth_img.size
    # Scale relative coords if the crop is not exactly 390x640
    sx = w / 390.0
    sy = h / 640.0
    y0, y1 = int(270 * sy), int(295 * sy)
    x0, x1 = int(90 * sx), int(300 * sx)
    px = auth_img.load()
    dark = 0
    total = 0
    for y in range(max(0, y0), min(h, y1)):
        for x in range(max(0, x0), min(w, x1)):
            r, g, b = px[x, y][:3]
            total += 1
            if r < 80 and g < 80 and b < 80:
                dark += 1
    return dark > 30


def detect() -> dict:
    """Cheap state detection. Screenshots only if an auth/dialog window is present."""
    running = process_running()
    wins = windows()
    kws = []
    # Prefer class+title filter; fall back to title 카카오톡 and small wine dialogs.
    for w in wins:
        if w["title"] == "카카오톡" or (
            is_kakao_class(w["cls"])
            and w["title"] not in ("xfce4-panel",)
            and "Chrome" not in w["title"]
            and "panel" not in w["title"].lower()
        ):
            kws.append(w)

    main = [w for w in kws if w["title"] == "카카오톡" and is_main_geom(w)]
    auth = [w for w in kws if w["title"] == "카카오톡" and is_auth_geom(w)]
    dialogs = [w for w in kws if is_dialog_geom(w)]

    info = {
        "running": running,
        "main": main[0] if main else None,
        "auth": auth[0] if auth else None,
        "dialog": None,
        "auth_kind": None,
        "error_text": "",
        "state": "unknown",
        "windows": [
            {k: w[k] for k in ("id", "x", "y", "w", "h", "title", "cls")} for w in kws
        ],
    }

    if not running:
        info["state"] = "not_running"
        return info

    screen = None

    def screen_img():
        nonlocal screen
        if screen is None:
            screen = grab_screen()
        return screen

    # Dialogs first — a network-error popup means the session is gone even if
    # the main window has not yet been replaced by the login form.
    for d in dialogs:
        crop = crop_win(screen_img(), d)
        if match_network_dialog(crop) or _yellow_button_center(crop):
            info["dialog"] = d
            if match_network_dialog(crop) or TEMPLATE.exists():
                info["error_text"] = KNOWN_NETWORK_ERROR
            else:
                info["error_text"] = f"small dialog {d['w']}x{d['h']} title={d['title']!r}"
            info["state"] = "logged_out"
            info["auth_kind"] = "error_dialog"
            return info

    if auth:
        crop = crop_win(screen_img(), auth[0])
        kind = classify_auth_image(crop)
        info["auth_kind"] = kind
        if kind == "qr":
            info["state"] = "qr_required"
            info["error_text"] = "QR 코드로 로그인할 수 있습니다"
            return info
        if kind == "password_form":
            info["state"] = "logged_out"
            return info
        info["state"] = "needs_human"
        info["error_text"] = "unknown auth screen (not password form, not recognized QR)"
        return info

    if main:
        info["state"] = "logged_in"
        return info

    # Process up but no recognizable window yet (starting / off-screen).
    info["state"] = "starting"
    return info


def write_human(reason: str, detail: str = "") -> None:
    body = (
        f"time: {ts()}\n"
        f"reason: {reason}\n"
        f"detail: {detail}\n"
        "The login watchdog will not retry until KakaoTalk is logged in again "
        "or this flag file is removed.\n"
    )
    HUMAN_FLAG.write_text(body, encoding="utf-8")
    log(f"state=needs_human  action=write_LOGIN_NEEDS_HUMAN  result={reason}  {detail}")


def clear_human_if_logged_in() -> None:
    if HUMAN_FLAG.exists():
        HUMAN_FLAG.unlink()
        log("state=logged_in  action=clear_LOGIN_NEEDS_HUMAN  result=ok")


def acquire_kt_lock(timeout: int = KT_LOCK_TIMEOUT):
    KT_LOCK.touch(exist_ok=True)
    fh = open(KT_LOCK, "a")
    deadline = time.time() + timeout
    while True:
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return fh
        except BlockingIOError:
            if time.time() >= deadline:
                fh.close()
                return None
            time.sleep(0.3)


def release_kt_lock(fh) -> None:
    if not fh:
        return
    try:
        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
    finally:
        fh.close()


def click(x: int, y: int) -> None:
    sh(f"xdotool mousemove {int(x)} {int(y)}")
    time.sleep(0.25)
    sh("xdotool mousedown 1")
    time.sleep(0.08)
    sh("xdotool mouseup 1")
    time.sleep(0.4)


def focus(win_id: str) -> None:
    sh(f"xdotool windowactivate --sync {win_id}")
    time.sleep(0.4)


def win_origin(w: dict) -> tuple[int, int]:
    """Prefer xdotool geometry; fall back to wmctrl."""
    r = sh(f"xdotool getwindowgeometry --shell {w['id']}")
    vals = {}
    for line in (r.stdout or "").splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            vals[k] = v
    try:
        return int(vals["X"]), int(vals["Y"])
    except Exception:
        return w["x"], w["y"]


def scale_pt(w: dict, pt: tuple[int, int]) -> tuple[int, int]:
    ox, oy = win_origin(w)
    sx = w["w"] / 390.0
    sy = w["h"] / 640.0
    return int(ox + pt[0] * sx), int(oy + pt[1] * sy)


def clear_clipboard() -> None:
    try:
        sh("printf '' | xclip -selection clipboard")
        sh("printf '' | xclip -selection primary")
    except Exception:
        pass
    sh("pkill -f 'xclip -selection clipboard' || true")
    sh("pkill -x xclip || true")


def paste_from_file(path: Path) -> None:
    """Load a file into the clipboard, Ctrl+V, then wipe the clipboard and xclip."""
    if not path.exists() or path.stat().st_size == 0:
        raise RuntimeError(f"missing or empty file: {path}")
    # xclip -i reads the file; the path is not secret, only the contents are.
    proc = subprocess.Popen(
        ["xclip", "-selection", "clipboard", "-i", str(path)],
        env=ENV,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        pass
    time.sleep(0.2)
    sh("xdotool key ctrl+v")
    time.sleep(0.4)
    clear_clipboard()


def dismiss_dialog(det: dict) -> str:
    d = det.get("dialog")
    if not d:
        return "no_dialog"
    focus(d["id"])
    time.sleep(0.3)
    # Click the yellow 확인 button, located from a fresh screenshot.
    img = grab_screen()
    crop = crop_win(img, d)
    ctr = _yellow_button_center(crop)
    if ctr:
        click(d["x"] + ctr[0], d["y"] + ctr[1])
    else:
        ox, oy = win_origin(d)
        click(ox + OK_IN_DIALOG[0], oy + OK_IN_DIALOG[1])
    time.sleep(1.5)
    return "clicked_ok"


def relaunch() -> str:
    if process_running():
        return "already_running"
    log("state=not_running  action=relaunch  result=starting")
    subprocess.Popen(
        [str(LAUNCHER)],
        env=ENV,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    for _ in range(40):
        time.sleep(1)
        if process_running():
            # Give the login/main window time to appear
            for __ in range(20):
                time.sleep(0.5)
                d = detect()
                if d["state"] in ("logged_in", "logged_out", "qr_required", "needs_human"):
                    if d["state"] == "logged_in":
                        harvest_after_restart("relaunch")
                    return f"relaunched:{d['state']}"
            return "relaunched:starting"
    return "relaunch_failed"


def full_restart() -> str:
    """Kill this Wine prefix and relaunch KakaoTalk. Caller must hold .kt.lock."""
    log("action=full_restart  result=wineserver_kill")
    env = dict(ENV, WINEPREFIX=WINEPREFIX)
    try:
        subprocess.run(
            ["wineserver", "-k"],
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except Exception as e:
        return f"wineserver_kill_failed:{type(e).__name__}"

    dead = False
    for _ in range(40):
        if not process_running():
            dead = True
            break
        time.sleep(0.5)
    if not dead:
        return "wineserver_kill_timeout"

    time.sleep(2)

    log("action=full_restart  result=relaunch")
    subprocess.Popen(
        [str(LAUNCHER)],
        env=dict(ENV, WINEPREFIX=WINEPREFIX, DISPLAY=DISPLAY),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )

    deadline = time.time() + RESTART_WINDOW_WAIT_SEC
    last = "waiting"
    while time.time() < deadline:
        time.sleep(1)
        if not process_running():
            last = "not_running"
            continue
        try:
            d = detect()
        except Exception:
            last = "detect_error"
            continue
        last = d["state"]
        if d["state"] in ("logged_in", "logged_out", "qr_required", "needs_human"):
            hv = ensure_harvester()
            hn = harvest_after_restart("full_restart") if d["state"] == "logged_in" else "skipped_not_logged_in"
            return f"restarted:{d['state']}:harvester={hv}:harvest={hn}"
    hv = ensure_harvester()
    return f"restarted:{last}:harvester={hv}:harvest=deferred_to_post_login"


def ensure_harvester() -> str:
    r = sh("pgrep -f '/workspace/kakao-db/harvester.sh'")
    if r.returncode == 0:
        return "harvester_already_running"
    subprocess.Popen(
        ["setsid", "nohup", str(HARVESTER)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
        cwd="/workspace/kakao-db",
    )
    time.sleep(0.5)
    r2 = sh("pgrep -f '/workspace/kakao-db/harvester.sh'")
    return "harvester_started" if r2.returncode == 0 else "harvester_start_failed"


KAKAO_DB = Path("/workspace/kakao-db/kakao_db.py")
KEYS_JSON = Path("/workspace/kakao-db/.secret/keys.json")
KAKAO_DIR_GLOB = "/home/box/.wine-kakaotalk/drive_c/users/box/AppData/Local/Kakao/Talk/users/*/"


def kakao_pid() -> str:
    r = sh("pgrep -f '[K]akaoTalkUI.exe'")
    return (r.stdout or "").split()[0] if r.returncode == 0 and (r.stdout or "").split() else ""


def harvest_now(reason: str) -> str:
    """Run one read-only key harvest (scans KakaoTalk process memory, opens no rooms)."""
    try:
        r = subprocess.run(
            ["nice", "-n", "10", str(KAKAO_DB), "harvest"],
            capture_output=True, text=True, timeout=120, cwd="/workspace/kakao-db",
        )
        out = (r.stdout or "").strip().splitlines()
        res = out[-1] if out else f"rc={r.returncode}"
    except Exception as e:
        res = f"error:{type(e).__name__}"
    log(f"action=harvest_now  reason={reason}  result={res}")
    return res


def harvest_after_restart(reason: str) -> str:
    """Keys appear in memory only once KakaoTalk opens each DB, so harvest now and again a bit later."""
    time.sleep(5)
    a = harvest_now(reason + ":t+5")
    time.sleep(25)
    b = harvest_now(reason + ":t+30")
    return f"{a}|{b}"


def keys_lost() -> str:
    """Return a reason string if stored keys no longer match files, or KakaoTalk pid changed."""
    try:
        keys = json.loads(KEYS_JSON.read_text())
    except Exception:
        return "keys_json_unreadable"
    import glob as _g
    dirs = [d for d in _g.glob(KAKAO_DIR_GLOB) if "_backup_" not in d and os.path.exists(d + "talkUser.edb")]
    if not dirs:
        return ""
    base = max(dirs, key=lambda d: os.path.getmtime(d + "talkUser.edb"))
    stale = 0
    for rel, ent in keys.items():
        try:
            with open(base + rel, "rb") as f:
                if f.read(16).hex() != ent.get("salt"):
                    stale += 1
        except FileNotFoundError:
            stale += 1
        except OSError:
            pass
    return f"stale_keys={stale}" if stale else ""


def ensure_all_tab() -> str:
    """After a successful login, maximize the main window and leave the list on 전체."""
    d = detect()
    main = d.get("main")
    if not main:
        # wait a bit for the main window
        for _ in range(20):
            time.sleep(0.5)
            d = detect()
            main = d.get("main")
            if main:
                break
    if not main:
        return "no_main_window"
    sh(f"wmctrl -i -r {main['id']} -b add,maximized_vert,maximized_horz")
    time.sleep(0.6)
    focus(main["id"])
    click(32, 105)  # chat-list icon
    time.sleep(0.8)
    img = grab_screen()
    px = img.load()
    on_all = sum(px[92, 98][:3]) < 60 and sum(px[150, 98][:3]) > 600
    if not on_all:
        click(107, 86)
        time.sleep(1.2)
        img = grab_screen()
        px = img.load()
        on_all = sum(px[92, 98][:3]) < 60 and sum(px[150, 98][:3]) > 600
        if not on_all:
            return "failed_switch_all_tab"
        return "switched_to_all_tab"
    return "already_all_tab"


def fill_account_if_needed(auth: dict, auth_img: Image.Image) -> str:
    if account_seems_filled(auth_img):
        return "account_prefilled"
    email = default_account()
    # Paste via a temp file so the address is not argv of xdotool type.
    tmp = Path("/dev/shm/kt_acct")
    try:
        tmp.write_text(email, encoding="utf-8")
        tmp.chmod(0o600)
        focus(auth["id"])
        click(*scale_pt(auth, ACCOUNT_FIELD))
        time.sleep(0.2)
        sh("xdotool key ctrl+a")
        time.sleep(0.15)
        paste_from_file(tmp)
        return f"account_pasted:{email}"
    finally:
        try:
            tmp.unlink()
        except Exception:
            pass
        clear_clipboard()


def try_password_login(auth: dict) -> str:
    """Paste the password once and click 로그인. Never logs the password."""
    if not PW_FILE.exists() or PW_FILE.stat().st_size == 0:
        return "no_password_file"
    img = grab_screen()
    crop = crop_win(img, auth)
    acct = fill_account_if_needed(auth, crop)
    focus(auth["id"])
    click(*scale_pt(auth, PWD_FIELD))
    time.sleep(0.2)
    sh("xdotool key ctrl+a")
    time.sleep(0.15)
    try:
        paste_from_file(PW_FILE)
    finally:
        clear_clipboard()
    time.sleep(0.3)
    click(*scale_pt(auth, LOGIN_BTN))
    # Wait for main, QR, error dialog, or timeout. Do not click anything else
    # (especially not a QR refresh).
    deadline = time.time() + 45
    last = "waiting"
    while time.time() < deadline:
        time.sleep(1.5)
        d = detect()
        last = d["state"]
        if d["state"] == "logged_in":
            return f"ok account={acct}"
        if d["state"] == "qr_required":
            return f"qr_required account={acct}"
        if d["state"] == "needs_human":
            return f"needs_human account={acct} err={d.get('error_text','')}"
        if d.get("dialog"):
            return f"error_dialog account={acct} err={d.get('error_text','')}"
        # still on password form: maybe a delayed error; keep waiting a bit
    return f"timeout state={last} account={acct}"


def recover(det: dict, st: dict) -> dict:
    """Attempt recovery while holding .kt.lock.

    First action on logout / password form / QR / network-error popup is a
    full KakaoTalk restart (wineserver -k, then relaunch), up to
    MAX_RESTARTS_PER_EPISODE times with RESTART_GAP_SEC between them.
    Only if still logged out after those restarts is the saved password tried
    once. QR / 2FA / captcha after the restarts writes LOGIN_NEEDS_HUMAN
    without a password attempt.
    """
    result = {"action": "none", "result": ""}
    if HUMAN_FLAG.exists():
        result["action"] = "wait_human"
        result["result"] = "LOGIN_NEEDS_HUMAN present; not retrying"
        return result

    # Don't kill a just-relaunched process that has not shown a window yet.
    if det["state"] == "starting":
        elapsed_start = seconds_since_restart(st)
        if elapsed_start is not None and elapsed_start < RESTART_WINDOW_WAIT_SEC:
            result["action"] = "wait_window"
            result["result"] = f"restarted {elapsed_start:.0f}s ago; waiting for window"
            return result

    restarts = int(st.get("restarts_this_episode") or 0)
    elapsed = seconds_since_restart(st)

    if restarts >= MAX_RESTARTS_PER_EPISODE:
        should_restart = False
        wait_gap = False
    elif restarts == 0 or elapsed is None:
        should_restart = True
        wait_gap = False
    elif elapsed < RESTART_GAP_SEC:
        should_restart = False
        wait_gap = True
    else:
        should_restart = True
        wait_gap = False

    if wait_gap:
        remain = max(0, int(RESTART_GAP_SEC - (elapsed or 0)))
        result["action"] = "wait_restart_gap"
        result["result"] = (
            f"restart {restarts}/{MAX_RESTARTS_PER_EPISODE} done; "
            f"next in {remain}s"
        )
        return result

    lock = acquire_kt_lock()
    if lock is None:
        result["action"] = "lock_busy"
        result["result"] = "could not take .kt.lock within timeout"
        return result
    try:
        # Re-detect under the lock in case another worker already logged in.
        det = detect()
        if det["state"] == "logged_in":
            result["action"] = "none"
            result["result"] = "already_logged_in_under_lock"
            return result

        actions: list[str] = []

        if should_restart:
            outcome = full_restart()
            st["restarts_this_episode"] = restarts + 1
            st["last_restart_epoch"] = time.time()
            actions.append("full_restart=" + outcome)
            det = detect()

            if det["state"] == "logged_in":
                st["consecutive_failures"] = 0
                st["password_attempted_this_logout"] = False
                st["restarts_this_episode"] = 0
                st["last_restart_epoch"] = None
                tab = ensure_all_tab()
                hv = ensure_harvester()
                actions.append("tab=" + tab)
                actions.append("harvester=" + hv)
                result["action"] = ",".join(actions)
                result["result"] = "logged_in"
                return result

            if st["restarts_this_episode"] < MAX_RESTARTS_PER_EPISODE:
                result["action"] = ",".join(actions)
                result["result"] = (
                    f"still {det['state']} after restart "
                    f"{st['restarts_this_episode']}/{MAX_RESTARTS_PER_EPISODE}; "
                    f"will retry after {RESTART_GAP_SEC}s"
                )
                return result
            # Two restarts done; fall through to password or human.

        # Exhausted restarts (this call or a previous one).
        if det["state"] in ("qr_required", "needs_human") or det.get("auth_kind") in (
            "qr",
            "unknown_auth",
        ):
            kind = det.get("auth_kind") or det["state"]
            reason = "QR required" if "qr" in str(kind) else "auth screen needs human"
            detail = det.get("error_text") or kind
            write_human(
                reason,
                f"Still {detail} after {st.get('restarts_this_episode') or restarts} full restart(s). "
                "Not clicking or refreshing QR.",
            )
            actions.append(f"stop={reason}")
            result["action"] = ",".join(actions) if actions else f"stop={reason}"
            result["result"] = reason
            return result

        if det["state"] == "logged_in":
            result["action"] = ",".join(actions) or "none"
            result["result"] = "logged_in"
            return result

        if det["state"] in ("starting", "not_running"):
            write_human(
                "restart did not restore session",
                f"state={det['state']} after {st.get('restarts_this_episode') or restarts} full restart(s).",
            )
            actions.append("stop=restart_failed")
            result["action"] = ",".join(actions)
            result["result"] = "restart_failed"
            return result

        # Password form (logged_out with an auth window), after restarts.
        if st.get("password_attempted_this_logout"):
            st["consecutive_failures"] = int(st.get("consecutive_failures") or 0) + 1
            write_human(
                "password login did not succeed",
                "Restarts and a password attempt already completed for this logout; "
                "the app is still logged out. Not retrying (Kakao may require QR).",
            )
            result["action"] = ",".join(actions + ["stop=already_attempted"])
            result["result"] = "already_attempted"
            return result

        auth = det.get("auth")
        if not auth:
            write_human(
                "still logged out after restarts",
                f"No auth window after {st.get('restarts_this_episode') or restarts} full restart(s).",
            )
            actions.append("stop=no_auth_window")
            result["action"] = ",".join(actions)
            result["result"] = "no_auth_window"
            return result

        # Try the password exactly once, only after the restarts.
        st["password_attempted_this_logout"] = True
        st["password_attempts"] = int(st.get("password_attempts") or 0) + 1
        actions.append("password_try")
        outcome = try_password_login(auth)
        actions.append("password_result=" + outcome)
        # outcome may contain the account-fill status but never the password.
        if outcome.startswith("ok"):
            st["consecutive_failures"] = 0
            st["password_attempted_this_logout"] = False
            st["restarts_this_episode"] = 0
            st["last_restart_epoch"] = None
            tab = ensure_all_tab()
            hv = ensure_harvester()
            actions.append("tab=" + tab)
            actions.append("harvester=" + hv)
            result["action"] = ",".join(actions)
            result["result"] = "logged_in"
            return result
        if "qr_required" in outcome:
            write_human(
                "QR required",
                "Password login was attempted once after restarts and Kakao presented "
                "a QR-code login screen. Watchdog will not refresh the QR or retry the password.",
            )
            result["action"] = ",".join(actions)
            result["result"] = "QR required"
            return result
        if "needs_human" in outcome:
            write_human("auth screen needs human", outcome)
            result["action"] = ",".join(actions)
            result["result"] = "needs_human"
            return result
        # error dialog or timeout after the single password try
        st["consecutive_failures"] = int(st.get("consecutive_failures") or 0) + 1
        write_human(
            "password login did not succeed",
            "A full restart was tried (up to twice) and one password attempt did not "
            "restore the session. Not retrying automatically.",
        )
        result["action"] = ",".join(actions)
        result["result"] = outcome
        return result
    finally:
        clear_clipboard()
        release_kt_lock(lock)


def format_det(det: dict) -> str:
    parts = [f"state={det['state']}"]
    if det.get("auth_kind"):
        parts.append(f"auth={det['auth_kind']}")
    if det.get("error_text"):
        # error_text is UI copy, never a password
        parts.append(f"error={det['error_text']!r}")
    running = "proc=yes" if det.get("running") else "proc=no"
    parts.append(running)
    wins = det.get("windows") or []
    brief = []
    for w in wins:
        brief.append(f"{w['title'] or '?'} {w['w']}x{w['h']}@{w['x']},{w['y']}")
    if brief:
        parts.append("windows=[" + "; ".join(brief) + "]")
    return "  ".join(parts)


def on_logged_in(st: dict, transition: bool) -> str:
    extras = []
    st["consecutive_failures"] = 0
    st["password_attempted_this_logout"] = False
    st["restarts_this_episode"] = 0
    st["last_restart_epoch"] = None
    if transition:
        clear_human_if_logged_in()
        # Only touch the UI after a transition, and only the list tab / harvester.
        lock = acquire_kt_lock(timeout=30)
        if lock:
            try:
                extras.append("tab=" + ensure_all_tab())
            finally:
                release_kt_lock(lock)
        else:
            extras.append("tab=lock_busy")
        extras.append("harvester=" + ensure_harvester())
        extras.append("harvest=" + harvest_after_restart("post_login"))
        st["harvest_pid"] = kakao_pid()
        st["last_key_harvest"] = time.time()
    else:
        # Key-loss detection: KakaoTalk pid changed (restarted outside the watchdog) or a keyed
        # .edb was recreated (salt changed). Re-harvest, at most every 3 minutes.
        try:
            pid = kakao_pid()
            why = ""
            if pid and st.get("harvest_pid") != pid:
                why = "pid_changed"
            else:
                why = keys_lost()
            if why and time.time() - st.get("last_key_harvest", 0) > 180:
                extras.append(f"keyloss={why}")
                extras.append("harvest=" + harvest_after_restart("keyloss:" + why))
                st["last_key_harvest"] = time.time()
            if pid:
                st["harvest_pid"] = pid
        except Exception as e:
            extras.append(f"keycheck_error={type(e).__name__}")
        # Cheap: just make sure the harvester is alive; do not click.
        extras.append("harvester=" + (
            "harvester_already_running"
            if sh("pgrep -f '/workspace/kakao-db/harvester.sh'").returncode == 0
            else ensure_harvester()
        ))
    return " ".join(extras)


def tick() -> dict:
    st = load_state()
    try:
        det = detect()
    except Exception as e:
        log(f"state=error  action=detect  result={e}")
        traceback.print_exc()
        return {"state": "error", "error": str(e)}

    prev = st.get("last_state")
    summary = format_det(det)
    action = "observe"
    result = "ok"

    if det["state"] == "logged_in":
        transition = prev not in (None, "logged_in")
        result = on_logged_in(st, transition)
        action = "post_login" if transition else "observe"
    elif det["state"] in ("logged_out", "not_running", "qr_required", "needs_human", "starting"):
        # Restart first (inside recover). Do not write LOGIN_NEEDS_HUMAN until
        # restarts — and, if a password form remains, one password try — are done.
        if HUMAN_FLAG.exists():
            action = "wait_human"
            result = "LOGIN_NEEDS_HUMAN present; not clicking"
        else:
            rec = recover(det, st)
            action = rec["action"]
            result = rec["result"]
    else:
        result = "unhandled"

    st["last_state"] = det["state"]
    st["last_action"] = action
    st["last_check"] = ts()
    save_state(st)
    log(f"{summary}  action={action}  result={result}")
    return {"state": det["state"], "action": action, "result": result, "detail": summary}


def cmd_detect() -> int:
    det = detect()
    print(json.dumps({k: v for k, v in det.items() if k != "windows" or True}, ensure_ascii=False, indent=1, default=str))
    return 0 if det["state"] == "logged_in" else 2


def cmd_run() -> int:
    log("state=start  action=watchdog_start  result=ok")
    while True:
        try:
            tick()
        except Exception as e:
            log(f"state=error  action=tick  result={type(e).__name__}: {e}")
            traceback.print_exc()
            clear_clipboard()
        time.sleep(INTERVAL)


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else "run"
    if cmd in ("detect", "--detect"):
        return cmd_detect()
    if cmd in ("once", "--once"):
        tick()
        return 0
    if cmd in ("status", "--status"):
        st = load_state()
        print(json.dumps(st, ensure_ascii=False, indent=1))
        if HUMAN_FLAG.exists():
            print("--- LOGIN_NEEDS_HUMAN ---")
            print(HUMAN_FLAG.read_text(encoding="utf-8"))
        return 0
    if cmd == "run":
        return cmd_run()
    print(f"usage: login_watchdog.py [run|detect|once|status]", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
