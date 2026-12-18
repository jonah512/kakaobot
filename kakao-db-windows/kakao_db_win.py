#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Read-only access to the KakaoTalk PC (native Windows) local databases.

KakaoTalk PC 26.x encrypts every .edb file with SQLCipher 4 using a separate
raw 32-byte key per file.  While a DB is open, the running KakaoTalk process
keeps the SQLCipher raw-key string   x'<64 hex key><32 hex salt>'   in memory.
`harvest` reads that process memory (read access only), matches the 16-byte
salt to the first 16 bytes of each .edb file, and stores the keys in
%LOCALAPPDATA%\\kakao-db\\keys.json (readable only by the current user).
Databases are always COPIED (db + -wal) to a work directory and the copy is
opened; the original files are never opened for writing or modified.

CLI:
  kakao_db_win.py harvest [--loop SECONDS] [--scan-all]
  kakao_db_win.py rooms [-n 20] [--json]
  kakao_db_win.py messages <chatId|name> [--since 'YYYY-MM-DD HH:MM'|epoch|2h|30m|1d] [-n 50] [--json]
  kakao_db_win.py search <text> [--room chatId|name] [-n 50] [--json]
  kakao_db_win.py coverage

Common options (before or after the sub-command):
  --data-dir PATH    ...\\Kakao\\Talk\\users\\<hash>[\\chat_data]  (default: auto-detect under %LOCALAPPDATA%)
  --keys-file PATH   default: %LOCALAPPDATA%\\kakao-db\\keys.json
  --work-dir PATH    default: %LOCALAPPDATA%\\kakao-db\\work
  --tz NAME          IANA time zone for display (default: this PC's local time zone)
  --no-harvest       do not scan KakaoTalk memory automatically before reading
"""
import os, sys, re, json, glob, shutil, time, argparse, datetime, ctypes, subprocess

try:  # keep console output UTF-8 safe for Korean
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

IS_WIN = os.name == 'nt'

# ---------------------------------------------------------------- settings
class Cfg:
    base = None        # ...\users\<hash>   (contains talkUser.edb and chat_data\)
    keyfile = None
    work = None
    tz = None          # None -> local time zone of this PC
    auto_harvest = True
    scan_all = False
    data_dir_arg = None

CFG = Cfg()

def app_dir():
    la = os.environ.get('LOCALAPPDATA')
    root = la if la else os.path.join(os.path.expanduser('~'), '.local', 'share')
    return os.path.join(root, 'kakao-db')

def talk_users_root():
    la = os.environ.get('LOCALAPPDATA') or os.path.join(os.path.expanduser('~'), 'AppData', 'Local')
    return os.path.join(la, 'Kakao', 'Talk', 'users')

def _is_user_dir(d):
    return os.path.isfile(os.path.join(d, 'talkUser.edb'))

def find_user_dir(data_dir=None):
    """Return the ...\\users\\<hash> directory that holds talkUser.edb and chat_data."""
    if data_dir:
        p = os.path.abspath(os.path.expandvars(os.path.expanduser(data_dir)))
        if os.path.basename(p.rstrip('\\/')).lower() == 'chat_data':
            p = os.path.dirname(p.rstrip('\\/'))
        cands = [p] if _is_user_dir(p) else []
        if not cands:   # maybe the 'users' folder, or the 'Talk' folder
            for pat in ('*', os.path.join('users', '*')):
                cands += [d for d in glob.glob(os.path.join(p, pat)) if os.path.isdir(d) and _is_user_dir(d)]
    else:
        cands = [d for d in glob.glob(os.path.join(talk_users_root(), '*')) if os.path.isdir(d) and _is_user_dir(d)]
    cands = [d for d in cands if '_backup_' not in os.path.basename(d)]
    if not cands:
        where = data_dir or talk_users_root()
        raise SystemExit(f'KakaoTalk 사용자 폴더(talkUser.edb)를 찾을 수 없습니다: {where}\n'
                         '--data-dir 로 ...\\Kakao\\Talk\\users\\<해시> 폴더를 직접 지정해 주세요.')
    return max(cands, key=lambda d: os.path.getmtime(os.path.join(d, 'talkUser.edb')))

def configure(args=None):
    g = lambda n, d=None: getattr(args, n, d) if args is not None else d
    CFG.data_dir_arg = g('data_dir')
    CFG.base = find_user_dir(CFG.data_dir_arg)
    CFG.keyfile = os.path.abspath(g('keys_file') or os.path.join(app_dir(), 'keys.json'))
    CFG.work = os.path.abspath(g('work_dir') or os.path.join(app_dir(), 'work'))
    tzname = g('tz')
    if tzname:
        from zoneinfo import ZoneInfo
        CFG.tz = ZoneInfo(tzname)
    CFG.auto_harvest = not g('no_harvest', False)
    CFG.scan_all = bool(g('scan_all', False))

def rel_path(rel):
    return os.path.join(CFG.base, *rel.split('/'))

def fmt(ts):
    if not ts: return ''
    d = datetime.datetime.fromtimestamp(int(ts), CFG.tz) if CFG.tz else datetime.datetime.fromtimestamp(int(ts))
    return d.strftime('%Y-%m-%d %H:%M')

# ---------------------------------------------------------------- keys file
def _restrict_to_current_user(path, is_dir=False):
    """Best effort: only the current user may read the path."""
    try:
        if IS_WIN:
            user = os.environ.get('USERNAME')
            if not user: return
            dom = os.environ.get('USERDOMAIN')
            who = f'{dom}\\{user}' if dom else user
            perm = '(OI)(CI)F' if is_dir else 'F'
            flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
            subprocess.run(['icacls', path, '/inheritance:r', '/grant:r', f'{who}:{perm}'],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags, timeout=20)
        else:
            os.chmod(path, 0o700 if is_dir else 0o600)
    except Exception:
        pass

def load_keys():
    if not os.path.exists(CFG.keyfile): return {}
    with open(CFG.keyfile, encoding='utf-8') as f: return json.load(f)

def save_keys(k):
    d = os.path.dirname(CFG.keyfile)
    fresh = not os.path.isdir(d)
    os.makedirs(d, exist_ok=True)
    if fresh: _restrict_to_current_user(d, True)
    tmp = CFG.keyfile + '.tmp'
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, 'O_BINARY', 0), 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as f: json.dump(k, f, indent=1)
    _restrict_to_current_user(tmp)
    os.replace(tmp, CFG.keyfile)

def file_salt(path):
    with open(path, 'rb') as f: return f.read(16).hex()

# ---------------------------------------------------------------- memory scanning
# ASCII form  x'<96 hex>'   and UTF-16LE form  x.'.<96 x (hex.)>'.
PAT_ASCII = re.compile(rb"x'([0-9a-fA-F]{96})'")
PAT_UTF16 = re.compile(rb"x\x00'\x00((?:[0-9a-fA-F]\x00){96})'\x00")
CHUNK = 16 * 1024 * 1024
OVERLAP = 512                      # > 2 * 99 bytes (the UTF-16 form), so no match straddles a chunk edge unseen

def find_keys_in_buffer(data):
    """Yield 96-char lowercase hex strings (64 key + 32 salt) found in a byte buffer."""
    if b"x'" in data:
        for m in PAT_ASCII.finditer(data):
            yield m.group(1).decode('ascii').lower()
    if b"x\x00'\x00" in data:
        for m in PAT_UTF16.finditer(data):
            yield m.group(1)[::2].decode('ascii').lower()

def scan_reader(reader, found=None):
    """Scan all regions of a reader (see WinMem) in overlapping chunks.  found: {salt_hex: key_hex}."""
    found = {} if found is None else found
    for base, size in reader.regions():
        off = 0
        while off < size:
            n = min(CHUNK, size - off)
            data = reader.read(base + off, n)
            if data:
                for h in find_keys_in_buffer(data):
                    found[h[64:]] = h[:64]
            if off + n >= size: break
            off += n - OVERLAP
    return found

# ---- Windows (ctypes) -----------------------------------------------------
PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_VM_READ = 0x0010
MEM_COMMIT = 0x1000
MEM_IMAGE = 0x1000000
PAGE_NOACCESS = 0x01
PAGE_GUARD = 0x100
_READABLE = (0x02, 0x04, 0x08, 0x20, 0x40, 0x80)   # READONLY, READWRITE, WRITECOPY, EXECUTE_READ, EXECUTE_READWRITE, EXECUTE_WRITECOPY
_WRITABLE = (0x04, 0x08, 0x40, 0x80)
MAX_USER_ADDR = 0x7FFFFFFF0000                     # upper bound of user address space on x64 Windows

class MEMORY_BASIC_INFORMATION(ctypes.Structure):
    # Matches winnt.h; PartitionId exists only in the 64-bit layout.
    _fields_ = [('BaseAddress', ctypes.c_void_p),
                ('AllocationBase', ctypes.c_void_p),
                ('AllocationProtect', ctypes.c_uint32)] + \
               ([('PartitionId', ctypes.c_uint16)] if ctypes.sizeof(ctypes.c_void_p) == 8 else []) + \
               [('RegionSize', ctypes.c_size_t),
                ('State', ctypes.c_uint32),
                ('Protect', ctypes.c_uint32),
                ('Type', ctypes.c_uint32)]

def region_wanted(state, protect, typ):
    """Committed, readable, not guard/noaccess; image (exe/dll) regions only when writable (.data)."""
    if state != MEM_COMMIT: return False
    if protect & PAGE_GUARD or protect & 0xFF == PAGE_NOACCESS: return False
    if (protect & 0xFF) not in _READABLE: return False
    if typ == MEM_IMAGE and (protect & 0xFF) not in _WRITABLE: return False
    return True

class WinMem:
    """Read-only view of another process' memory (OpenProcess + VirtualQueryEx + ReadProcessMemory)."""
    def __init__(self, pid):
        if not IS_WIN: raise OSError('WinMem works on Windows only')
        if ctypes.sizeof(ctypes.c_void_p) != 8:
            raise OSError('64비트 Python이 필요합니다 (32비트 Python은 64비트 프로세스 메모리를 읽을 수 없음).')
        k = ctypes.WinDLL('kernel32', use_last_error=True)
        self.k = k
        k.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
        k.OpenProcess.restype = ctypes.c_void_p
        k.CloseHandle.argtypes = [ctypes.c_void_p]
        k.CloseHandle.restype = ctypes.c_int
        k.VirtualQueryEx.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(MEMORY_BASIC_INFORMATION), ctypes.c_size_t]
        k.VirtualQueryEx.restype = ctypes.c_size_t
        k.ReadProcessMemory.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
        k.ReadProcessMemory.restype = ctypes.c_int
        h = k.OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_VM_READ, False, pid)
        if not h:   # protected/other-session processes sometimes allow the limited right only
            h = k.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_VM_READ, False, pid)
        if not h:
            err = ctypes.get_last_error()
            raise PermissionError(f'OpenProcess(pid={pid}) 실패, WinError {err}' + (' (액세스 거부: 관리자 권한으로 실행해 보세요)' if err == 5 else ''))
        self.h = h

    def regions(self):
        mbi = MEMORY_BASIC_INFORMATION()
        addr = 0
        while addr < MAX_USER_ADDR:
            if not self.k.VirtualQueryEx(self.h, ctypes.c_void_p(addr), ctypes.byref(mbi), ctypes.sizeof(mbi)):
                break
            base = mbi.BaseAddress or 0
            size = mbi.RegionSize
            if size <= 0: break
            if region_wanted(mbi.State, mbi.Protect, mbi.Type):
                yield base, size
            nxt = base + size
            if nxt <= addr: break
            addr = nxt

    def read(self, addr, size):
        buf = ctypes.create_string_buffer(size)
        got = ctypes.c_size_t(0)
        # A partial copy (ERROR_PARTIAL_COPY) returns FALSE but still reports the bytes read.
        self.k.ReadProcessMemory(self.h, ctypes.c_void_p(addr), buf, size, ctypes.byref(got))
        return buf.raw[:got.value] if got.value else b''

    def close(self):
        if getattr(self, 'h', None):
            self.k.CloseHandle(self.h); self.h = None
    def __enter__(self): return self
    def __exit__(self, *a): self.close()

KAKAO_NAMES = ('kakaotalk.exe', 'kakaotalkui.exe')

def kakao_pids(scan_all=False):
    """PIDs of KakaoTalk processes (KakaoTalk.exe / KakaoTalkUI.exe); every process when scan_all."""
    import psutil
    me = os.getpid(); hits = []; every = []
    for p in psutil.process_iter(['pid', 'name', 'exe']):
        try:
            name = (p.info.get('name') or '').lower()
            exe = os.path.basename(p.info.get('exe') or '').lower()
        except Exception: continue
        if p.info['pid'] == me: continue
        every.append(p.info['pid'])
        if name in KAKAO_NAMES or exe in KAKAO_NAMES: hits.append((0 if 'ui' in (name or exe) else 1, p.info['pid']))
    hits = [pid for _, pid in sorted(hits)]
    return every if scan_all else hits

def _salts_on_disk():
    salts = {}
    for root, _dirs, files in os.walk(CFG.base):
        for fn in files:
            if not fn.lower().endswith('.edb'): continue
            f = os.path.join(root, fn)
            try:
                if os.path.getsize(f) >= 16:
                    salts[file_salt(f)] = os.path.relpath(f, CFG.base).replace(os.sep, '/')
            except OSError: pass
    return salts

_warned = set()
def harvest(verbose=False, scan_all=None, quiet=False):
    """Scan KakaoTalk memory for SQLCipher raw keys; return the number of new/updated keys."""
    scan_all = CFG.scan_all if scan_all is None else scan_all
    try:
        pids = kakao_pids(scan_all)
    except ImportError:
        raise SystemExit('psutil 이 설치되어 있지 않습니다: pip install -r requirements.txt')
    if not pids:
        if verbose: print('KakaoTalk 프로세스(KakaoTalk.exe / KakaoTalkUI.exe)를 찾지 못했습니다. 카카오톡을 실행한 뒤 다시 시도하세요.')
        return 0
    found = {}
    for pid in pids:
        try:
            with WinMem(pid) as m: scan_reader(m, found)
        except Exception as e:
            if not scan_all and not quiet and pid not in _warned:
                _warned.add(pid); print(f'[경고] pid {pid} 메모리 읽기 실패: {e}', file=sys.stderr)
    return store_found(found, verbose)

def store_found(found, verbose=False):
    salts = _salts_on_disk()
    keys = load_keys(); new = 0
    for s, k in found.items():
        rel = salts.get(s)
        if not rel: continue
        if keys.get(rel, {}).get('key') != k or keys[rel].get('salt') != s:
            keys[rel] = {'key': k, 'salt': s, 'at': int(time.time())}; new += 1
            if verbose: print('key:', rel)
    if new: save_keys(keys)
    return new

# ---------------------------------------------------------------- db open
class NoKey(Exception): pass

def copy_shared(src, dst):
    """Copy a file that KakaoTalk may hold open.  Falls back to CreateFileW with full sharing on Windows."""
    try:
        shutil.copyfile(src, dst); return
    except PermissionError:
        if not IS_WIN: raise
    import msvcrt
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    k.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
    k.CreateFileW.restype = ctypes.c_void_p
    GENERIC_READ, SHARE_ALL, OPEN_EXISTING = 0x80000000, 0x7, 3
    h = k.CreateFileW(src, GENERIC_READ, SHARE_ALL, None, OPEN_EXISTING, 0x80, None)
    if h is None or h == ctypes.c_void_p(-1).value:
        raise PermissionError(f'열 수 없음: {src} (WinError {ctypes.get_last_error()})')
    fd = msvcrt.open_osfhandle(h, os.O_RDONLY | os.O_BINARY)   # fd now owns the handle
    with os.fdopen(fd, 'rb') as fi, open(dst, 'wb') as fo:
        shutil.copyfileobj(fi, fo, 1024 * 1024)

def open_db(rel, _retry=True):
    import sqlcipher3
    src = rel_path(rel)
    keys = load_keys(); ent = keys.get(rel)
    if not ent or ent.get('salt') != file_salt(src):
        if _retry and CFG.auto_harvest and harvest(quiet=True): return open_db(rel, False)
        raise NoKey(rel)
    os.makedirs(CFG.work, exist_ok=True)
    dst = os.path.join(CFG.work, rel.replace('/', '__'))
    stamp = []
    for ext in ('', '-wal'):
        try: st = os.stat(src + ext); stamp.append((st.st_size, st.st_mtime_ns))
        except FileNotFoundError: stamp.append(None)
    stampf = dst + '.stamp'
    cur = None
    if os.path.exists(stampf):
        with open(stampf, encoding='utf-8') as f: cur = f.read()
    if cur != json.dumps(stamp):
        for ext in ('-shm', '-wal', ''):
            if os.path.exists(dst + ext): os.remove(dst + ext)
        copy_shared(src, dst)
        if stamp[1]: copy_shared(src + '-wal', dst + '-wal')
        with open(stampf, 'w', encoding='utf-8') as f: f.write(json.dumps(stamp))
    c = sqlcipher3.connect(dst)
    c.execute(f"PRAGMA key = \"x'{ent['key']}'\"")
    try:
        c.execute('select count(*) from sqlite_master').fetchone()
    except Exception:
        c.close()
        try: os.remove(stampf)
        except OSError: pass
        if _retry:
            time.sleep(0.3); return open_db(rel, False)   # torn copy -> recopy once
        raise
    return c

# ---------------------------------------------------------------- names / rooms / messages
_users = None
def users():
    """userId -> display name (friend nickname you set, else profile nickname); also my id."""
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
    try: return keys.get(rel, {}).get('salt') == file_salt(rel_path(rel))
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
    if dt.tzinfo is None and CFG.tz: dt = dt.replace(tzinfo=CFG.tz)
    return int(dt.timestamp())        # naive + no --tz -> this PC's local time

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

# ---------------------------------------------------------------- harvest loop
class InstanceLock:
    """Single-instance lock for `harvest --loop` (file lock released when the process exits)."""
    def __init__(self, path): self.path = path; self.f = None
    def acquire(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self.f = open(self.path, 'a+b'); self.f.seek(0)
        try:
            if IS_WIN:
                import msvcrt; msvcrt.locking(self.f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl; fcntl.flock(self.f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            self.f.close(); self.f = None; return False

def harvest_loop(interval, logfile=None):
    lock = InstanceLock(os.path.join(os.path.dirname(CFG.keyfile), 'harvester.lock'))
    if not lock.acquire():
        print('이미 harvest --loop 가 실행 중입니다.'); return
    print(f'harvest loop: {interval}초마다 키 수집 (Ctrl+C 로 종료)', flush=True)
    try:
        while True:
            try:
                n = harvest(verbose=False)
                if n:
                    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {n} new/updated keys; {len(load_keys())} stored"
                    print(line, flush=True)
                    if logfile:
                        with open(logfile, 'a', encoding='utf-8') as f: f.write(line + '\n')
            except Exception as e:
                print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} harvest error: {e}", file=sys.stderr, flush=True)
            time.sleep(interval)
    except KeyboardInterrupt:
        print('중지됨.')

# ---------------------------------------------------------------- CLI
def build_parser():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    def common(p, sup):
        d = argparse.SUPPRESS if sup else None
        p.add_argument('--data-dir', default=d); p.add_argument('--keys-file', default=d)
        p.add_argument('--work-dir', default=d); p.add_argument('--tz', default=d)
        p.add_argument('--no-harvest', action='store_true', default=(argparse.SUPPRESS if sup else False))
    common(ap, False)
    sp = ap.add_subparsers(dest='cmd', required=True)
    a = sp.add_parser('harvest'); common(a, True)
    a.add_argument('--loop', type=int, metavar='SEC', help='repeat every SEC seconds (replaces harvester.sh)')
    a.add_argument('--log', metavar='FILE', help='append new-key lines to this file in --loop mode')
    a.add_argument('--scan-all', action='store_true', help='scan every process, not just KakaoTalk*.exe')
    a = sp.add_parser('coverage'); common(a, True)
    a = sp.add_parser('rooms'); common(a, True); a.add_argument('-n', type=int, default=20); a.add_argument('--json', action='store_true')
    a = sp.add_parser('messages'); common(a, True); a.add_argument('room'); a.add_argument('--since'); a.add_argument('-n', type=int, default=50); a.add_argument('--json', action='store_true')
    a = sp.add_parser('search'); common(a, True); a.add_argument('text'); a.add_argument('--room'); a.add_argument('-n', type=int, default=50); a.add_argument('--json', action='store_true')
    return ap

def main(argv=None):
    a = build_parser().parse_args(argv)
    configure(a)
    if a.cmd == 'harvest':
        if a.loop:
            harvest_loop(max(5, a.loop), a.log); return
        n = harvest(verbose=True)
        print(f'{n} new/updated keys; {len(load_keys())} stored')
        return
    if CFG.auto_harvest and a.cmd != 'coverage':
        harvest(quiet=False)
    if a.cmd == 'coverage':
        rows = room_rows(); k = sum(r['has_key'] for r in rows)
        print(f'{k}/{len(rows)} rooms have message keys (room list + last message work for all)')
    elif a.cmd == 'rooms':
        rows = room_rows()[:a.n]
        if a.json: print(json.dumps(rows, ensure_ascii=False, indent=1)); return
        for r in rows:
            print(f"{r['last_time']}  {'K' if r['has_key'] else '-'} {r['unread']:>3}  {r['chatId']:<18} {r['type']:<10} {r['name']}\n{'':24}└ {r['last_author']}: {(r['last_text'] or '').replace(chr(10),' ')[:80]}")
    elif a.cmd == 'messages':
        try: r, ms = messages(a.room, parse_since(a.since), a.n)
        except NoKey:
            r = resolve_room(a.room)
            raise SystemExit(f"no key yet for '{r['name']}' ({r['chatId']}). Last message: {r['last_time']} {r['last_author']}: {r['last_text']}\n"
                             "이 방의 키는 카카오톡이 방 DB를 여는 순간(새 메시지 도착 또는 방을 열었을 때) 생깁니다. 그 뒤에 harvest 를 실행하세요.")
        if a.json: print(json.dumps(dict(room=r['name'], chatId=r['chatId'], messages=ms), ensure_ascii=False, indent=1)); return
        print(f"# {r['name']} ({r['chatId']})")
        for m in ms: print(f"{m['time']}  {m['sender']}: {m['text']}")
    elif a.cmd == 'search':
        out, skipped = search(a.text, a.room, a.n)
        if a.json: print(json.dumps(dict(results=out, rooms_without_key=skipped), ensure_ascii=False, indent=1)); return
        for m in out: print(f"{m['time']}  [{m['room']}] {m['sender']}: {m['text'][:200]}")
        if skipped: print(f'({skipped} rooms without key: searched their last message only)')

if __name__ == '__main__':
    main()
