"""funding.py - which life-science companies just raised money.

Reads the published trackers of venture rounds and keeps the last six months.
A company with new money is about to run trials, often before it has a
statistician, so radar.py finds and reads these companies' careers sites first.

Sources
  Cure (biotech and medtech trackers): openly published, updated weekly, rounds
      of about $10M and up, with a link to each company's own website.
  Fierce Biotech's fundraising tracker: openly published, rounds of $50M and up.
      Its address carries the year, so the current year's page is tried as well.
  BioBucks (venture and IPO trackers): only the entries shown to everyone. The
      rest of its page sits behind a sign-up and is left alone, even though the
      page's code contains it.

Deals are kept in radar_funded.json, so an entry seen once stays for its six
months even after a tracker moves on.
"""
from __future__ import annotations

import html as htmllib
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

WINDOW_DAYS = 184
CURE = "https://wewillcure.com/insights/news/funding-and-models/"
SOURCES = [
    ("Cure", CURE + "biotech-venture-funding-tracker", "biotech"),
    ("Cure medtech", CURE + "medtech-venture-funding-tracker", "device"),
    ("Fierce", "https://www.fiercebiotech.com/biotech/fierce-biotech-fundraising-tracker-26", "biotech"),
    ("BioBucks", "https://www.biobucks.co/biotech-vc-funding-tracker", "biotech"),
    ("BioBucks IPO", "https://www.biobucks.co/biotech-ipo-tracker", "biotech"),
]
UA = {"User-Agent": "Mozilla/5.0 (compatible; rotwang-radar/1.0; "
                    "+https://github.com/archimedesrazorblade18/rotwang)"}
_NOT_COMPANY = re.compile(r"\b(ventures?|capital|fund|partners|blackstone)\b", re.I)
_NOT_SITE = re.compile(r"(businesswire|prnewswire|globenewswire|linkedin|twitter|x\.com|wewillcure|biobucks|"
                       r"fiercebiotech|endpts|biospace|techcrunch|crunchbase|statnews|google|youtube)\b", re.I)


def text(fragment: str) -> str:
    t = re.sub(r"<(script|style)\b.*?</\1>", " ", fragment, flags=re.I | re.S)
    t = re.sub(r"</(p|div|li|h\d)>|<br\s*/?>", "\n", t, flags=re.I)
    t = re.sub(r"</span>", " ", t, flags=re.I)
    t = htmllib.unescape(re.sub(r"<[^>]+>", "", t)).replace("\xa0", " ")
    return re.sub(r"[ \t]+", " ", re.sub(r"\n\s*\n+", "\n", t)).strip()


def iso_date(s: str, year: str = "") -> str:
    if year and not re.search(r"20\d\d", s or ""):
        s = f"{(s or '').strip()}, {year}"          # some entries give only "November 16"
    s = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", (s or "").strip()).replace(".", "")
    s = re.sub(r"\bSept\b", "Sep", s)
    for f in ("%B %d, %Y", "%b %d, %Y", "%B %d %Y", "%d %b %Y", "%d %B %Y", "%m/%d/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, f).strftime("%Y-%m-%d")
        except ValueError:
            pass
    return ""


def millions(amount: str) -> float:
    """Rough size in millions, for sorting only; the app shows the tracker's own wording."""
    m = re.search(r"([\d,]+(?:\.\d+)?)\s*(billion|bn|b|million|mn|m)?\b", amount or "", re.I)
    if not m:
        return 0.0
    v = float(m.group(1).replace(",", "") or 0)
    unit = (m.group(2) or "").lower()
    return round(v * 1000 if unit.startswith("b") else v if unit else v / 1e6, 1)


def clean_name(raw: str) -> str:
    n = re.sub(r"\s*\((?:formerly|fka|now|previously)?[^)]*\)", "", htmllib.unescape(raw or ""))
    return re.sub(r"\s+", " ", re.split(r"\s+/\s+", n)[0]).strip(" .:*\u200b")


def website(url: str, name: str) -> str:
    """The link's host, when it plainly is the company's own: it shares a word
    (or its first letters) with the name. A tracker sometimes links something else."""
    h = (urlparse(htmllib.unescape(url or "")).hostname or "").lower().removeprefix("www.")
    if not h or _NOT_SITE.search(h):
        return ""
    ws = [w for w in re.split(r"[^a-z0-9]+", name.lower()) if w]
    flat, joined = re.sub(r"[^a-z0-9]", "", h), "".join(ws)
    return h if any(len(w) >= 3 and w[:5] in flat for w in ws[:2]) or joined[:4] in flat else ""


def stage(t: str) -> str:
    """The furthest trial phase mentioned ('Phase 2'), as a fact; the tracker's own text is not kept."""
    ph = re.findall(r"\bPhase\s*(?:(\d)[ab]?|(I{1,3}))(?:\s*/\s*(\d)[ab]?)?", t or "")
    n = [int(x or len(r or "") or 0) for x, r, _ in ph] + [int(z) for _, _, z in ph if z]
    if n:
        return f"Phase {min(4, max(n))}"
    return "Preclinical" if re.search(r"pre-?clinical|IND-enabling|first[- ]in[- ]human", t or "", re.I) else ""


def parse_cure(page: str) -> list[dict]:
    out = []
    parts = re.split(r"<h[2-5]\b[^>]*>", page)[1:]
    year = ""
    for part in parts:
        head, _, body = (re.split(r"(</h\d>)", part, maxsplit=1) + ["", ""])[:3]
        name = clean_name(text(head).replace("\n", " "))
        month = re.fullmatch(r"[A-Z][a-z]+ (20\d\d)", name)       # a "November 2026" heading
        if month:
            year = month.group(1)
        t = text(body)

        def field(label):
            m = re.search(rf"(?:^|\n|(?<=\s)){label}\s*:\s*(.*?)(?=\s*(?:\n|$|(?:Date|Series|Round|Amount|Therapeutic Area|"
                          rf"Focus(?: Area)?|Category|Modality|Technology|Product|Device Type|Notable Investors|Investors)\s*:))", t, re.I | re.S)
            return re.sub(r"\s+", " ", m.group(1)).strip(" *") if m else ""
        date = iso_date(field("Date"), year)
        if not (name and date and len(name) < 70):
            continue
        link = re.search(r'href="([^"]+)"', head)
        out.append({"name": name, "date": date, "round": field("Series") or field("Round"), "amount": field("Amount"),
                    "area": field("Therapeutic Area") or field("Focus(?: Area)?") or field("Category"),
                    "site": website(link.group(1), name) if link else "", "stage": stage(t)})
    return out


def open_part(page: str) -> str:
    """Only what the site shows to everyone: stop at its sign-up wall, and never
    look in the page's embedded data. No recognisable end means nothing is read."""
    ends = [m.start() for m in (re.search(r'class="[^"]*(?:tracker-locked|gated-)[^"]*"', page),
                                re.search(r"self\.__next_f\.push", page)) if m]
    return page[:min(ends)] if ends else ""


def parse_biobucks(page: str) -> list[dict]:
    out = []
    for card in re.split(r"<h3\b[^>]*>", open_part(page))[1:]:
        name, _, body = card.partition("</h3>")
        t = text(body)
        d = re.search(r"\b(\d{1,2} [A-Z][a-z]{2} 20\d\d)\b", t)
        amt = re.search(r"[^\n]*(?:US\$|\$|€|£|RMB|A\$)[\d.,]+[^\n]*", t)
        if not d:
            continue
        rnd = re.search(r"<span\b[^>]*>([^<]+)</span>", body)
        area = re.search(r"Therapeutic area\s*\n\s*([^\n]+)", t, re.I)
        out.append({"name": clean_name(name), "date": iso_date(d.group(1)), "round": htmllib.unescape(rnd.group(1)) if rnd else "",
                    "amount": amt.group(0).strip() if amt else "", "area": area.group(1).strip() if area else "",
                    "site": "", "stage": stage(t)})
    return out


def parse_biobucks_ipo(page: str) -> list[dict]:
    out = []
    for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", open_part(page), re.S):
        c = [text(x) for x in re.findall(r"<td\b[^>]*>(.*?)</td>", row, re.S)]
        i = next((i for i, x in enumerate(c) if iso_date(x)), None)
        if i and len(c) > i + 2:
            out.append({"name": clean_name(c[0]), "date": iso_date(c[i]), "round": "IPO", "amount": c[i + 2],
                        "area": c[1] if i > 1 else "", "site": "", "stage": stage(c[3]) if i == 4 else ""})
    return out


_MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"


def parse_fierce(page: str) -> list[dict]:
    m = re.search(r"tracker '?(\d\d)\b", text(page[:20000]) + " " + page[:20000], re.I)
    year = f"20{m.group(1)}" if m else str(datetime.now(timezone.utc).year)
    t = text(page)
    heads = list(re.finditer(rf"(?:^|\n)\s*((?:{_MONTHS})\.? \d{{1,2}})\s*[\u2014\u2013-]+\s*([^\n]{{2,70}})", t))
    out = []
    for i, h in enumerate(heads):
        body = t[h.end():heads[i + 1].start() if i + 1 < len(heads) else h.end() + 1500]
        ser, amt = re.search(r"Series:\s*([^\n]+)", body), re.search(r"Amount:\s*([^\n]+)", body)
        if amt:
            out.append({"name": clean_name(h.group(2)), "date": iso_date(h.group(1), year),
                        "round": re.split(r"\s*Amount:", ser.group(1))[0].strip() if ser else "",
                        "amount": amt.group(1).strip()[:40], "area": "", "site": "", "stage": stage(body)})
    return out


PARSERS = {"Fierce": parse_fierce, "Cure": parse_cure, "Cure medtech": parse_cure, "BioBucks": parse_biobucks,
           "BioBucks IPO": parse_biobucks_ipo}


def fetch(session, key_of, today: str):
    """(deals by company key, count per source). The newest deal wins; a second
    source only fills in what the first one left out."""
    deals, counts = {}, {}
    since = (datetime.strptime(today, "%Y-%m-%d") - timedelta(days=WINDOW_DAYS)).strftime("%Y-%m-%d")
    yy = today[2:4]
    sources = SOURCES + ([("Fierce", SOURCES[2][1].replace("-26", f"-{yy}"), "biotech")] if yy != "26" else [])
    for label, url, sector in sources:
        try:
            r = session.get(url, headers=UA, timeout=(10, 60))
            r.raise_for_status()
            r.encoding = "utf-8"
            rows = PARSERS[label](r.text)
        except Exception as e:
            counts[label] = f"failed ({e.__class__.__name__})"
            continue
        n = 0
        for d in rows:
            k = key_of(d["name"])
            if not k or not since <= d["date"] <= today or _NOT_COMPANY.search(d["name"]):
                continue
            n += 1
            d["round"] = re.sub(r"^(?=[A-Z](?:[- ]?\d)?(?:\b))(?!IPO|PIPE|Series)", "Series ", d["round"]) if len(d["round"]) < 24 and re.match(r"[A-Z](?:[- ]?\d)?(?:$|\s|,)", d["round"]) else d["round"]
            d.update(usd_m=millions(d["amount"]), source=label.split()[0], source_url=url, sector=sector)
            put(deals, k, d)
        counts[label] = n
    return deals, counts


def put(deals: dict, k: str, d: dict) -> None:
    old = deals.get(k)
    if not old:
        deals[k] = d
        return
    a, b = (d, old) if d["date"] > old["date"] else (old, d)
    deals[k] = {**b, **{f: v for f, v in a.items() if v}}


def update_store(store: dict, deals: dict, today: str) -> dict:
    since = (datetime.strptime(today, "%Y-%m-%d") - timedelta(days=WINDOW_DAYS)).strftime("%Y-%m-%d")
    out = {k: dict(v) for k, v in store.items() if v.get("date", "") >= since}
    for k, d in deals.items():
        seen = out.get(k, {}).get("added") or today
        put(out, k, d)
        out[k]["added"] = seen
    return out


if __name__ == "__main__":
    import requests
    got, n = fetch(requests.Session(), lambda s: re.sub(r"[^a-z0-9]", "", s.lower()),
                   datetime.now(timezone.utc).strftime("%Y-%m-%d"))
    print(n)
    for d in sorted(got.values(), key=lambda d: d["date"], reverse=True):
        print(d["date"], d["name"], "|", d["amount"], "|", d["round"], "|", d["area"][:40], "|", d["site"], "|", d["source"])
