#!/workspace/kakao-db/venv/bin/python
"""Read-only access to the KakaoTalk PC (Wine) local databases on this box.

KakaoTalk 26.x encrypts every .edb with SQLCipher 4 using a random-looking
per-file raw key.  The running KakaoTalkUI.exe holds each *open* DB's key in
memory as the SQLCipher raw-key string  x'<64 hex key><32 hex salt>' .
`harvest` reads that from /proc/<pid>/mem (read-only), matches the salt to the
first 16 bytes of each .edb, and stores keys in .secret/keys.json (0600).
DBs are always copied (db + -wal) to work/ and the copy is opened; originals
are never opened or written.

CLI:
  kakao_db.py harvest                      # grab keys from the running app
  kakao_db.py rooms [-n 20] [--json]       # recent rooms (works for ALL rooms)
  kakao_db.py messages <chatId|name> [--since 'YYYY-MM-DD HH:MM'|epoch|2h|30m|1d] [-n 50] [--json]
  kakao_db.py search <text> [--room chatId|name] [-n 50] [--json]
  kakao_db.py coverage                     # which rooms have keys
"""
import os, sys, re, json, glob, shutil, time, argparse, datetime
from zoneinfo import ZoneInfo
import sqlcipher3

HERE = os.path.dirname(os.path.abspath(__file__))
KEYFILE = os.path.join(HERE, '.secret', 'keys.json')
WORK = os.path.join(HERE, 'work')
TALK = '/mnt/bot/box/.wine-kakaotalk/drive_c/users/box/AppData/Local/Kakao/Talk/users/'
TZ = ZoneInfo('America/Toronto')

def user_dir():
    ds = [d for d in glob.glob(TALK + '*/') if '_backup_' not in d and os.path.exists(d + 'talkUser.edb')]
    if not ds: raise SystemExit('KakaoTalk user dir not found')
    return max(ds, key=lambda d: os.path.getmtime(d + 'talkUser.edb'))

BASE = user_dir()

def fmt(ts):
    if not ts: return ''
    return datetime.datetime.fromtimestamp(int(ts), TZ).strftime('%Y-%m-%d %H:%M')

# ---------------- keys ----------------
def load_keys():
    if not os.path.exists(KEYFILE): return {}
    with open(KEYFILE) as f: return json.load(f)

def save_keys(k):
    os.makedirs(os.path.dirname(KEYFILE), mode=0o700, exist_ok=True)
    tmp = KEYFILE + '.tmp'
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as f: json.dump(k, f, indent=1)
    os.replace(tmp, KEYFILE)

def kakao_pid():
    for p in os.listdir('/proc'):
        if not p.isdigit(): continue
        try:
            with open(f'/proc/{p}/cmdline', 'rb') as f: cmd = f.read()
        except OSError: continue
        if b'KakaoTalkUI.exe' in cmd and b'winedbg' not in cmd: return int(p)
    return None

def file_salt(path):
    with open(path, 'rb') as f: return f.read(16).hex()

def harvest(verbose=False):
    """Scan KakaoTalk memory for SQLCipher raw keys; return number of new keys."""
    pid = kakao_pid()
    if not pid: return 0
    pat = re.compile(rb"x'([0-9a-fA-F]{96})'")
    found = {}
    with open(f'/proc/{pid}/maps') as maps, open(f'/proc/{pid}/mem', 'rb', 0) as mem:
        for line in maps:
            p = line.split()
            if not p[1].startswith('rw'): continue
            a, b = (int(x, 16) for x in p[0].split('-'))
            try:
                mem.seek(a); d = mem.read(b - a)
            except (OSError, ValueError, OverflowError): continue
            for m in pat.finditer(d):
                h = m.group(1).decode().lower(); found[h[64:]] = h[:64]
    salts = {}
    for f in glob.glob(BASE + '**/*.edb', recursive=True):
        try:
            if os.path.getsize(f) >= 16: salts[file_salt(f)] = os.path.relpath(f, BASE)
        except OSError: pass
    keys = load_keys(); new = 0
    for s, k in found.items():
        rel = salts.get(s)
        if not rel: continue
        if keys.get(rel, {}).get('key') != k or keys[rel].get('salt') != s:
            keys[rel] = {'key': k, 'salt': s, 'at': int(time.time())}; new += 1
            if verbose: print('key:', rel)
    if new: save_keys(keys)
    return new

# ---------------- db open ----------------
class NoKey(Exception): pass

def open_db(rel, _retry=True):
    src = BASE + rel
    keys = load_keys(); ent = keys.get(rel)
    if not ent or ent.get('salt') != file_salt(src):
        if _retry and harvest(): return open_db(rel, False)
        raise NoKey(rel)
    os.makedirs(WORK, exist_ok=True)
    dst = os.path.join(WORK, rel.replace('/', '__'))
    stamp = []
    for ext in ('', '-wal'):
        try: st = os.stat(src + ext); stamp.append((st.st_size, st.st_mtime_ns))
        except FileNotFoundError: stamp.append(None)
    stampf = dst + '.stamp'
    if not (os.path.exists(stampf) and open(stampf).read() == json.dumps(stamp)):
        for ext in ('-shm', '-wal', ''):
            if os.path.exists(dst + ext): os.remove(dst + ext)
        shutil.copyfile(src, dst)
        if stamp[1]: shutil.copyfile(src + '-wal', dst + '-wal')
        with open(stampf, 'w') as f: f.write(json.dumps(stamp))
    c = sqlcipher3.connect(dst)
    c.execute(f"PRAGMA key = \"x'{ent['key']}'\"")
    try:
        c.execute('select count(*) from sqlite_master').fetchone()
    except Exception:
        c.close(); os.remove(stampf)
        if _retry:
            time.sleep(0.3); return open_db(rel, False)  # torn copy -> recopy once
        raise
    return c

# ---------------- names ----------------
_users = None
def users():
    """userId -> display name (friend nickname you set, else profile nickname). Also returns my id."""
    global _users
    if _users: return _users
    c = open_db('talkUser.edb')
    names = {}; me = None
    for uid, link, nick, detail in c.execute('select userId, linkId, nickname, detail from Profiles order by linkId desc'):
        n = nick
        try:
            fn = json.loads(detail or '{}').get('friend_detail', {}).get('friend_nickname')
            if fn: n = fn
        except Exception: pass
        if link == 0 or uid not in names: names[uid] = n
    r = c.execute('select userId from TalkUser where type=-10').fetchone()
    if r: me = r[0]
    c.close()
    _users = (names, me)
    return _users

def _haskey(keys, cid):
    rel = f'chat_data/chatLogs_{cid}.edb'
    try: return keys.get(rel, {}).get('salt') == file_salt(BASE + rel)
    except OSError: return False

def room_rows():
    names, me = users()
    c = open_db('chat_data/chatListInfo.edb')
    titles = dict(c.execute('select chatId, content from chatMetas where type=3'))
    try:
        oc = open_db('chat_data/openLinkListInfo.edb'); links = dict(oc.execute('select linkId, linkName from openLinkList')); oc.close()
    except Exception: links = {}
    members = {}
    for cid, uid in c.execute('select chatId, userId from chatMembers where isActive is null or isActive!=0'):
        members.setdefault(cid, []).append(uid)
    rows = []; keys = load_keys()
    for (cid, typ, custom, title, upd, direct, tdm, link, last, newc) in c.execute(
            'select chatId,type,useCustomChatRoomTitle,chatRoomTitle,lastUpdatedAt,directChatMemberId,titleDisplayMembers,linkId,lastChatLog,newMessageCount from chatRoomList'):
        mem_ids = members.get(cid) or [int(x) for x in (tdm or '').split(',') if x.strip().isdigit()]
        mem_names = [names.get(u, str(u)) for u in mem_ids if u != me]
        if title: name = title
        elif titles.get(cid): name = titles[cid]
        elif link and links.get(link): name = links[link]
        elif typ == 'DirectChat' and direct: name = names.get(direct, str(direct))
        else: name = ', '.join(mem_names[:6]) + ('…' if len(mem_names) > 6 else '')
        lm = {}
        try: lm = json.loads(last or '{}')
        except Exception: pass
        rows.append(dict(chatId=cid, type=typ, name=name, members=mem_names, unread=newc or 0,
                         last_ts=upd or lm.get('sendAt') or 0, last_time=fmt(upd or lm.get('sendAt')),
                         last_author=('me' if lm.get('authorId') == me else names.get(lm.get('authorId'), lm.get('authorId'))),
                         last_text=lm.get('message', ''),
                         has_key=_haskey(keys, cid)))
    c.close()
    rows.sort(key=lambda r: r['last_ts'], reverse=True)
    return rows

def resolve_room(q):
    rows = room_rows()
    if str(q).isdigit():
        for r in rows:
            if r['chatId'] == int(q): return r
    ex = [r for r in rows if r['name'] == q]
    if ex: return ex[0]
    part = [r for r in rows if q.lower() in r['name'].lower()]
    if part: return part[0]
    raise SystemExit(f'room not found: {q}')

TYPES = {1: '', 2: '[사진] ', 3: '[동영상] ', 5: '[음성] ', 12: '[연락처] ', 14: '[투표] ', 16: '[위치] ', 18: '[파일] ',
         20: '[이모티콘] ', 22: '[이모티콘] ', 23: '[샵검색] ', 26: '[답장] ', 27: '[사진묶음] ', 71: '[알림톡] ', 0: '[피드] '}

def parse_since(s):
    if s is None: return 0
    s = str(s).strip()
    m = re.fullmatch(r'-?(\d+)([mhd])', s)
    if m: return int(time.time()) - int(m.group(1)) * {'m': 60, 'h': 3600, 'd': 86400}[m.group(2)]
    if s.isdigit(): return int(s)
    dt = datetime.datetime.fromisoformat(s)
    if dt.tzinfo is None: dt = dt.replace(tzinfo=TZ)
    return int(dt.timestamp())

def _msg(row, names, me, room=None):
    logId, author, typ, sendAt, text, attach, deleted = row
    d = dict(logId=logId, sender=('me' if author == me else names.get(author, str(author))), sender_id=author,
             is_me=author == me, ts=sendAt, time=fmt(sendAt), type=typ,
             text=('[삭제됨] ' if deleted else '') + TYPES.get(typ & 0xFFFF if typ else typ, f'[type {typ}] ') + (text or ''))
    if room: d['room'] = room
    return d

Q = 'select logId, authorId, type, sendAt, message, attachment, deleted from chatLogs'

def messages(room, since=0, limit=50):
    names, me = users()
    r = resolve_room(room) if not isinstance(room, dict) else room
    c = open_db(f"chat_data/chatLogs_{r['chatId']}.edb")
    rows = c.execute(Q + ' where sendAt >= ? order by sendAt desc, logId desc limit ?', (since, limit)).fetchall()
    c.close()
    return r, [_msg(x, names, me) for x in reversed(rows)]

def search(text, room=None, limit=50):
    names, me = users(); out = []; skipped = 0
    rows = [resolve_room(room)] if room else room_rows()
    for r in rows:
        try: c = open_db(f"chat_data/chatLogs_{r['chatId']}.edb", _retry=False)
        except (NoKey, FileNotFoundError):
            skipped += 1
            if text.lower() in (r['last_text'] or '').lower():
                out.append(dict(room=r['name'], time=r['last_time'], ts=r['last_ts'], sender=r['last_author'], text=r['last_text'] + '  (last msg only; no key)'))
            continue
        for x in c.execute(Q + " where message like ? order by sendAt desc limit ?", (f'%{text}%', limit)):
            out.append(_msg(x, names, me, r['name']))
        c.close()
    out.sort(key=lambda m: m['ts'], reverse=True)
    return out[:limit], skipped

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest='cmd', required=True)
    sp.add_parser('harvest'); sp.add_parser('coverage')
    a = sp.add_parser('rooms'); a.add_argument('-n', type=int, default=20); a.add_argument('--json', action='store_true')
    a = sp.add_parser('messages'); a.add_argument('room'); a.add_argument('--since'); a.add_argument('-n', type=int, default=50); a.add_argument('--json', action='store_true')
    a = sp.add_parser('search'); a.add_argument('text'); a.add_argument('--room'); a.add_argument('-n', type=int, default=50); a.add_argument('--json', action='store_true')
    a = ap.parse_args()
    if a.cmd == 'harvest':
        n = harvest(verbose=True); print(f'{n} new/updated keys; {len(load_keys())} stored')
    elif a.cmd == 'coverage':
        rows = room_rows(); k = sum(r['has_key'] for r in rows)
        print(f'{k}/{len(rows)} rooms have message keys (room list + last message work for all)')
    elif a.cmd == 'rooms':
        harvest()
        rows = room_rows()[:a.n]
        if a.json: print(json.dumps(rows, ensure_ascii=False, indent=1)); return
        for r in rows:
            print(f"{r['last_time']}  {'K' if r['has_key'] else '-'} {r['unread']:>3}  {r['chatId']:<18} {r['type']:<10} {r['name']}\n{'':24}└ {r['last_author']}: {(r['last_text'] or '').replace(chr(10),' ')[:80]}")
    elif a.cmd == 'messages':
        try: r, ms = messages(a.room, parse_since(a.since), a.n)
        except NoKey:
            r = resolve_room(a.room)
            raise SystemExit(f"no key yet for '{r['name']}' ({r['chatId']}). Last message: {r['last_time']} {r['last_author']}: {r['last_text']}\n"
                             "Key appears once KakaoTalk opens this room's DB (new message arrives or room opened in the GUI); then run harvest.")
        if a.json: print(json.dumps(dict(room=r['name'], chatId=r['chatId'], messages=ms), ensure_ascii=False, indent=1)); return
        print(f"# {r['name']} ({r['chatId']})")
        for m in ms: print(f"{m['time']}  {m['sender']}: {m['text']}")
    elif a.cmd == 'search':
        harvest(); out, skipped = search(a.text, a.room, a.n)
        if a.json: print(json.dumps(dict(results=out, rooms_without_key=skipped), ensure_ascii=False, indent=1)); return
        for m in out: print(f"{m['time']}  [{m['room']}] {m['sender']}: {m['text'][:200]}")
        if skipped: print(f'({skipped} rooms without key: searched their last message only)')

if __name__ == '__main__':
    main()
