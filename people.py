"""people.py - from a job to the person behind it.

Two public sources, nothing else:
  1. the posting itself, when it says who the role reports to (a title);
  2. the company's own leadership page, where it publishes its senior leaders.

Kept: name, title, and the page it came from. Never kept: emails, phone
numbers, or anyone who isn't on the company's own page. LinkedIn is not read.
Gianni's own connections are matched inside the app, in his browser only.
"""
from __future__ import annotations

import html as htmllib
import json
import re
from urllib.parse import urljoin, urlparse

_RANK = r"(?:director|head|vp|svp|evp|president|chief|manager|lead(?:er)?|officer|cmo|ceo|cso|coo)"
_BOSS = re.compile(r"(?:report(?:s|ing)?\s+(?:directly\s+)?(?:in)?to|(?:position|role|you)\s+will\s+report\s+(?:directly\s+)?to)\s*:?\s+"
                   r"(?:the\s+|our\s+|an?\s+|(?:Legend|company)['’]s\s+)?([^.;:()\n]{3,95})", re.I)
_BOSS_END = re.compile(r"\s+(?:and\s+(?:will|is|be|work|serve|collaborat|partner|has|have|lead|play|act)|who|with|in\s+(?:this|our)|"
                       r"this|you|as\s+(?:a|the|an)|to\s+(?:lead|support|ensure)|or\s+designee|,?\s*(?:the|this)\s+(?:role|position|candidate|incumbent|successful)|"
                       r"(?:based|located)|for\s+(?:the|this)\s+(?:role|position))\b.*$", re.I)


def tidy_boss(t: str) -> str:
    t = re.sub(r"(?:\s*/p\b|\s+p\s+strong\b|\s+(?:division\s+)?location\s*/|\s+hours\b).*$", "", re.sub(r"\s+", " ", t), flags=re.I)
    t = re.sub(r",?\s+(?:and\s+)?(?:will|serves?|is|the\s+(?:director|successful))\b.*$", "", _BOSS_END.sub("", t), flags=re.I)
    t = re.sub(r"\s+(?:Location|Department|Schedule|Salary|Employment|Position|Job)\b.*$", "", t)   # the next heading on the page
    t = re.split(r"\s+on the\s+|\bsenior leader\b", t, flags=re.I)[0]
    if re.search(r"^[A-Z]\w+['’]s\s|\bour\b", t):       # a person or "Acme's President", not a title
        t = re.sub(r"^.*?(?:['’]s|\bour)\s+", "", t)
    return re.sub(r"\s*(?:&|\bamp|\band)$", "", t.strip(" ,-–/")).strip(" ,-–/")


def boss(body: str) -> str:
    """'Vice President, Biometrics' from 'you will report directly to the Vice President, Biometrics and...'."""
    body = re.sub(r"\bU\.\s?S\.?(?=[\s,])", "US", re.sub(r"\s*(?:&amp;|\bamp\b;?)\s*", " & ", re.sub(r"</?(?:p|br|li|ul|div|strong|span)\b[^>]*>", "\n", body or "")))
    for m in _BOSS.finditer(body):
        t = tidy_boss(m.group(1))
        if re.search(rf"\b{_RANK}\b", t, re.I) and 1 < len(t.split()) + ("CMO" in t or "CEO" in t) and len(t) <= 80:
            return t[0].upper() + t[1:]
    return ""


# ── leadership pages ─────────────────────────────────────────────────────────
_LEAD_PATH = re.compile(r"leader|management|executive|/(?:our-)?team|/people|who-we-are|about", re.I)
_LEAD_BEST = re.compile(r"leader|management|executive|team", re.I)
_NOT_PAGE = re.compile(r"\.(pdf|jpe?g|png|zip|mp4)$|/(news|blog|press|careers?|jobs?|events?)(/|$)|board-of|scientific-advis", re.I)
_TITLE = re.compile(r"chief|president|\bhead\b|director|\bvp\b|officer|founder", re.I)

# who can say yes to a contract statistician, best first
RANKS = [
    (1, re.compile(r"biometric|biostat|statistic|quantitative scien|data scien", re.I)),
    (2, re.compile(r"chief medical|\bcmo\b", re.I)),
    (3, re.compile(r"clinical (?:development|science|research|affairs)|chief (?:clinical|development)|head of (?:clinical|development)|(?:drug|product) development|late.stage", re.I)),
    (4, re.compile(r"clinical (?:operations|data)|development operations|data management|real.world|medical affairs", re.I)),
    (5, re.compile(r"research (?:and|&) development|\br&d\b|chief scientific|regulatory|translational medicine", re.I)),
    (6, re.compile(r"chief executive|\bceo\b|chief operating|\bcoo\b|president$|^president\b|founder", re.I)),
]


def rank(title: str) -> int:
    if not re.search(r"chief|president|\b[se]?vp\b|\bhead\b|director|officer|founder|\bc[emso]o\b|\bcmo\b", title, re.I):
        return 0
    if re.search(r"\bboard\b|advis|investor|venture|former", title, re.I):
        return 0
    return next((n for n, rx in RANKS if rx.search(title)), 0)


def _lines(page: str) -> str:
    t = re.sub(r"<(script|style|noscript|svg)\b.*?</\1>", " ", page, flags=re.I | re.S)
    t = re.sub(r"</(p|div|li|h\d|a|span|td|section|article|button)>|<br\s*/?>", "\n", t, flags=re.I)
    t = htmllib.unescape(re.sub(r"<[^>]+>", " ", t)).replace("\xa0", " ").replace("\u200b", "")
    return re.sub(r"\n\s*\n+", "\n", re.sub(r"[ \t\r]+", " ", t)).strip()


_ONE_PERSON = re.compile(r"/(?:our-)?(?:team|people|leadership|management|leaders|team-members?)/[a-z][\w.]*-[\w.-]+/?$", re.I)


def _embedded(page: str) -> str:
    """Text a team page keeps in its scripts, for sites that draw the page in the browser."""
    out = []
    for js in re.findall(r"<script\b[^>]*>(.*?)</script>", page, re.S | re.I):
        js = js.replace('\\\\"', '"').replace('\\"', '"')
        if len(_TITLE.findall(js)) >= 3:
            out += [x for x in re.findall(r'"([^"{}<>]{3,300})"', js) if " " in x or _TITLE.search(x)]
    return "\n".join(htmllib.unescape(x) for x in out)[:60000]


def links(get, site: str) -> tuple[str, list[str]]:
    """(home address, the site's own links that look like a leadership page, likeliest first)."""
    home = get(f"https://{site}/") or get(f"https://www.{site}/")
    if home is None:
        return "", []
    host = (urlparse(home.url).hostname or site).lower().removeprefix("www.")
    root, found = host.split(".")[-2] if "." in host else host, {}
    for href, label in re.findall(r"<a\b[^>]*?href=[\"']([^\"'#]+)(?:#[^\"']*)?[\"'][^>]*>(.*?)</a>", home.text, re.S | re.I):
        u = urljoin(home.url, htmllib.unescape(href.strip()))
        p = urlparse(u)
        label = re.sub(r"<[^>]+>|\s+", " ", label)[:60]
        if p.scheme in ("http", "https") and root in (p.hostname or "") and not _NOT_PAGE.search(p.path) \
                and (_LEAD_PATH.search(p.path) or _LEAD_BEST.search(label)):
            found.setdefault(u.split("?")[0].rstrip("/"), 0 if _LEAD_BEST.search(p.path + " " + label) else 1)
    return home.url, sorted(found, key=lambda u: (found[u], len(u)))


def pages(get, site: str) -> list[tuple[str, str]]:
    """[(address, text)] of the pages where this company presents its leaders."""
    home, order = links(get, site)
    if not home:
        return []
    base = home.split("?")[0].rstrip("/")
    solo = [u for u in order if _ONE_PERSON.search(u)]
    if len(solo) >= 4:                             # a page for each person: read them as one
        parts, order = [], [u for u in order if u not in solo]
        for u in solo[:22]:
            r = get(u)
            if r is not None:
                t = _lines(re.sub(r"<(header|nav|footer)\b.*?</\1>", " ", r.text, flags=re.S | re.I))
                m = _TITLE.search(t)
                if m:
                    parts.append(t[max(0, m.start() - 300):m.start() + 250])
        if len(parts) >= 3:
            return [(home.split("?")[0], "\n---\n".join(parts))]
    order = order[:4] + [f"{base}/{x}" for x in ("leadership", "team", "about/leadership", "about", "about-us", "our-team")]
    out, tried = [], set()
    for u in order:
        if u in tried or len(tried) == 8:
            continue
        tried.add(u)
        r = get(u)
        if r is not None and "html" in (r.headers.get("content-type") or "html"):
            t = _lines(r.text)
            if len(_TITLE.findall(t)) < 3:
                t = _embedded(r.text)
            if len(_TITLE.findall(t)) >= 3 and r.url.split("?")[0] not in [x[0] for x in out]:
                out.append((r.url.split("?")[0], t))
        if len(out) == 2:
            break
    return out


ASK = """You read text from ONE company's own leadership page. List the people who WORK AT that company and hold a
senior role in: biometrics/biostatistics/data science, medical (Chief Medical Officer), clinical development, clinical
operations, R&D, regulatory, or are its CEO, COO or President.
Leave out board members, advisors, investors, founders without a current job there, and people whose main job is at another company.
Copy each name and title exactly as printed. Never guess or complete anything.
Return ONLY a JSON array: [{"name": "...", "title": "..."}]. An empty array if there are none."""


def _trim(text: str, n: int = 14000) -> str:
    """Leadership text without the site's menus: from just before the first senior title."""
    cut = re.split(r"\n[^\n]{0,20}(?:board of directors|scientific advis|advisory board)[^\n]{0,20}\n", text, maxsplit=1, flags=re.I)
    if len(_TITLE.findall(cut[0])) >= 4:
        text = cut[0]                              # the leaders come first; the board isn't wanted
    m = re.search(r"chief (?:executive|medical|operating)|president", text, re.I)
    return text[max(0, (m.start() if m else 0) - 400):][:n]


def check(found, text: str) -> list[dict]:
    """Keep a person only if the page really prints that name, with that title close by."""
    flat, out, seen = re.sub(r"\s+", " ", text), [], set()
    for p in found if isinstance(found, list) else []:
        if not isinstance(p, dict):
            continue
        name = re.sub(r"\s+", " ", str(p.get("name") or "")).strip(" ,")
        title = re.sub(r"\s+", " ", str(p.get("title") or "")).strip(" ,")
        short = re.split(r",", name)[0].strip()
        if not (2 <= len(short.split()) <= 5 and 3 <= len(title) <= 130) or short.lower() in seen or not rank(title):
            continue
        if short.isupper():
            shown = " ".join(w.title() if len(w) > 2 else w for w in short.split())
        else:
            shown = re.sub(r"^(?:dr|mr|ms|mrs|prof)\.?\s+", "", short, flags=re.I)
        near = any(title.lower()[:28] in flat[max(0, m.start() - 220):m.end() + 260].lower()
                   for m in re.finditer(re.escape(short), flat))
        if near:
            seen.add(short.lower())
            out.append({"n": shown, "t": title, "r": rank(title)})
    return sorted(out, key=lambda p: p["r"])


def pick(people: list[dict], n: int = 4) -> list[dict]:
    """The best few: the chief executive only where the company shows nobody closer to trials."""
    near = [p for p in people if p["r"] < 6][:n]
    return near if len(near) >= 2 else near + [p for p in people if p["r"] == 6][:2]


def leaders(get, ask, site: str) -> dict:
    """{'page': address, 'people': [...]} for one company, or an empty answer."""
    best = {"page": "", "people": []}
    for url, text in pages(get, site):
        t = _trim(text)
        got = check(ask(ASK, t), text)
        if got and (not best["people"] or got[0]["r"] < best["people"][0]["r"] or len(got) > len(best["people"]) + 1):
            best = {"page": url, "people": pick(got)}
        if best["people"] and best["people"][0]["r"] <= 3:
            break
    return best
