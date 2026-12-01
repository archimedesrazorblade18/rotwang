"""How does each staffing firm's own job search work?

Opens every firm's job page in a real (headless) browser, types a keyword
into its search box the way a person would, and records what the site does:
the address of the results page, or the data feed the page calls behind the
scenes, and the jobs that come back. A second, nonsense keyword checks that
the search really filters.

Sites behind a human-verification wall (Cloudflare, captchas) are reported
and left alone.

Run on GitHub (discover.yml). Prints one DISCOVER {...} line per firm and
writes staffing_discovery.json.
"""
from __future__ import annotations

import asyncio
import json
import re
import sys
from urllib.parse import quote, quote_plus, urljoin, urlparse

from playwright.async_api import async_playwright

KW = "biostatistician"
JUNK = "qzxvbnkw"
JOBLINK = re.compile(r"/(?:jobs?|job-details?|job-listing|careers?/job|position|opening|vacanc(?:y|ies)|jb|requisition)s?/[^?#]{4,}", re.I)
SEARCH_SEL = ", ".join([
    'input[type="search"]', 'input[name*="key" i]', 'input[name*="search" i]', 'input[name="q"]',
    'input[name*="query" i]', 'input[name*="kw" i]', 'input[name*="title" i]', 'input[name="s"]',
    'input[placeholder*="keyword" i]', 'input[placeholder*="search" i]', 'input[placeholder*="title" i]',
    'input[placeholder*="skill" i]', 'input[aria-label*="search" i]', 'input[aria-label*="keyword" i]',
    'input[id*="keyword" i]', 'input[id*="search" i]', 'input[id*="query" i]'])
# A real wall: the page title says so, or a challenge page stands in for the site.
# (Many sites load Google reCAPTCHA only for their contact forms; that is no wall.)
BLOCK_TITLE = re.compile(r"just a moment|attention required|access denied|verify you are human|are you a robot|"
                         r"request blocked|security check|captcha", re.I)
BLOCK_PAGE = re.compile(r"cdn-cgi/challenge-platform|cf-chl-|cf-turnstile|/_Incapsula_Resource|px-captcha|"
                        r"geo\.captcha-delivery\.com|hcaptcha\.com/1/api", re.I)
JOBS_NAV = re.compile(r"^\s*(find (a )?jobs?|search (all )?jobs|job search|jobs|current (jobs|openings|vacancies)|"
                      r"open (positions|roles|jobs)|view (all )?jobs|opportunities|browse jobs|vacancies)\s*$", re.I)
URL_TRIES = ["?keywords={q}", "?keyword={q}", "?q={q}", "?s={q}", "?search={q}", "?query={q}", "?kw={q}",
             "search?q={q}", "search?keywords={q}", "?search_keywords={q}", "?k={q}", "?term={q}"]


def job_items(d, path="$"):
    """Lists of job-like records inside a JSON answer: (path, count, keys, titles)."""
    found = []
    if isinstance(d, list) and d and all(isinstance(x, dict) for x in d[:10]):
        keys = set().union(*[set(x) for x in d[:10]])
        tk = next((k for k in keys if re.search(r"^(title|jobtitle|job_title|position|positiontitle|name|"
                                                 r"jobname|post_title|displaytitle)$", k, re.I)), None)
        if tk and len(d) >= 1:
            titles = [str(x.get(tk))[:80] for x in d[:6] if x.get(tk)]
            found.append((path, len(d), sorted(keys)[:40], tk, titles))
    if isinstance(d, dict):
        for k, v in d.items():
            found += job_items(v, f"{path}.{k}")
    elif isinstance(d, list):
        for i, v in enumerate(d[:3]):
            if isinstance(v, (dict, list)):
                found += job_items(v, f"{path}[{i}]")
    return found


async def links(page):
    try:
        got = await page.eval_on_selector_all(
            "a[href]", "els => els.map(e => [e.href, (e.innerText || e.textContent || '').trim().slice(0, 140)])")
    except Exception:
        return []
    out, seen = [], set()
    for h, t in got:
        if JOBLINK.search(h or "") and h not in seen:
            seen.add(h)
            out.append((h, " ".join((t or "").split())))
    return out


async def body_text(page):
    try:
        return (await page.content())[:400000]
    except Exception:
        return ""


async def dismiss(page):
    """Decline optional cookies where a banner offers it, so the search box can be reached."""
    for label in ("Reject all", "Reject All", "Decline", "Only necessary", "Necessary only", "Reject"):
        try:
            b = page.get_by_role("button", name=label)
            if await b.count():
                await b.first.click(timeout=1500)
                return
        except Exception:
            pass


async def run_search(page, term):
    """Type the term into the page's search box and submit. True if a box was found."""
    boxes = page.locator(SEARCH_SEL)
    n = await boxes.count()
    for i in range(min(n, 6)):
        b = boxes.nth(i)
        try:
            if not await b.is_visible():
                continue
            await b.click(timeout=2000)
            await b.fill(term, timeout=2000)
            await b.press("Enter")
            try:
                await page.wait_for_load_state("networkidle", timeout=12000)
            except Exception:
                pass
            await page.wait_for_timeout(2500)
            return True
        except Exception:
            continue
    return False


async def one(browser, name, url):
    rec = {"firm": name, "start": url}
    ctx = await browser.new_context(user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                                                "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"),
                                    viewport={"width": 1366, "height": 900}, locale="en-US")
    page = await ctx.new_page()
    calls = []

    async def on_resp(resp):
        try:
            req = resp.request
            if req.resource_type not in ("xhr", "fetch"):
                return
            ct = (resp.headers or {}).get("content-type", "")
            entry = {"url": req.url, "method": req.method, "post": (req.post_data or "")[:6000],
                     "status": resp.status, "ct": ct[:60],
                     "headers": {k: v for k, v in (await req.all_headers()).items()
                                 if k.lower() not in ("cookie", "user-agent", "accept-encoding", "content-length")
                                 and not k.startswith(":")}}
            if "json" in ct:
                try:
                    j = await resp.json()
                    entry["items"] = [list(x) for x in job_items(j)][:3]
                except Exception:
                    pass
            calls.append(entry)
        except Exception:
            pass

    page.on("response", lambda r: asyncio.ensure_future(on_resp(r)))
    try:
        resp = await page.goto(url, wait_until="domcontentloaded", timeout=45000)
        rec["status"] = resp.status if resp else None
        try:
            await page.wait_for_load_state("networkidle", timeout=10000)
        except Exception:
            pass
        html = await body_text(page)
        ttl = await page.title()
        wall = BLOCK_TITLE.search(ttl or "") or (BLOCK_PAGE.search(html[:80000]) and len(await links(page)) < 3)
        if wall or (resp and resp.status in (403, 429)):
            rec["blocked"] = True
            rec["why"] = (wall.group(0) if hasattr(wall, "group") else f"HTTP {resp.status if resp else '?'} / challenge page")
            return rec
        await dismiss(page)
        rec["title"] = (await page.title())[:80]
        rec["links_before"] = len(await links(page))
        # A homepage: follow its "Jobs" link first
        if not await page.locator(SEARCH_SEL).count():
            for h, t in await page.eval_on_selector_all(
                    "a[href]", "els => els.map(e => [e.href, (e.innerText || '').trim()])"):
                if JOBS_NAV.match(t or "") and urlparse(h).scheme.startswith("http"):
                    rec["followed"] = h
                    await page.goto(h, wait_until="domcontentloaded", timeout=45000)
                    try:
                        await page.wait_for_load_state("networkidle", timeout=10000)
                    except Exception:
                        pass
                    await dismiss(page)
                    break
        jobs_page = page.url
        rec["jobs_page"] = jobs_page
        before = len(calls)
        typed = await run_search(page, KW)
        rec["search_box"] = typed
        if typed:
            rec["final"] = page.url
            hits = await links(page)
            rec["links_kw"] = len(hits)
            rec["sample"] = [t for _, t in hits[:8]]
            new = calls[before:]
            api = [c for c in new if KW in c["url"].lower() or KW in c["post"].lower()]
            rec["api"] = api[:4]
            rec["api_other_json"] = [c for c in new if c.get("items") and c not in api][:3]
            if KW in page.url.lower():
                rec["get_template"] = page.url.replace(quote_plus(KW), "{q}").replace(quote(KW), "{q}").replace(KW, "{q}")
            # open one result, to learn what a job's own address looks like
            first = next((t for c in new for it in (c.get("items") or []) for t in (it[4] or [])), None) \
                or next((t for t in rec["sample"] if len(t) > 12), None)
            if first:
                try:
                    before_url = page.url
                    await page.get_by_text(first[:60], exact=False).first.click(timeout=5000)
                    try:
                        await page.wait_for_load_state("networkidle", timeout=8000)
                    except Exception:
                        pass
                    await page.wait_for_timeout(1500)
                    rec["detail_example"] = {"title": first, "url": page.url, "changed": page.url != before_url}
                    await page.go_back(timeout=15000)
                except Exception as e:
                    rec["detail_example"] = {"title": first, "error": e.__class__.__name__}
            # same search with a nonsense word: does it filter?
            await page.goto(jobs_page, wait_until="domcontentloaded", timeout=45000)
            try:
                await page.wait_for_load_state("networkidle", timeout=8000)
            except Exception:
                pass
            if await run_search(page, JUNK):
                rec["links_junk"] = len(await links(page))
        if not rec.get("get_template") and not rec.get("api"):
            # no box, or the box changed nothing visible: try common search addresses
            base = jobs_page if jobs_page.endswith("/") or "?" in jobs_page else jobs_page + "/"
            for pat in URL_TRIES:
                u = urljoin(base, pat.format(q=quote_plus(KW)))
                try:
                    r = await page.goto(u, wait_until="domcontentloaded", timeout=30000)
                    try:
                        await page.wait_for_load_state("networkidle", timeout=6000)
                    except Exception:
                        pass
                except Exception:
                    continue
                if not r or r.status >= 400:
                    continue
                hits = await links(page)
                txt = (await body_text(page)).lower()
                if hits and txt.count(KW) >= 2:
                    u2 = urljoin(base, pat.format(q=JUNK))
                    await page.goto(u2, wait_until="domcontentloaded", timeout=30000)
                    try:
                        await page.wait_for_load_state("networkidle", timeout=6000)
                    except Exception:
                        pass
                    junk = len(await links(page))
                    if junk < len(hits):
                        rec["get_template"] = urljoin(base, pat)
                        rec["links_kw"], rec["links_junk"] = len(hits), junk
                        rec["sample"] = [t for _, t in hits[:8]]
                        break
        rec["json_calls"] = [c for c in calls if c.get("items")][:4]
    except Exception as e:
        rec["error"] = f"{e.__class__.__name__}: {str(e)[:160]}"
    finally:
        await ctx.close()
    return rec


async def main(firms):
    out = []
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        sem = asyncio.Semaphore(4)

        async def guarded(n, u):
            async with sem:
                try:
                    r = await asyncio.wait_for(one(browser, n, u), timeout=150)
                except asyncio.TimeoutError:
                    r = {"firm": n, "start": u, "error": "timed out"}
                print("DISCOVER " + json.dumps(r), flush=True)
                return r

        out = await asyncio.gather(*[guarded(n, u) for n, u in firms])
        await browser.close()
    return out


if __name__ == "__main__":
    conf = json.load(open("rotwang_staffing.json"))
    firms = [(n, f["url"] if isinstance(f, dict) else f) for n, f in conf.get("firms", {}).items()]
    firms += [(n, u) for n, u in conf.get("candidates", {}).items()]
    only = [a.lower() for a in sys.argv[1:]]
    if only:
        firms = [f for f in firms if any(o in f[0].lower() for o in only)]
    res = asyncio.run(main(firms))
    json.dump(res, open("staffing_discovery.json", "w"), indent=1)
    ok = [r for r in res if r.get("get_template") or r.get("api")]
    print(f"\n{len(res)} firms: {len(ok)} searchable, "
          f"{sum(1 for r in res if r.get('blocked'))} blocked, {sum(1 for r in res if r.get('error'))} errors")
