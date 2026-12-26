import json,re,time,html
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urljoin,urlparse
import requests,careers
UA=careers.UA
def get(u,**k):
    try: return requests.get(u,headers=UA,timeout=(8,20),**k)
    except Exception as e: return None
txt=lambda h: re.sub(r'\s+',' ',html.unescape(re.sub(r'<[^>]+>',' ',re.sub(r'<(script|style)\b.*?</\1>',' ',h,flags=re.S|re.I))))
R=json.load(open('data.json'))['roles']; REG=json.load(open('radar_companies.json')); F=json.load(open('radar_funded.json')); DF=json.load(open('data.json'))['funded']
core=re.compile(r'biostat|statistic|biometric|sas\b|epidemiolog|real.world|rwe|heor|pharmacomet|cdisc',re.I)
rep=re.compile(r"(?:report(?:s|ing)?\s+(?:directly\s+)?(?:in)?to|reports\s+into)\s+(?:the\s+|our\s+|an?\s+)?([A-Z][^.;:,]{3,70})")
closed=re.compile(r'no longer (?:accepting|available|active|open)|position (?:has been |is )?(?:filled|closed)|job (?:has )?expired|posting (?:has )?(?:expired|closed)|not found|this job is closed',re.I)
def body(r):
    u=r['url']; m=re.search(r'greenhouse\.io/(?:embed/job_app\?for=)?([\w-]+)/jobs/(\d+)',u)
    if m:
        eu='.eu' if '.eu.' in u else ''
        x=get(f'https://boards-api{eu}.greenhouse.io/v1/boards/{m[1]}/jobs/{m[2]}')
        if x is not None and x.status_code==200: return 200,txt(html.unescape(x.json().get('content','')))
        return (x.status_code if x is not None else 0),''
    x=get(u); return (x.status_code if x is not None else 0),(txt(x.text) if x is not None else '')
def chk(r): s,b=body(r); return r,s,b
C=[r for r in R if core.search(r['title'])]
with ThreadPoolExecutor(12) as ex: out=list(ex.map(chk,C))
for k in('contract','pitch'):
    X=[o for o in out if o[0]['kind']==k]
    ok=[o for o in X if o[1]==200 and len(o[2])>800]
    print('LINKS',k,len(X),'status',Counter(o[1] for o in X).most_common(8),'gone',sum(o[1] in(404,410) or bool(closed.search(o[2][:6000])) for o in X),'readable',len(ok),'names boss title',sum(bool(rep.search(o[2])) for o in ok))
    print('  GONE:',[(o[0]['title'][:40],o[0]['company'][:20]) for o in X if o[1] in(404,410) or closed.search(o[2][:6000])][:14])
    print('  BOSS:',[(o[0]['company'][:18],rep.search(o[2])[1][:55]) for o in ok if rep.search(o[2])][:45])
# leadership pages of funded companies and hiring companies
sites={f['name']:f['site'] for f in DF if f['site']}
for r in C:
    if r['direct']:
        for c in REG.values():
            if c.get('name')==r['company'] and c.get('website'): sites.setdefault(r['company'],c['website'])
lead=re.compile(r'leadership|management|/team|our-team|people|about',re.I); cmo=re.compile(r'chief medical officer|chief development officer|head of (?:clinical|biometrics|biostat|development)|(?:vp|vice president)[^.]{0,30}(?:clinical|biometric|biostat|development)',re.I); bio=re.compile(r'(?:head|vp|vice president|director|chief)[^.]{0,25}(?:biometric|biostat|data science)|(?:biometric|biostat)[^.]{0,20}(?:head|lead)',re.I)
def team(it):
    n,s=it; h=get('https://'+s) or get('https://www.'+s)
    if h is None or h.status_code!=200: return n,'site refused' if h is not None else 'no answer',0,0
    L=[]
    for u,t in re.findall(r'<a\b[^>]*href="([^"#]+)"[^>]*>(.*?)</a>',h.text,re.S|re.I):
        a=urljoin(h.url,html.unescape(u))
        if urlparse(a).hostname and s.split('.')[0] in urlparse(a).hostname and (lead.search(urlparse(a).path) or lead.search(txt(t))) and a not in L: L.append(a)
    L.sort(key=lambda a:0 if re.search('leader|manage|team',a,re.I) else 1); T=txt(h.text)
    for a in L[:4]:
        x=get(a)
        if x is not None and x.ok: T+=' '+txt(x.text)
    return n,'read',len(cmo.findall(T)),len(bio.findall(T))
with ThreadPoolExecutor(12) as ex: tm=list(ex.map(team,sites.items()))
print('TEAM sites',len(tm),Counter(t[1] for t in tm),'clinical decision maker titled',sum(t[2]>0 for t in tm),'biometrics leader titled',sum(t[3]>0 for t in tm),[t[0] for t in tm if t[3]][:20])
# wrong-board check: do watched health companies' other boards exist
def alt(kc):
    k,c=kc; base=re.sub(r'[^a-z0-9]','',re.sub(r'\b(inc|corp|usa?|ltd|llc|holdings|company|co)\b','',c['name'].lower())); s=re.sub(r'(therapeutics|pharmaceuticals|biosciences|biotech|pharma|bio|medicines|sciences)$','',base)
    hits=[]
    for t in dict.fromkeys([base,s+'careers',s,s+'bio',s+'tx',base+'careers',s+'inc']):
        if len(t)<4 or (c.get('ats')=='greenhouse' and str(c.get('token')).lower()==t): continue
        x=get(f'https://boards-api.greenhouse.io/v1/boards/{t}/jobs')
        if x is not None and x.status_code==200:
            j=x.json().get('jobs',[]); nm=''
            if j:
                b=get(f'https://boards-api.greenhouse.io/v1/boards/{t}'); nm=(b.json().get('name') or '') if b is not None and b.ok else ''
                if s and re.sub(r'[^a-z0-9]','',nm.lower()).startswith(s): hits.append((t,nm,len(j),[q['title'][:50] for q in j if core.search(q['title'])][:4]))
    return c['name'],c.get('status'),c.get('ats'),c.get('token'),c.get('jobs'),hits
W=[(k,c) for k,c in REG.items() if (set(c.get('sectors')or[])&{'biotech','pharma','diagnostics','device','health'} or c.get('trials',0)>0) and not c.get('part_of') and (c.get('trials',0)>=5 or c.get('ticker') and c.get('trials',0)>=2) and c.get('ats')!='greenhouse']
W.sort(key=lambda x:-x[1].get('trials',0)); print('ALT candidates',len(W)); W=W[:450]
with ThreadPoolExecutor(10) as ex: al=[a for a in ex.map(alt,W) if a[5]]
print('ALT checked',len(W),'have a Greenhouse board we do not read',len(al)); 
for a in al: print('  ',a)
