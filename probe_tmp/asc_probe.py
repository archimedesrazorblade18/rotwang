"""Scratch probe for All STEM Connections (allstemconnections.com). Saves raw pages to probe_out/."""
import os, re, json, time, sys
import requests

OUT = "probe_out"
os.makedirs(OUT, exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/131.0 Safari/537.36",
      "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
      "Accept-Language": "en-US,en;q=0.9"}
s = requests.Session()


def save(name, url, **kw):
    try:
        r = s.get(url, headers=UA, timeout=40, allow_redirects=True, **kw)
        body = r.text or ""
        hist = " <- ".join(f"{h.status_code} {h.url}" for h in r.history)
        print(f"{r.status_code} {len(body):>8} {r.headers.get('content-type','')[:40]:40} {url} -> {r.url} {hist}")
        with open(os.path.join(OUT, name), "w", encoding="utf-8") as f:
            f.write(f"<!-- {r.status_code} {r.url} -->\n" + body)
        return r
    except Exception as e:
        print(f"ERR {url} {e.__class__.__name__} {e}")
        return None


r = save("find_jobs.html", "https://www.allstemconnections.com/find-jobs/")
for nm, u in [("www_robots.txt", "https://www.allstemconnections.com/robots.txt"),
              ("www_sitemap.xml", "https://www.allstemconnections.com/sitemap.xml"),
              ("www_sitemap_index.xml", "https://www.allstemconnections.com/sitemap_index.xml"),
              ("www_home.html", "https://www.allstemconnections.com/"),
              ("app_robots.txt", "https://app.allstemconnections.com/robots.txt"),
              ("app_sitemap.xml", "https://app.allstemconnections.com/sitemap.xml"),
              ("app_root.html", "https://app.allstemconnections.com/"),
              ("app_careersearch.html", "https://app.allstemconnections.com/CareerSearch"),
              ("app_careersearch_search.html", "https://app.allstemconnections.com/CareerSearch/Search"),
              ("app_careersearch_jobs.html", "https://app.allstemconnections.com/CareerSearch/Jobs"),
              ]:
    save(nm, u)

# a few job detail pages
links = []
if r is not None:
    links = list(dict.fromkeys(re.findall(r'href="(https://app\.allstemconnections\.com/CareerSearch/JobDetail/[^"]+)"', r.text)))
    print("detail links on find-jobs:", len(links))
    # any other script / iframe sources
    print("scripts:", re.findall(r'<script[^>]+src="([^"]+)"', r.text)[:40])
    print("iframes:", re.findall(r'<iframe[^>]+src="([^"]+)"', r.text)[:10])
picks = [u for u in links if "WR?" in u][:3] + [u for u in links if "OA?" in u][:3]
for i, u in enumerate(picks):
    save(f"detail_{i}.html", u.replace("&amp;", "&"))
    time.sleep(1)
