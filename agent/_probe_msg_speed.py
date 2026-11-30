import json, urllib.request, time
base='http://127.0.0.1:4096'
# list one session and fetch messages timing
sessions=json.loads(urllib.request.urlopen(base+'/session',timeout=30).read().decode())
if isinstance(sessions,dict): sessions=sessions.get('data') or sessions.get('sessions') or []
print('n',len(sessions))
sid=sessions[0]['id'] if sessions else ''
print('sid',sid,'title',sessions[0].get('title') if sessions else None)
t0=time.time()
msgs=json.loads(urllib.request.urlopen(base+f'/session/{sid}/message',timeout=60).read().decode())
print('msgs',len(msgs),'ms',int((time.time()-t0)*1000))
# print part types of first assistant/user
for m in msgs[:4]:
 info=m.get('info') or {}
 parts=m.get('parts') or []
 texts=[(p.get('text') or '')[:80] for p in parts if p.get('type')=='text']
 print(info.get('role'), 'parts', [p.get('type') for p in parts], 'text', texts[:1])
