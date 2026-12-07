"""Scratch: read every All STEM Connections posting (list page + each detail page's JSON-LD) into probe_out/asc_all.json."""
import os, re, json, time, html
from concurrent.futures import ThreadPoolExecutor
import requests, threading
_tl = threading.local()

def sess():
    if not hasattr(_tl, 's'):
        _tl.s = requests.Session()
    return _tl.s

OUT = "probe_out"
os.makedirs(OUT, exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/131.0 Safari/537.36",
      "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
      "Accept-Language": "en-US,en;q=0.9"}


def text(h):
    h = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</h\d>", "\n", h or "")
    t = html.unescape(re.sub(r"<[^>]+>", " ", h))
    return re.sub(r"[ \t\xa0]+", " ", re.sub(r"\n\s*\n+", "\n", t)).strip()


s = requests.Session()
ERRS = []
r = s.get("https://app.allstemconnections.com/CareerSearch", headers=UA, timeout=60)
t = r.text
cats = {int(m.group(1)): html.unescape(m.group(2)) for m in
        re.finditer(r'<a new \{ id=(\d+) \}[^>]*>(.*?)&nbsp;&lpar;', t)}
rows = []
for m in re.finditer(r'<table id="tbl(\d+)"(.*?)</table>', t, re.S):
    cid = int(m.group(1))
    for x in re.finditer(r'<tr><td class="normal-size"><a href="([^"]+)">(.*?)</a></td><td[^>]*>.*?</i>\s*(.*?)</td>'
                         r'<td[^>]*>.*?</i>\s*(.*?)</td><td[^>]*>.*?</i>\s*(.*?)</td></tr>', m.group(2), re.S):
        rows.append({"cat": cats.get(cid, str(cid)), "url": "https://app.allstemconnections.com" + html.unescape(x.group(1)) if x.group(1).startswith("/") else html.unescape(x.group(1)),
                     "title": html.unescape(x.group(2)).strip(), "list_pay": x.group(3).strip(),
                     "list_date": x.group(4).strip(), "city": html.unescape(x.group(5)).strip()})
print("rows", len(rows))


def one(row):
    for attempt in range(3):
        try:
            r = sess().get(row["url"], headers=UA, timeout=40)
            break
        except Exception as e:
            r = None
            row.setdefault("exc", []).append(f"{e.__class__.__name__}: {str(e)[:200]}")
            if len(ERRS) < 5:
                ERRS.append(1)
                print("EXC", row["url"], e.__class__.__name__, str(e)[:300], flush=True)
            time.sleep(3)
    if r is None or not r.ok:
        row["err"] = getattr(r, "status_code", "fail")
        return row
    p = r.text
    m = re.search(r'(?is)<script[^>]*ld\+json[^>]*>(.*?)</script>', p)
    if m:
        try:
            d = json.loads(m.group(1))
            v = ((d.get("baseSalary") or {}).get("value") or {})
            a = ((d.get("jobLocation") or {}).get("address") or {})
            row.update({"ld_title": d.get("title"), "type": d.get("employmentType"), "posted": d.get("datePosted"),
                        "valid": d.get("validThrough"), "min": v.get("minValue"), "max": v.get("maxValue"),
                        "unit": v.get("unitText"), "loc": f"{a.get('addressLocality','')}, {a.get('addressRegion','')}",
                        "postal": a.get("postalCode"), "desc": text(d.get("description")),
                        "skills": text(d.get("skills")),
                        "remote": d.get("jobLocationType")})
        except ValueError:
            row["err"] = "badjson"
    body = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", p)
    flat = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", body)))
    m = re.search(r"Job ID:\s*(\S+)\s*Reference Code:\s*(.*?)\s*\$", flat)
    if m:
        row["job_id"], row["ref"] = m.group(1), m.group(2)[:80]
    time.sleep(0.4)
    return row


PRI = re.compile(r"data|analy|statist|\bai\b|machine|\bml|scien|program|model|bio|clinic|pharm|lab|chem|regulat|valid|quality|assay|research", re.I)
rows.sort(key=lambda r: (0 if r["cat"].startswith(("Biotech", "Medical", "Quality")) else 1 if PRI.search(r["title"]) else 2))
START = time.time()
out = []
def guarded(row):
    if time.time() - START > 30 * 60:
        row["err"] = "skipped (time)"
        return row
    t0 = time.time()
    r = one(row)
    r["secs"] = round(time.time() - t0, 1)
    return r
with ThreadPoolExecutor(max_workers=4) as ex:
    for i, r in enumerate(ex.map(guarded, rows)):
        out.append(r)
        if i % 100 == 0:
            print(i, round(time.time() - START), "s", flush=True)
print("read", sum(1 for x in out if "desc" in x), "errors", sum(1 for x in out if "err" in x))
json.dump(out, open(os.path.join(OUT, "asc_all.json"), "w", encoding="utf-8"), ensure_ascii=False)
