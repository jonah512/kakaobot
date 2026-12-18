#!/usr/bin/env python3
"""Heart (공감 ❤️ reaction) new Bible-verse messages in a KakaoTalk group room (Wine, DISPLAY :4).
Only reactions are ever sent: no text is typed, nothing is deleted, no room is left. See README-READER.md.

usage: heart_verses.py [--room "2부경찬팀 Sola Scriptura"] [--since "2026-12-02 16:00"] [--dry-run]
state: state/hearts.json  {"last_ts": "YYYY-MM-DD HH:MM", "hearted":[...], "skipped":[...], "row_hint":N}
Run it through heart_verses.sh (takes the flock + timeout).
"""
import argparse, json, os, re, subprocess, sys, time, datetime as dt
import numpy as np
from PIL import Image

KT = '/workspace/kakaotalk-linux'
STATE = f'{KT}/state/hearts.json'
SHOTDIR = f'{KT}/shots'
ENV = dict(os.environ, DISPLAY=':4')
VIEW_TOP, VIEW_BOT = 128, 514          # message list area of the 380x640 chat window (screen coords == window coords)
BG = (186, 206, 224)

def sh(cmd, **kw):
    return subprocess.run(cmd, shell=True, env=ENV, capture_output=True, text=True, **kw).stdout
def kt(fn):                               # run a kt_lib.sh function (output via a file: background xclip must not hold a pipe open)
    import tempfile
    with tempfile.TemporaryFile('w+') as f:
        subprocess.run(['bash', '-c', f'source {KT}/kt_lib.sh; {fn}'], env=ENV, stdout=f, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, start_new_session=True)
        f.seek(0); return f.read()
def log(*a): print(time.strftime('%H:%M:%S'), *a, flush=True)

def shot(path='/tmp/hv.png'):
    sh(f'ffmpeg -y -hide_banner -loglevel error -f x11grab -draw_mouse 0 -video_size 1920x1200 -i :4.0 -frames:v 1 {path}')
    return np.array(Image.open(path).convert('RGB'))

def click(x, y, btn=1):
    sh(f'xdotool mousemove {x} {y}'); time.sleep(0.35)
    sh(f'xdotool mousedown {btn}'); time.sleep(0.1); sh(f'xdotool mouseup {btn}'); time.sleep(0.6)
def hover(x, y):
    sh(f'xdotool mousemove {x-4} {y-4}'); time.sleep(0.25); sh(f'xdotool mousemove {x} {y}'); time.sleep(0.9)

def windows():
    out = []
    for l in sh('wmctrl -lG').splitlines():
        p = l.split(None, 7)
        if len(p) == 8: out.append(dict(id=p[0], x=int(p[2]), y=int(p[3]), w=int(p[4]), h=int(p[5]), title=p[7].strip()))
    return out
def win(title):
    for w in windows():
        if w['title'] == title: return w
def chat_title():
    c = kt('chat_window').strip()
    return c.split('\t', 1)[1] if '\t' in c else None

# ---------------- room opening ----------------
def ensure_main():
    if not win('카카오톡'):
        log('main window missing -> relaunch'); subprocess.Popen(['/home/box/.local/bin/kakaotalk'], env=ENV, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(30):
            time.sleep(1)
            if win('카카오톡'): break
        time.sleep(3)
def ensure_all_tab():
    ensure_main(); w = win('카카오톡')
    sh(f"xdotool windowactivate --sync {w['id']}"); time.sleep(0.6)
    click(32, 105); time.sleep(0.8)                # chat-list icon of the left nav (idempotent)
    def on_all(): a = shot(); return a[98, 92].sum() < 60 and a[98, 150].sum() > 600   # '전체' pill black, neighbour light
    if not on_all():
        log("list not on '전체' -> clicking it"); click(107, 86); time.sleep(1.2)
        if not on_all(): raise SystemExit("could not switch chat list to '전체'")

def open_room(room, hint):
    if chat_title() == room: return True
    ensure_main(); ensure_all_tab(); kt('scroll_list_top')
    order = ([hint] if hint else []) + [n for n in range(1, 9) if n != hint]
    for n in order:
        kt(f'raise_main; open_row {n}'); time.sleep(0.5)
        t = None
        for _ in range(12):
            t = chat_title()
            if t: break
            time.sleep(0.5)
        log(f'row {n}: {t!r}')
        if t == room: return n
        if t: kt('close_chat'); time.sleep(0.5); ensure_main(); kt('raise_main')
    return False

# ---------------- reading + verse detection ----------------
BOOKS_KO = ['창세기','출애굽기','레위기','민수기','신명기','여호수아','사사기','룻기','사무엘상','사무엘하','열왕기상','열왕기하','역대상','역대하','에스라','느헤미야','에스더','욥기','시편','잠언','전도서','아가','이사야','예레미야','예레미야애가','에스겔','다니엘','호세아','요엘','아모스','오바댜','요나','미가','나훔','하박국','스바냐','학개','스가랴','말라기','마태복음','마가복음','누가복음','요한복음','사도행전','로마서','고린도전서','고린도후서','갈라디아서','에베소서','빌립보서','골로새서','데살로니가전서','데살로니가후서','디모데전서','디모데후서','디도서','빌레몬서','히브리서','야고보서','베드로전서','베드로후서','요한일서','요한이서','요한삼서','유다서','요한계시록',
 '창','출','레','민','신','수','삿','삼상','삼하','왕상','왕하','대상','대하','스','느','욥','시','잠','전','사','렘','애','겔','단','호','욜','암','옵','욘','미','나','합','습','학','슥','말','마','막','눅','요','행','롬','고전','고후','갈','엡','빌','골','살전','살후','딤전','딤후','딛','몬','히','약','벧전','벧후','요일','요이','요삼','유','계']
# short (1-2 char) abbreviations only count when written like "시 90:14"/"롬8:1" AND start the line,
# or when they follow a Bible-version prefix ("새번역 시편 91:3"), to avoid false hits in ordinary chat
BOOKS_EN = ['Genesis','Exodus','Leviticus','Numbers','Deuteronomy','Joshua','Judges','Ruth','Samuel','Kings','Chronicles','Ezra','Nehemiah','Esther','Job','Psalms?','Proverbs','Ecclesiastes','Song of Songs','Song of Solomon','Isaiah','Jeremiah','Lamentations','Ezekiel','Daniel','Hosea','Joel','Amos','Obadiah','Jonah','Micah','Nahum','Habakkuk','Zephaniah','Haggai','Zechariah','Malachi','Matthew','Mark','Luke','John','Acts','Romans','Corinthians','Galatians','Ephesians','Philippians','Colossians','Thessalonians','Timothy','Titus','Philemon','Hebrews','James','Peter','Jude','Revelation']
VERSIONS = ['새번역','개역개정','개역한글','쉬운성경','공동번역','NIV','ESV']
_long = [b for b in BOOKS_KO if len(b) >= 3] + BOOKS_EN
_short = [b for b in BOOKS_KO if len(b) < 3]
_alt = lambda names: '|'.join(sorted(names, key=len, reverse=True))
NUM = r'\d{1,3}\s*[:：]\s*\d{1,3}'
# 2-char full book names (excluded from _long, which is len>=3). Not abbreviations.
_full2 = ['룻기','욥기','시편','잠언','아가','요엘','요나','미가','나훔','학개']
_chap = _long + _full2
# Also match chapter headings used in this room: "시편 90편" / "잠언 3장",
# and a full book name + chapter number alone on a line ("잠언 3\n7 ...").
VERSE_RE = re.compile(
    r'(?:(?:' + _alt(_long) + r')\s*' + NUM + r')'
    r'|(?:(?:^|\n)\s*(?:' + _alt(_short) + r')\s*' + NUM + r')'
    r'|(?:(?:' + _alt(VERSIONS) + r')\s+(?:' + _alt(_short) + r')\s*' + NUM + r')'
    r'|(?:\d{1,3}\s*(?:편|장)\s*\d{1,3}\s*절)'
    r'|(?:(?:' + _alt(_chap) + r')\s*\d{1,3}\s*(?:편|장))'
    r'|(?:(?:^|\n)\s*(?:' + _alt(_chap) + r')\s+\d{1,3}\s*(?:\n|$))',
    re.I)
CLEAN = re.compile('[\u200b-\u200f\u202a-\u202e\u2060\ufeff]')
MEDIA_RE = re.compile(r'^(사진( \d+장)?|동영상|이모티콘|스티커|음성메시지|보이스톡.*|\(이모티콘\))$')

def is_verse(text): return bool(VERSE_RE.search(CLEAN.sub('', text)))

def parse(path):
    txt = open(path, encoding='utf-8', errors='replace').read().replace('\r', '')
    date = None; ents = []
    for line in txt.split('\n'):
        m = re.match(r'-{5,} (\d{4})년 (\d+)월 (\d+)일', line)
        if m: date = dt.date(*map(int, m.groups())); continue
        m = re.match(r'^\[(.+?)\] \[(오전|오후) (\d+):(\d+)\] ?(.*)$', line)
        if m and date:
            h = int(m.group(3)) % 12 + (12 if m.group(2) == '오후' else 0)
            ents.append(dict(ts=dt.datetime.combine(date, dt.time(h, int(m.group(4)))), sender=m.group(1), text=m.group(5)))
        elif ents: ents[-1]['text'] += '\n' + line
    for e in ents:
        e['text'] = e['text'].strip(); e['media'] = bool(MEDIA_RE.match(e['text'])) or e['text'].startswith('[안내]') or '표시할 수 없는 메시지' in e['text']
        e['own'] = '(Josh)' in e['sender'] or '조혁래' in e['sender']
    return ents

# ---------------- screen analysis ----------------
def is_white(p): return p[0] > 250 and p[1] > 250 and p[2] > 250
def is_yellow(p): return p[0] > 240 and p[1] > 200 and p[2] < 130
def is_my_chip_bg(p):
    """True if p is the background of a chip that includes our own reaction.
    Older KakaoTalk used (241, 245, 249); current 'I reacted' chips are near-white,
    e.g. (248, 250, 252) or (255, 255, 255). Other people's chips stay (210, 223, 235).
    """
    r, g, b = (int(x) for x in p[:3])
    if (r, g, b) == (241, 245, 249):
        return True
    return r >= 240 and g >= 245 and b >= 248
def is_chip_bg(p):
    r, g, b = (int(x) for x in p[:3])
    return (r, g, b) in ((210, 223, 235), (241, 245, 249)) or is_my_chip_bg((r, g, b))
def bubble_rows(a):
    """list of (top,bottom) screen-y runs that are message bubbles (white = others, yellow = Josh) inside the view area."""
    rows = [((is_white(a[y, 67]) and is_white(a[y, 69])) or is_yellow(a[y, 364])) for y in range(VIEW_TOP, VIEW_BOT + 1)]
    runs = []; s = None
    for i, r in enumerate(rows + [False]):
        if r and s is None: s = i
        if not r and s is not None:
            if i - s >= 18: runs.append((VIEW_TOP + s, VIEW_TOP + i - 1))
            s = None
    return runs
def bubble_right_edge(a, y):
    # walk right along a row near the bubble bottom (padding row, text-free) until background
    x = 67
    while x < 372 and tuple(a[y, x]) != BG: x += 1
    return x
def chip_row_info(a, bottom):
    """reaction chip row under a bubble: returns None or dict(segments=[(x0,x1)], my_heart=bool, has_heart=bool)"""
    yc = bottom + 17
    if yc > VIEW_BOT + 12: return None
    line = [tuple(a[yc, x]) for x in range(60, 372)]
    if not any(is_chip_bg(p) for p in line[:40]): return None
    segs = []; s = None; gap = 0
    for i, p in enumerate(line + [BG] * 6):
        if p == BG:
            gap += 1
            if gap >= 3 and s is not None: segs.append((60 + s, 60 + i - gap)); s = None
        else:
            gap = 0
            if s is None: s = i
    # red heart clusters
    reg = a[bottom + 6: bottom + 32, 60:372].astype(int)
    red = (reg[..., 0] > 230) & (reg[..., 1] < 110) & (reg[..., 2] < 110)
    has = my = False
    cols = np.where(red.any(axis=0))[0]
    groups = []
    for c in cols:
        if groups and c - groups[-1][-1] <= 2: groups[-1].append(c)
        else: groups.append([c])
    for g in groups:
        if g[-1] - g[0] + 1 >= 10:
            has = True; x0 = 60 + g[0]; yy = bottom + 6 + int(np.where(red[:, g[0]:g[-1] + 1].any(axis=1))[0].mean())
            if is_my_chip_bg(a[yy, max(x0 - 6, 61)]): my = True
    return dict(segments=segs, has_heart=has, my_heart=my)

def find_bubbles_from_bottom(need):
    """Scroll to the bottom, then wheel up, collecting bubbles (index 0 = newest). Returns after discovering `need`
    bubbles; leaves the view positioned so that the last discovered bubble is fully visible. Returns list of dicts."""
    sh('xdotool key End'); time.sleep(1.0)
    found = []   # dict(idx, bottom_abs, frame_bottom)
    off = 0; prev = None; frames_seen = 0
    while True:
        a = shot()
        if prev is not None:
            off += measure_shift(prev, a)
        prev = a
        for (t, b) in reversed(bubble_rows(a)):                 # bottom-up
            if b >= VIEW_BOT - 2: continue                       # bottom edge clipped by the view: not (yet) measurable
            babs = b - off                                       # content moves DOWN on screen as we scroll up
            if any(abs(f['babs'] - babs) <= 4 for f in found): continue
            found.append(dict(idx=len(found), babs=babs, top=t, bottom=b, clipped_top=(t <= VIEW_TOP + 1), frame=a))
        if len(found) >= need or frames_seen > 25: return found, a
        frames_seen += 1
        sh('xdotool mousemove 200 300'); sh('xdotool click 4'); time.sleep(0.8)
def measure_shift(prev, cur):
    """how many pixels content moved DOWN on screen between prev and cur (wheel up => positive)."""
    A = prev[VIEW_TOP:VIEW_BOT, 20:360].astype(np.int16).sum(axis=2); B = cur[VIEW_TOP:VIEW_BOT, 20:360].astype(np.int16).sum(axis=2)
    best, bd = None, 1e18
    for d in range(0, 330):
        diff = np.abs(A[:A.shape[0] - d] - B[d:]).mean()
        if diff < bd: bd, best = diff, d
    return best

# ---------------- reaction actions ----------------
def add_heart_at(a, bubble, row):
    """open the 리액션 picker for this bubble (hover pill if no chip row, else the chip row's + button) and click the heart."""
    b = bubble['bottom']
    if row:
        segs = row['segments']
        if len(segs) < 2: return False
        x0, x1 = segs[-2]; click((x0 + x1) // 2, b + 17)
    else:
        right = bubble_right_edge(a, b - 6)
        hover(right + 35, b - 9)
        click(right + 35, b - 9)
    w = None
    for _ in range(12):
        w = win('리액션 보내기')
        if w: break
        time.sleep(0.4)
    if not w:
        log('picker did not open'); return False
    time.sleep(2.0)
    p = shot()
    # Click the 기본-grid heart, not the 최근 사용 one. The top-most red blob (or the
    # first one below y+100) often misses and leaves no chip; the second left-column
    # cluster (~80px lower) is the one that applies our reaction.
    x0, x1 = w['x'], min(w['x'] + 80, w['x'] + w['w'])
    y0, y1 = w['y'], w['y'] + w['h']
    reg = p[y0:y1, x0:x1].astype(int)
    red = (reg[..., 0] > 230) & (reg[..., 1] < 110) & (reg[..., 2] < 110)
    ys, xs = np.where(red)
    if len(ys) == 0:
        log('no heart found in picker'); sh('xdotool key Escape'); return False
    bands = []
    for y, x in sorted(zip(ys.tolist(), xs.tolist())):
        if not bands or y - bands[-1]['y0'] > 30:
            bands.append({'y0': y, 'xs': [x], 'ys': [y]})
        else:
            bands[-1]['xs'].append(x); bands[-1]['ys'].append(y)
    hearts = []
    for b in bands:
        if len(b['xs']) >= 30:
            cx = x0 + int((min(b['xs']) + max(b['xs'])) / 2)
            cy = y0 + int(sum(b['ys']) / len(b['ys']))
            hearts.append((cx, cy))
    if not hearts:
        log('no heart found in picker'); sh('xdotool key Escape'); return False
    cx, cy = hearts[1] if len(hearts) >= 2 else hearts[0]
    log(f'picker at {w["x"]},{w["y"]}; clicking 기본 heart at {cx},{cy} (of {len(hearts)} left-column hearts)')
    click(cx, cy); time.sleep(1.5)
    return True

def dismiss_search_overlay():
    """Close an in-chat search/folder bar (white bar with an X under the header). Escape would close the room, so click X only."""
    a = shot()
    # The bar is a high-white run around y=90-125, x=20-360, with a dark X near x=340-350.
    band = a[90:126, 20:360]
    white = (band[...,0] > 240) & (band[...,1] > 240) & (band[...,2] > 240)
    if white.mean() < 0.55:
        return False
    # X is a small dark cluster on the right of the bar
    sub = a[98:116, 330:360]
    dark = (sub[...,0] < 80) & (sub[...,1] < 80) & (sub[...,2] < 80)
    ys, xs = np.where(dark)
    if len(xs) == 0:
        cx, cy = 343, 106
    else:
        cx, cy = 330 + int(xs.mean()), 98 + int(ys.mean())
    log(f'dismissing in-chat search overlay at {cx},{cy}')
    click(cx, cy); time.sleep(0.8)
    return True

def close_chat_safely():
    kt('close_chat'); time.sleep(0.8)
    ensure_main(); kt('raise_main')
    ensure_all_tab()

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--room', default='2부경찬팀 Sola Scriptura'); ap.add_argument('--since'); ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--keep-open', action='store_true')
    args = ap.parse_args()
    st = json.load(open(STATE)) if os.path.exists(STATE) else {}
    last = args.since or st.get('last_ts') or dt.datetime.now().replace(hour=0, minute=0).strftime('%Y-%m-%d %H:%M')
    last_dt = dt.datetime.strptime(last, '%Y-%m-%d %H:%M')
    st.setdefault('hearted', []); st.setdefault('skipped', [])
    n = open_room(args.room, st.get('row_hint'))
    if not n and n is not True:
        log('ERROR: room not found / title mismatch'); sys.exit(2)
    if n is not True: st['row_hint'] = n
    assert chat_title() == args.room, 'title mismatch'
    time.sleep(1.0)
    dismiss_search_overlay()
    dump = f'{KT}/dumps/hearts_room.txt'
    kt(f"copy_chat_text {dump} {last_dt.date().isoformat()}"); sh('pkill -f "xclip -selection clipboard"')
    sh('xdotool mousemove 366 330'); time.sleep(0.3); click(366, 330)       # deselect ctrl+a selection
    dismiss_search_overlay()
    raw = open(dump, encoding='utf-8', errors='replace').read().strip() if os.path.exists(dump) else ''
    if (not raw) or raw == 'SENTINEL' or '-----' not in raw:
        log('ERROR: copy_chat_text failed (empty or SENTINEL dump); not updating last_ts/last_run')
        if not args.keep_open: close_chat_safely()
        sys.exit(4)
    ents = parse(dump)
    log(f'parsed {len(ents)} messages; newest {ents[-1]["ts"] if ents else None}')
    # sequence of entries that render as a white/yellow text bubble (media render without bubble)
    seq = [e for e in ents if not e['media']]
    targets = []
    for i, e in enumerate(reversed(seq)):               # i = index from bottom
        if e['ts'] < last_dt: break
        if (not e['own']) and is_verse(e['text']): targets.append((i, e))
    if any(x['media'] and x['ts'] >= last_dt for x in ents): log('note: photo/emoticon messages in range (rendered without a bubble, excluded from bubble counting)')
    log(f'{len(targets)} verse message(s) since {last}: ' + '; '.join(f"{e['ts']:%H:%M} {e['text'][:14]!r}" for _, e in targets))
    results = []; failed_ts = []
    for i, e in sorted(targets, key=lambda t: t[0]):
        rec = dict(ts=f"{e['ts']:%Y-%m-%d %H:%M}", sender=e['sender'], first=e['text'][:30].replace('\n', ' '), idx_from_bottom=i)
        try:
            found, a = find_bubbles_from_bottom(i + 1)
            cand = [f for f in found if f['idx'] == i]
            if not cand: rec['status'] = 'skipped: bubble not found'; raise StopIteration
            bub = cand[0]; a = bub['frame']
            # re-shoot the current view (the frame we got is the latest view) for accuracy
            a = shot(); 
            tops = bubble_rows(a)
            m = [t for t in tops if abs(t[1] - bub['bottom']) <= 3]
            if not m: rec['status'] = 'skipped: bubble moved'; raise StopIteration
            bub['bottom'] = m[0][1]
            row = chip_row_info(a, bub['bottom'])
            if bub['bottom'] > VIEW_BOT - 32 and not row: 
                sh('xdotool mousemove 200 300; xdotool click 5'); time.sleep(0.8); a = shot(); m = [t for t in bubble_rows(a)]; 
            if row and row['my_heart']: rec['status'] = 'already hearted'; rec['hearted'] = False; raise StopIteration
            if args.dry_run: rec['status'] = 'dry-run: would heart'; raise StopIteration
            if not add_heart_at(a, bub, row): rec['status'] = 'FAILED: picker'; failed_ts.append(e['ts']); raise StopIteration
            time.sleep(0.6)
            b2 = shot(); ok = False; bb = bub['bottom']
            # If the new chip row would sit under the view, scroll down one notch so it is measurable.
            if bb > VIEW_BOT - 36:
                sh('xdotool mousemove 200 300; xdotool click 5'); time.sleep(0.8); b2 = shot()
                tops = bubble_rows(b2)
                m = [t for t in tops if abs(t[1] - bb) <= 40]
                if m: bb = m[0][1]
            r2 = chip_row_info(b2, bb)
            if not (r2 and r2['my_heart']) and r2 is None:
                sh('xdotool mousemove 200 300; xdotool click 5'); time.sleep(0.8); b2 = shot()
                tops = bubble_rows(b2)
                m = [t for t in tops if abs(t[1] - bb) <= 40]
                if m:
                    bb = m[0][1]; r2 = chip_row_info(b2, bb)
            ok = bool(r2 and r2['my_heart'])
            os.makedirs(SHOTDIR, exist_ok=True)
            Image.fromarray(b2[:660, :400]).save(f"{SHOTDIR}/heart_{e['ts']:%Y%m%d_%H%M}.png")
            rec['status'] = 'hearted (verified: my heart chip visible)' if ok else 'FAILED: heart chip not visible after click'
            rec['hearted'] = ok
            if not ok: failed_ts.append(e['ts'])
        except StopIteration: pass
        log(rec); results.append(rec)
    # leave: end of list, clean up
    sh('xdotool key End'); time.sleep(0.5)
    if not args.keep_open: close_chat_safely()
    if not args.dry_run:
        st['hearted'] += [r for r in results if r.get('hearted')]
        st['skipped'] += [r for r in results if not r.get('hearted')]
        newest = max([e['ts'] for e in ents], default=last_dt)
        st['last_ts'] = (min(failed_ts) - dt.timedelta(minutes=1) if failed_ts else newest).strftime('%Y-%m-%d %H:%M')
        st['last_run'] = dt.datetime.now().isoformat(timespec='seconds')
        json.dump(st, open(STATE, 'w'), ensure_ascii=False, indent=1)
    print(json.dumps(results, ensure_ascii=False, indent=1))

if __name__ == '__main__': main()
