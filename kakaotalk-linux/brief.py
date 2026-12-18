#!/usr/bin/env python3
# usage: brief.py FILE SINCE MAXCHARS -> compact view: one line per message
import re,sys
f,since,mx=sys.argv[1],sys.argv[2],int(sys.argv[3])
lines=open(f,encoding='utf-8',errors='replace').read().replace('\r','').split('\n')
on=False;cur=None;out=[];date=''
def flush():
    global cur
    if cur: out.append(cur[:mx]+(' …' if len(cur)>mx else ''))
    cur=None
for l in lines:
    m=re.match(r'-{5,} (\d{4})년 (\d+)월 (\d+)일',l)
    if m:
        flush(); date='%04d-%02d-%02d'%tuple(map(int,m.groups())); on=date>=since
        if on: out.append('== '+date); 
        continue
    if not on: continue
    if re.match(r'\[[^\]]+\] \[(오전|오후) \d+:\d+\]',l):
        flush(); cur=l
    elif cur is not None and l.strip():
        cur+=' ⏎ '+l.strip()
flush(); print('\n'.join(out))
