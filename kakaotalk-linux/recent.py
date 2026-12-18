#!/usr/bin/env python3
# usage: recent.py FILE [SINCE=2026-12-01]  -> prints messages on/after SINCE (continuation lines kept)
import re,sys
f=sys.argv[1]; since=sys.argv[2] if len(sys.argv)>2 else '2026-12-01'
out=[];on=False
for line in open(f,encoding='utf-8',errors='replace').read().replace('\r','').split('\n'):
    m=re.match(r'-{5,} (\d{4})년 (\d+)월 (\d+)일',line)
    if m: on='%04d-%02d-%02d'%tuple(map(int,m.groups()))>=since
    if on: out.append(line)
print('\n'.join(out))
