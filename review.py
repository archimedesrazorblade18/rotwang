import json,re
from collections import Counter
from datetime import date
from concurrent.futures import ThreadPoolExecutor
import requests,radar as R
j=requests.get('https://boards-api.greenhouse.io/v1/boards/legendcareers/jobs',timeout=30).json()['jobs']
print('LEGEND LIVE',len(j),[(q['title'],q['location']['name'],q['first_published'][:10],q['absolute_url']) for q in j if re.search('statist|contract|clinical data|data manag|temp',q['title'],re.I)])
reg=json.load(open('radar_companies.json'))
K=[k for k,c in reg.items() if c.get('status')=='watching' and c.get('ats') in('smartrecruiters','lever','greenhouse','ashby','workable','recruitee','bamboohr') and not set(c.get('sectors')or[])<= {'energy'}]
print('checking',len(K))
res=R._read_many(K,reg); C=Counter(); stale=[]
for k,(roles,ok) in res.items():
    a=reg[k]['ats']
    if not ok: C[a,'failed']+=1; continue
    if not roles: C[a,'empty']+=1; continue
    ds=[]
    for r in roles:
        m=re.match(r'20\d\d-\d\d-\d\d',str(getattr(r,'posted','') or ''))
        if m: ds.append(m[0])
    if not ds: C[a,'undated']+=1; continue
    age=(date.today()-date.fromisoformat(max(ds))).days
    if age>365: C[a,'newest over 1 year old']+=1; stale.append((reg[k]['name'],a,max(ds),len(roles),reg[k].get('trials')))
    elif age>180: C[a,'newest 6-12 months']+=1
    else: C[a,'alive']+=1
T=Counter()
for (a,s),n in C.items(): T[s]+=n
print('TOTAL',T); print('BY',C); print('STALE',sorted(stale,key=lambda x:-(x[4] or 0))[:40])
