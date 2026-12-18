
import json,subprocess,os,datetime
os.chdir('/workspace/kakao-db')
since="2026-12-06 21:46"
out=[]
if os.path.exists('/workspace/kakaotalk-linux/state/LOGIN_NEEDS_HUMAN'): out.append('LOGIN_NEEDS_HUMAN: 카톡 QR 스캔 필요')
if subprocess.run(['pgrep','-f','login_watchdog'],capture_output=True).returncode: out.append('watchdog NOT running')
rooms=json.loads(subprocess.run(['venv/bin/python','kakao_db.py','rooms','-n','40','--json'],capture_output=True,text=True).stdout)
now=datetime.datetime.now()
hl=json.load(open('/workspace/kakaotalk-linux/state/hearts.json')).get('last_ts','')
for r in rooms:
  if r['chatId']==443712628462329:
    if r['last_author']!='me' and r['last_time']>hl: out.append('HEARTS BEHIND: newest %s by %s, hearts last_ts %s'%(r['last_time'],r['last_author'],hl))
    continue
  if r['type'] in('PlusChat','OpenChat') or r['last_time']<since or r['last_author']=='me': continue
  if r['type']=='DirectChat' or r['name']=='우리집':
    age=int((now-datetime.datetime.strptime(r['last_time'],'%Y-%m-%d %H:%M')).total_seconds()//60)
    out.append('%s [%s] %s: %s (%dmin ago)'%(r['name'],r['type'],r['last_author'],r['last_text'][:120].replace('\n',' '),age))
  else:
    m=subprocess.run(['venv/bin/python','kakao_db.py','messages',str(r['chatId']),'--since',since],capture_output=True,text=True).stdout
    if any(k in m for k in('혁래','Josh','조혁래')): out.append('GROUP mention in '+r['name']+': '+r['last_text'][:120].replace('\n',' '))
print('\n'.join(out))
