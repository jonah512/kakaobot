"""Synthetic tests (no real keys/data).  Run:  python tests/test_parsing.py"""
import os, sys, random
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import kakao_db_win as k

KEY = 'ab' * 32; SALT = '0123456789abcdef' * 2          # fake values
H = KEY + SALT

def test_patterns():
    a = f"junk x'{H}' junk".encode()
    u = f"x'{H.upper()}'".encode('utf-16le')
    assert list(k.find_keys_in_buffer(a)) == [H]
    assert list(k.find_keys_in_buffer(u)) == [H]
    assert list(k.find_keys_in_buffer(b"x'" + b'g' * 96 + b"'")) == []
    assert list(k.find_keys_in_buffer(f"x'{H[:-1]}'".encode())) == []

class FakeReader:
    def __init__(self, blob, base=0x10000): self.blob, self.base = blob, base
    def regions(self): yield self.base, len(self.blob)
    def read(self, addr, n): o = addr - self.base; return self.blob[o:o + n]

def test_chunk_boundaries():
    k.CHUNK = 4096
    for form in ('a', 'u'):
        pat = f"x'{H}'".encode() if form == 'a' else f"x'{H}'".encode('utf-16le')
        for pos in list(range(4096 - len(pat) - 3, 4096 + 3)) + [0, 8000, 12000 - len(pat)]:
            blob = bytearray(random.Random(1).randbytes(12000))
            blob[pos:pos + len(pat)] = pat
            got = k.scan_reader(FakeReader(bytes(blob)))
            assert got == {SALT: KEY}, (form, pos, got)

def test_region_filter():
    W = k
    assert W.region_wanted(W.MEM_COMMIT, 0x04, 0x20000)
    assert not W.region_wanted(0x2000, 0x04, 0x20000)           # reserved
    assert not W.region_wanted(W.MEM_COMMIT, 0x01, 0x20000)     # noaccess
    assert not W.region_wanted(W.MEM_COMMIT, 0x104, 0x20000)    # guard
    assert not W.region_wanted(W.MEM_COMMIT, 0x20, W.MEM_IMAGE) # code
    assert W.region_wanted(W.MEM_COMMIT, 0x04, W.MEM_IMAGE)     # .data

def test_mbi_layout():
    import ctypes
    s = ctypes.sizeof(k.MEMORY_BASIC_INFORMATION)
    assert s == (48 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28), s   # winnt.h sizes

def test_data_dir(tmp=None):
    import tempfile
    with tempfile.TemporaryDirectory() as t:
        u = os.path.join(t, 'users', 'abc123'); os.makedirs(os.path.join(u, 'chat_data'))
        open(os.path.join(u, 'talkUser.edb'), 'wb').write(b'x' * 32)
        for p in (u, os.path.join(u, 'chat_data'), os.path.join(t, 'users'), t):
            assert k.find_user_dir(p) == u, p

if __name__ == '__main__':
    for n, f in list(globals().items()):
        if n.startswith('test_'): f(); print('ok', n)
