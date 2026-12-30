#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   pipeline/fetch_headcount.py
#
#  z151 - HEADCOUNT. Every company's employee count over time, revenue per employee, and the
#  market's hiring breadth (how many companies are cutting vs growing - the labor side of a slowdown).
#  Sources, best first (each point keeps its source):
#    filing   - FMP's employee-count history (read from 10-K / 10-Q / 20-F), through the key proxy (no
#               key in this repo); quarterly where a company reports it quarterly (Meta, Alphabet…)
#    sec      - SEC XBRL frames, dei:EntityNumberOfEmployees (one request covers every filer for a period)
#    wikidata - Wikidata P1128 "employees" with its point-in-time date (mostly annual, from annual reports)
#    profile  - today's employee count on the books' quote pages, kept as a dated snapshot when it changes
#  Revenue per employee = trailing-12-month revenue at each headcount date (the books' quarterly income
#  statements; annual revenue when quarters are missing) ÷ employees.
#    -> data/headcount/<T>.json, data/headcount/index.json (compact, for the app and the bot),
#       data/headcount/summary.json (market breadth: now, by sector, by year)
#  z261: a book's Wikidata profile gives its QID only when it is the company (company_identity.check - the books' fetch
#  matched UNH to the University of New Hampshire, MS to EgyptAir …); a ticker whose profile isn't is looked up by its
#  NYSE / NASDAQ listing instead, like a ticker with no profile.
# ============================================================
try:                                   # z211: TRAPP2-1 (disabled on GitHub since 11-24) from the local runner's mirror
    import t21_mirror as _t21          # - every urlopen of a TRAPP2-1 raw URL in this process tries it first (t21_mirror.py)
    _t21.install()
except Exception:                      # the module not committed yet: GitHub only, as before
    _t21 = None
import json
import math
import os
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone

import company_identity                                           # z261: is the book's Wikidata profile the company?
from earnings_common import OUT as EOUT, num, now_iso, read, write

OUT = EOUT.parent / "headcount"
RAW = "https://raw.githubusercontent.com/TheMostLocal"
BOOKS = ("TRAPP2", "TRAPP2-1", "TRAPP2-2", "TRAPP2-3", "TRAPP2-4", "TRAPP2-5", "TRAPP2-6")   # z178: + TRAPP2-4 (150 companies a run, rotating)
SEC_UA = (os.environ.get("SEC_USER_AGENT") or "").strip()     # z152: SEC refuses requests without "Name email" - repo variable
PROXY = (os.environ.get("KEY_PROXY") or "").strip()
FMP_PER_RUN = int(os.environ.get("HEADCOUNT_FMP_PER_RUN", "150"))
TENK_DOCS = int(os.environ.get("TENK_DOCS_PER_RUN") or "600")      # z155: annual reports read per run (backfill: more)
PRIORITY = {"filing": 4, "tenk": 4, "sec": 3, "wikidata": 2, "profile": 1}   # z155: tenk = the annual report's own sentence


def log(*a):
    print("[headcount]", *a, flush=True)


def get_json(url, headers=None, timeout=60, data=None):
    req = urllib.request.Request(url, data=data, headers=dict({"User-Agent": "valuatio-headcount"}, **(headers or {})))
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def sparql(query, tries=5):
    """z152: Wikidata's query service, by POST (big VALUES lists), honouring its rate limit - on a 429 it
    waits what the server asks (Retry-After, else 65 s: during outages it allows 1 request a minute)."""
    body = urllib.parse.urlencode({"query": query, "format": "json"}).encode()
    for k in range(tries):
        try:
            return get_json("https://query.wikidata.org/sparql", data=body, timeout=120,
                            headers={"User-Agent": "Valuatio headcount (github.com/TheMostLocal)", "Accept": "application/sparql-results+json",
                                     "Content-Type": "application/x-www-form-urlencoded"})
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) and k < tries - 1:
                wait = int(e.headers.get("Retry-After") or 65) if e.headers else 65
                log(f"Wikidata {e.code} - waiting {min(wait, 120)} s (try {k + 2}/{tries})")
                time.sleep(min(wait, 120))
                continue
            raise
    return None


def d(s):
    try:
        return date.fromisoformat(str(s)[:10])
    except (TypeError, ValueError):
        return None


def clean_date(s):
    """z154: an ISO date or None. Wikidata gives year- or month-precision times as "2023-00-00" /
    "2023-06-00" (→ the year's / month's last day) and "unknown value" as a blank-node URL (→ dropped)."""
    s = str(s or "").strip().lstrip("+")[:10]
    if d(s):
        return s
    import calendar
    import re
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", s)
    if not m:
        return None
    y, mo, dd = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if mo == 0:
        mo, dd = 12, 31
    elif dd == 0:
        dd = calendar.monthrange(y, mo)[1]
    try:
        return date(y, mo, dd).isoformat()
    except ValueError:
        return None


# ---------------------------------------------------------------- universe
def universe():
    """{T: {name, sector, employees (profile), revenue (TTM), currency}} - S&P members + the books' US stocks."""
    out = {}
    for b in BOOKS:
        try:
            rows = get_json(f"{RAW}/{b}/main/data/master.json")
            rows = rows if isinstance(rows, list) else rows.get("rows") or []
            for x in rows:
                t = str(x.get("ticker") or "").upper()
                if not t or t.startswith("^") or t.endswith(("=X", "=F", "-USD")) or "." in t:
                    continue
                if str(x.get("asset_class") or "Equity") not in ("Equity", ""):
                    continue
                out.setdefault(t, {"name": x.get("name"), "sector": x.get("sector"), "book": b,
                                   "employees": num(x.get("employees")), "revenue": num(x.get("revenue")),
                                   "currency": x.get("financialCurrency") or x.get("currency") or "USD",
                                   # z261: what company_identity.check reads (is the book's Wikidata profile this company?)
                                   "web_url": x.get("web_url") or x.get("website"), "country": x.get("country"),
                                   "industry": x.get("industry")})
        except Exception as e:
            log(f"{b} master: {e}")
    uni = read(EOUT / "universe.json", {}) or {}
    for m in ((uni.get("indices") or {}).get("SPY") or {}).get("members") or []:
        out.setdefault(m["ticker"], {"name": m.get("name"), "sector": m.get("sector"), "book": None})
        if not out[m["ticker"]].get("sector"):
            out[m["ticker"]]["sector"] = m.get("sector")
    return out


# ---------------------------------------------------------------- SEC frames
def sec_points(tickers):
    """{T: [(date, employees, form)]} from dei:EntityNumberOfEmployees frames, every filer per period.
    `tickers` = the universe dict (names used when the ticker map is refused)."""
    out = {}
    if not SEC_UA or "@" not in SEC_UA:
        log("SEC skipped - set the repo variable SEC_USER_AGENT to 'Your Name your@email.com' (SEC refuses anonymous requests)")
        return out
    by_cik, by_name = {}, {}
    try:
        cik_map = get_json("https://www.sec.gov/files/company_tickers.json", headers={"User-Agent": SEC_UA})
        by_cik = {int(v["cik_str"]): str(v["ticker"]).upper().replace(".", "-") for v in cik_map.values()}
    except Exception as e:
        log(f"SEC ticker map unavailable ({e}) - matching the frames by company name instead")
        from credit_name import norm
        by_name = {norm(info.get("name")): t for t, info in tickers.items() if info.get("name")}
    cache = read(OUT / "_sec_frames.json", {}) or {}
    this_year = date.today().year
    periods = [f"CY{y}" for y in range(2012, this_year + 1)] + [f"CY{y}Q{q}I" for y in range(2012, this_year + 1) for q in (1, 2, 3, 4)]
    hits = 0
    for p in periods:
        y = int(p[2:6])
        if p in cache and y < this_year - 1:
            rows = cache[p]
        else:
            rows = []
            for unit in ("pure", "employee", "Employee"):
                try:
                    j = get_json(f"https://data.sec.gov/api/xbrl/frames/dei/EntityNumberOfEmployees/{unit}/{p}.json", headers={"User-Agent": SEC_UA})
                    rows = [[r.get("cik"), r.get("end") or r.get("instant"), r.get("val"), r.get("form") or "", r.get("entityName") or ""] for r in j.get("data") or []]
                    break
                except Exception:
                    continue
            cache[p] = rows
            time.sleep(0.15)
        for row in rows:
            cik, end, val, form = row[:4]
            end = clean_date(end)
            t = by_cik.get(int(cik or 0))
            if not t and by_name and len(row) > 4:
                from credit_name import norm
                t = by_name.get(norm(row[4]))
            if t in tickers and val and end:
                out.setdefault(t, []).append((str(end)[:10], int(val), form))
                hits += 1
    write(OUT / "_sec_frames.json", cache)
    log(f"SEC frames: {hits} points for {len(out)} companies")
    return out


# ---------------------------------------------------------------- Wikidata
def wikidata_points(tickers):
    """{T: [(date, employees)]} - P1128 statements with their P585 point in time. QIDs from the books'
    company-facts files, then a lookup by ticker (NYSE / NASDAQ listings) for every company still without
    one; POST batches of 250 at Wikidata's pace."""
    qid = {}
    wrong = []
    for t, info in tickers.items():
        b = info.get("book")
        if not b:
            continue
        try:
            j = get_json(f"{RAW}/{b}/main/data/company/{urllib.parse.quote(t)}.json", timeout=20)
            if j.get("qid"):
                ok, why = company_identity.check(info, j)       # z261: UNH's file was the University of New Hampshire
                if ok:
                    qid[j["qid"]] = t
                else:
                    wrong.append(f"{t} ({j.get('name')})")
        except Exception:
            pass
    if wrong:
        log(f"Wikidata: {len(wrong)} book profile(s) are another entity - looked up by their NYSE / NASDAQ listing instead: "
            + ", ".join(wrong[:12]) + (f" … (+{len(wrong) - 12})" if len(wrong) > 12 else ""))
    have = set(qid.values())
    missing = [t for t in tickers if t not in have]
    for i in range(0, len(missing), 250):
        vals = " ".join('"' + t.replace("-", ".") + '"' for t in missing[i:i + 250])
        q = f"""SELECT ?item ?tk WHERE {{ VALUES ?tk {{ {vals} }} VALUES ?ex {{ wd:Q13677 wd:Q82059 }}
          ?item p:P414 ?st . ?st ps:P414 ?ex ; pq:P249 ?tk . }}"""
        try:
            j = sparql(q)
            for b in (j or {}).get("results", {}).get("bindings", []):
                t = b["tk"]["value"].replace(".", "-")
                item = b["item"]["value"].rsplit("/", 1)[-1]
                if t in tickers and t not in have:
                    qid[item] = t
                    have.add(t)
        except Exception as e:
            log(f"Wikidata ticker lookup: {e}")
        time.sleep(5)
    out = {}
    q = list(qid)
    for i in range(0, len(q), 250):
        vals = " ".join(f"wd:{x}" for x in q[i:i + 250])
        query = f"""SELECT ?item ?emp ?when WHERE {{ VALUES ?item {{ {vals} }}
          ?item p:P1128 ?st . ?st ps:P1128 ?emp . OPTIONAL {{ ?st pq:P585 ?when }} }}"""
        try:
            j = sparql(query)
            for b in (j or {}).get("results", {}).get("bindings", []):
                item = b["item"]["value"].rsplit("/", 1)[-1]
                when = clean_date((b.get("when") or {}).get("value", ""))
                emp = num(b["emp"]["value"])
                if item in qid and when and emp and emp > 0:
                    out.setdefault(qid[item], []).append((when, int(emp)))
        except Exception as e:
            log(f"Wikidata batch {i // 250 + 1}: {e}")
        time.sleep(5)
    log(f"Wikidata: {sum(len(v) for v in out.values())} points for {len(out)} companies ({len(qid)} with a QID)")
    return out


# ---------------------------------------------------------------- annual reports (10-K / 20-F / 40-F)
import html as _html
import re as _re

EMP_RX = _re.compile(
    r"(?:had|have|has|employ(?:ed|s)?|employing|workforce\s+of|total\s+of|consisted\s+of|comprised\s+of)\s+"
    r"(?:a\s+(?:total\s+of\s+|workforce\s+of\s+)?)?(?:approximately|about|roughly|over|more\s+than|nearly|around|some|in\s+excess\s+of)?\s*"
    r"(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*(million|thousand)?\s+"
    r"(?:full[\s-]+time(?:[\s-]+equivalent)?\s+|total\s+|global\s+|permanent\s+|active\s+|regular\s+)?"
    r"(?:employees|associates|team\s+members|people|colleagues|workers|staff|personnel|crew\s+members)", _re.I)


def employees_in_text(txt):
    """The headcount an annual report states ("As of December 31, 2025, we had 78,865 employees",
    "approximately 2.1 million associates"). Looks in the Human Capital / Employees section first."""
    t = _re.sub(r"\s+", " ", txt)
    starts = [m.start() for m in _re.finditer(r"human\s+capital|our\s+employees|employees\s+and\s+human|^\s*employees\b", t, _re.I)]
    windows = [t[i:i + 8000] for i in starts[:4]] + [t]
    for w in windows:
        for m in EMP_RX.finditer(w):
            n = float(m.group(1).replace(",", ""))
            unit = (m.group(2) or "").lower()
            v = n * 1e6 if unit == "million" else n * 1e3 if unit == "thousand" else n
            if 50 <= v <= 5_000_000 and (unit or "," in m.group(1) or v >= 100):
                return int(round(v))
    return None


def _sec_get(url, limit=None):
    req = urllib.request.Request(url, headers={"User-Agent": SEC_UA, "Accept-Encoding": "identity"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read(limit) if limit else r.read()


def _strip(raw):
    t = raw.decode("utf-8", "replace")
    t = _re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", t)
    t = _re.sub(r"(?s)<[^>]+>", " ", t)
    return _html.unescape(t)


def tenk_points(uni, old, profile):
    """z155 - {T: [(period end, employees, form, accession)]}: each company's own annual reports. The
    filings index (data.sec.gov/submissions) lists them; each report's text is read once (the first 4 MB -
    Item 1, where Human Capital sits) and remembered by accession number. Newest reports first, companies
    with the least history first, TENK_DOCS reports a run; the most recent count must sit within 4x of the
    quote page's (a guard against grabbing the wrong number)."""
    out, seen = {}, {}
    if not SEC_UA or "@" not in SEC_UA:
        return out, seen
    try:
        cmap = json.loads(_sec_get("https://www.sec.gov/files/company_tickers.json").decode())
        cik = {str(v["ticker"]).upper().replace(".", "-"): int(v["cik_str"]) for v in cmap.values()}
    except Exception as e:
        log(f"10-K: SEC ticker map unavailable ({e}) - skipped")
        return out, seen
    def history_size(t):
        return sum(1 for p in (old.get(t) or {}).get("points") or [] if p.get("source") in ("tenk", "filing", "sec"))
    order = sorted([t for t in uni if t in cik], key=lambda t: (history_size(t), (old.get(t) or {}).get("tenkAt") or "", t))
    budget, docs, companies = TENK_DOCS, 0, 0
    for t in order:
        if budget <= 0:
            break
        done = dict((old.get(t) or {}).get("tenk") or {})
        try:
            sub = json.loads(_sec_get(f"https://data.sec.gov/submissions/CIK{cik[t]:010d}.json").decode())
        except Exception as e:
            log(f"10-K {t}: filings index unavailable ({e})")
            time.sleep(0.15)
            continue
        time.sleep(0.12)
        r = (sub.get("filings") or {}).get("recent") or {}
        rows = list(zip(r.get("form") or [], r.get("accessionNumber") or [], r.get("reportDate") or [], r.get("primaryDocument") or []))
        annual = [x for x in rows if x[0] in ("10-K", "10-K405", "20-F", "40-F", "10-KT") and x[2] and x[3]][:10]
        companies += 1
        for form, acc, rep, doc in annual:
            if acc in done or budget <= 0:
                continue
            url = f"https://www.sec.gov/Archives/edgar/data/{cik[t]}/{acc.replace('-', '')}/{doc}"
            try:
                v = employees_in_text(_strip(_sec_get(url, limit=4_000_000)))
            except Exception as e:
                v = None
            budget -= 1
            docs += 1
            time.sleep(0.12)
            prof = (profile.get(t) or 0)
            if v and prof and rep >= (date.today() - timedelta(days=800)).isoformat() and not (prof / 4 <= v <= prof * 4):
                v = None                                            # far from today's count: probably the wrong number
            done[acc] = {"date": clean_date(rep), "employees": v, "form": form}
            if v:
                out.setdefault(t, []).append((clean_date(rep), v, form, acc))
        seen[t] = done
    log(f"10-K: {docs} annual reports read for {companies} companies · {sum(len(v) for v in out.values())} headcounts found for {len(out)} companies")
    return out, seen


# ---------------------------------------------------------------- FMP through the key proxy
def fmp_points(order):
    """{T: [(date, employees, form)]} - the company's filings history, FMP_PER_RUN tickers a run (oldest
    first). Through the key proxy, so this repo holds no FMP key; skipped if the plan doesn't include it."""
    out = {}
    if not PROXY:
        log("FMP: KEY_PROXY not set - skipped")
        return out
    for n, t in enumerate(order[:FMP_PER_RUN]):
        rows = None
        for path in ("stable/historical-employee-count", "stable/employee-count"):
            url = f"https://financialmodelingprep.com/{path}?symbol={urllib.parse.quote(t)}&limit=120"
            try:
                rows = get_json(PROXY + "?u=" + urllib.parse.quote(url, safe=""), timeout=40)
                if isinstance(rows, list):
                    break
            except urllib.error.HTTPError as e:
                if e.code in (401, 402, 403) and n == 0:
                    log(f"FMP: {e.code} - employee counts are not on this FMP plan; skipped")
                    return out
            except Exception:
                pass
            rows = None
        for r in rows or []:
            dt = clean_date(r.get("periodOfReport") or r.get("filingDate"))
            v = num(r.get("employeeCount"))
            if dt and v and v > 0:
                out.setdefault(t, []).append((dt, int(v), r.get("formType") or ""))
        time.sleep(0.4)
    log(f"FMP: {sum(len(v) for v in out.values())} points for {len(out)} companies")
    return out


# ---------------------------------------------------------------- merge + metrics
# ---------------------------------------------------------------- the archive (z156)
# Every headcount we have ever read is kept, forever, in the company's file as an OBSERVATION
# {date, employees, source, form, acc, firstSeen, lastSeen}. Sources forget - Wikidata edits a value away,
# a filing index rolls off, a provider changes its plan - so the series shown in the app is rebuilt every
# run from ALL observations ever made, never from "what the sources returned today". A point can be
# replaced by a better source for the same date (a 10-K beats Wikidata) or by its own source's correction,
# but nothing is ever removed because a source stopped returning it.
def _key(p):
    return (p["source"], p["date"], int(p["employees"]))


def seed_observations(old):
    """The archive from an existing file; files written before z156 seed it from their points."""
    obs = old.get("observations")
    if obs is None:
        when = str(old.get("updatedAt") or now_iso())[:10]
        obs = [dict(p, firstSeen=when, lastSeen=when) for p in old.get("points") or []
               if p.get("source") != "profile" or p.get("fy")]          # the first run's undated quote-page points (z152)
    out = []
    for o in obs:
        cd = clean_date(o.get("date"))
        if cd and o.get("employees") and o.get("source") in PRIORITY:
            out.append(dict(o, date=cd, employees=int(o["employees"])))
    return out


def observe(obs, new_points, today):
    """Add this run's readings: a reading seen before only moves its lastSeen; a new one is appended."""
    idx = {_key(o): o for o in obs}
    for p in new_points:
        cd = clean_date(p.get("date"))
        if not cd or not p.get("employees") or p.get("source") not in PRIORITY:
            continue
        p = dict(p, date=cd, employees=int(p["employees"]))
        k = _key(p)
        if k in idx:
            idx[k]["lastSeen"] = today
        else:
            idx[k] = dict(p, firstSeen=today, lastSeen=today)
    return sorted(idx.values(), key=lambda o: (o["date"], o["source"], o.get("firstSeen", "")))


def misreads(pts):
    """z348 (SR-167, SR-125): the points that can't belong to the series - 'approximately 8,200 employees are covered by …'
    read as Deere's 2017 count (56,800 before, 74,000 after), Airbus's Wikidata counts under AAR Corp's symbol, 5 million
    people at Banco Santander Chile. They stay in the file's observations. -> [points]
      0. nobody employs more than 2.4 million (Walmart: 2.1)
      1. Wikidata's points go when they are another company's: 2 or more, typically 2.2x off two or more filings of those years
      2. the best chain through the rest: a point is worth its source (a filing 1, the newest one 2, Wikidata 0.8, today's quote
         page 3 and always kept); a step costs nothing up to 2.2x (4x under 4,000 people) plus what the years allow, then more and more.
         One wrong count needs two such steps and goes; a merger, a split or a sale needs one and stays
      3. a point under 45 % of (or over 2.2x) both its neighbours when those are within 2x of each other"""
    if len(pts) < 3:
        return []
    L = lambda x: math.log(max(x["employees"], 1))            # noqa: E731
    days = lambda x, y: abs((d(y["date"]) - d(x["date"])).days)            # noqa: E731
    gone = [p for p in pts if p["employees"] > 2_400_000]
    pts = [p for p in pts if p not in gone]
    own = [p for p in pts if p["source"] != "wikidata"]
    gaps = []
    for p in pts:
        beside = [L(o) for o in own if days(o, p) <= 1100] if p["source"] == "wikidata" else []
        if len(beside) >= 2:
            gaps.append(abs(L(p) - statistics.median(beside)))
    if len(gaps) >= 2 and statistics.median(gaps) > math.log(2.2):
        gone, pts = gone + [p for p in pts if p["source"] == "wikidata"], own
    if not pts:
        return gone

    def step(x, y):
        r, hi = abs(L(y) - L(x)), max(x["employees"], y["employees"])
        over = r - math.log(4.0 if hi < 4000 else 2.2) - 0.3 * min(days(x, y) / 365.25, 2)
        return 0.55 + 1.2 * over + 0.5 * over * over if over > 0 else 0.0
    best, back = [], []
    for i, p in enumerate(pts):
        w = {"profile": 3.0, "wikidata": 0.8}.get(p["source"], 2.0 if i == len(pts) - 1 else 1.0)
        b = max([(w, -1)] + [(best[j] + w - step(pts[j], p), j) for j in range(i)])
        best.append(b[0])
        back.append(b[1])
    i = len(pts) - 1 if pts[-1]["source"] == "profile" else max(range(len(pts)), key=lambda k: (best[k], k))
    chain = []
    while i >= 0:
        chain.insert(0, i)
        i = back[i]
    gone += [p for k, p in enumerate(pts) if k not in chain]
    kept = [pts[k] for k in chain]
    for x, p, y in zip(kept, kept[1:], kept[2:]):
        a, m, c = x["employees"], p["employees"], y["employees"]
        if p["source"] != "profile" and max(a, c) <= 2 * min(a, c) and (m < 0.45 * min(a, c) or m > 2.2 * max(a, c)):
            gone.append(p)
    return gone


def points_from(obs):
    """The series to show: per source and date the newest reading (a correction), then per 20-day cluster
    the best source, less the counts that can't be the company's (misreads)."""
    latest = {}
    for o in obs:
        k = (o["source"], o["date"])
        if k not in latest or (o.get("lastSeen", ""), o.get("firstSeen", "")) >= (latest[k].get("lastSeen", ""), latest[k].get("firstSeen", "")):
            latest[k] = o
    cand = [{k2: v for k2, v in o.items() if k2 not in ("firstSeen", "lastSeen")} for o in sorted(latest.values(), key=lambda o: (o["date"], -PRIORITY[o["source"]]))]
    pts = merge([], cand)
    out = [(p["date"], p["source"]) for p in misreads(pts)]
    if out:                                                    # a better source's misread may have hidden a good count beside it
        pts = merge([], [o for o in cand if (clean_date(o.get("date")), o.get("source")) not in out])
        gone = [(p["date"], p["source"]) for p in misreads(pts)]
        pts = [p for p in pts if (p["date"], p["source"]) not in gone]
    return pts


def merge(existing, adds):
    """Points by date; within 20 days of each other the better source wins. Points without a valid date
    (z154: a Wikidata "unknown value" crashed the run) are dropped, from new data and from old files."""
    def ok_(p):
        cd = clean_date(p.get("date"))
        if not cd or not p.get("employees") or p.get("source") not in PRIORITY:
            return None
        return dict(p, date=cd)
    existing = [q for q in (ok_(p) for p in existing) if q]
    adds = [q for q in (ok_(p) for p in adds) if q]
    pts = {p["date"]: p for p in existing}
    for p in adds:
        clash = [k for k in pts if abs((d(k) - d(p["date"])).days) <= 20]
        if clash:
            k = clash[0]
            if PRIORITY[p["source"]] > PRIORITY[pts[k]["source"]] or (PRIORITY[p["source"]] == PRIORITY[pts[k]["source"]] and p["date"] >= k):
                del pts[k]
                pts[p["date"]] = p
        else:
            pts[p["date"]] = p
    return sorted(pts.values(), key=lambda p: p["date"])


def near(points, target, tol):
    best = None
    for p in points:
        gap = abs((d(p["date"]) - target).days)
        if gap <= tol and (best is None or gap < best[0]):
            best = (gap, p)
    return best[1] if best else None


SAME_PERIOD = 10                     # days: the books date a period at its month's end, the company at its own last Saturday


def ttm_revenue(fin, at, filed=None):
    """Trailing-12-month revenue at a date. z359 (SR-225): the period that ends WITH the count comes first, within ten days
    either way - the fiscal year, its four quarters, then the filing's own twelve months. Only then the four quarters before
    it (latest within 100 days), or a fiscal year within 100 days. Apple's count is of Sep 26, 2026 and the book's year of
    Sep 30, so its revenue read a quarter short (466.8 billion to June, 478.8 to September); Disney's September quarter
    isn't in the book yet, but its 10-K is."""
    fin = fin or {}
    rows = lambda k: sorted([x for x in fin.get(k) or [] if d(x.get("date")) and num(x.get("revenue")) is not None], key=lambda x: x["date"])      # noqa: E731
    gap = lambda x: abs((d(x["date"]) - at).days)                                                                                              # noqa: E731
    years, q = rows("income"), [x for x in rows("incomeQuarterly") if (d(x["date"]) - at).days <= SAME_PERIOD]
    own = [x for x in years if gap(x) <= SAME_PERIOD]
    if own:
        return num(min(own, key=gap)["revenue"])
    last4 = q[-4:] if len(q) >= 4 and (d(q[-1]["date"]) - d(q[-4]["date"])).days <= 300 else None
    if last4 and gap(last4[-1]) > SAME_PERIOD and filed and abs((d(filed[0]) - at).days) <= SAME_PERIOD:
        return filed[1]
    if last4 and gap(last4[-1]) <= 100:
        return sum(num(x["revenue"]) for x in last4)
    if filed and abs((d(filed[0]) - at).days) <= SAME_PERIOD:
        return filed[1]
    near_ = [x for x in years if gap(x) <= 100]
    return num(min(near_, key=gap)["revenue"]) if near_ else None


def filed_revenue(rec, currency="USD"):
    """(period end, revenue) from data/derived/fundamentals.json: in dollars, current, and Yahoo's own figure agrees with it."""
    rec = rec or {}
    if str(currency or "USD").upper() != "USD" or (rec.get("use") or {}).get("rev") != "sec" or set(rec.get("q") or []) & {"fx", "stale"}:
        return None
    y, rev, end = (rec.get("y") or {}).get("rev") or [], num((rec.get("t") or {}).get("rev")), (rec.get("te") or {}).get("rev") or rec.get("end")
    return (end, rev) if rev and d(end) and len(y) > 2 and y[2] in ("agree", "near") else None


def metrics(points, fin, info, filed=None):
    if not points:
        return {}
    last = points[-1]
    ld = d(last["date"])
    ya = near(points[:-1], ld - timedelta(days=365), 75)
    qa = near(points[:-1], ld - timedelta(days=91), 30)
    peak = max(points, key=lambda p: p["employees"])
    recent = [p for p in points if (ld - d(p["date"])).days <= 400]
    rpe = []
    for p in points[-24:]:
        r = ttm_revenue(fin, d(p["date"]), filed)
        if r and p["employees"]:
            rpe.append({"date": p["date"], "revenue": round(r), "employees": p["employees"], "rpe": round(r / p["employees"])})
    cur = None
    if info.get("revenue") and last["employees"]:
        cur = {"revenue": info["revenue"], "employees": last["employees"], "rpe": round(info["revenue"] / last["employees"]), "basis": "TTM revenue on the quote page ÷ latest headcount"}
    return {"latest": last, "yoyPct": round((last["employees"] / ya["employees"] - 1) * 100, 2) if ya else None, "yoyFrom": ya["date"] if ya else None,
            "qoqPct": round((last["employees"] / qa["employees"] - 1) * 100, 2) if qa else None,
            "peak": {"date": peak["date"], "employees": peak["employees"]},
            "fromPeakPct": round((last["employees"] / peak["employees"] - 1) * 100, 2),
            "cadence": "quarterly" if len(recent) >= 3 else "annual", "revenuePerEmployee": rpe, "rpeNow": cur,
            "currency": (fin or {}).get("currency") or info.get("currency") or "USD"}


def breadth(docs, uni):
    """Who is cutting vs growing (latest vs ~a year earlier), by sector, and the same by calendar year."""
    def summarize(rows):
        if not rows:
            return None
        cut = [r for r in rows if r[1] <= -2]
        grow = [r for r in rows if r[1] >= 2]
        tot0 = sum(r[2] for r in rows)
        tot1 = sum(r[3] for r in rows)
        return {"companies": len(rows), "pctCutting": round(len(cut) / len(rows) * 100, 1), "pctGrowing": round(len(grow) / len(rows) * 100, 1),
                "medianYoY": round(statistics.median(r[1] for r in rows), 2), "aggregateYoY": round((tot1 / tot0 - 1) * 100, 2) if tot0 else None,
                "employees": tot1}
    today = date.today()
    now_rows = []
    for t, doc in docs.items():
        m = doc.get("metrics") or {}
        if m.get("yoyPct") is None or (today - d(m["latest"]["date"])).days > 460:
            continue
        ya = near(doc["points"][:-1], d(m["latest"]["date"]) - timedelta(days=365), 75)
        # z331 (Opus; Collin 12-29 0841 ET 'the chart for biggest cuts and hires is not specifying the timeline'): each row
        # keeps its own two dates - the latest count and the one about a year before it is compared with
        now_rows.append((t, m["yoyPct"], ya["employees"], m["latest"]["employees"], (uni.get(t) or {}).get("sector") or "Other",
                         str(m["latest"]["date"])[:10], str(ya["date"])[:10]))
    outliers = [r for r in now_rows if abs(r[1]) > 60]
    now_rows = [r for r in now_rows if abs(r[1]) <= 60]          # z155: |YoY| > 60 % = a merger or a source mismatch, not hiring
    sectors = {}
    for s in sorted({r[4] for r in now_rows}):
        sectors[s] = summarize([r for r in now_rows if r[4] == s])
    years = []
    for y in range(2014, today.year + 1):
        rows = []
        for t, doc in docs.items():
            a = near(doc["points"], date(y - 1, 12, 31), 75)
            b = near(doc["points"], date(y, 12, 31), 75)
            if a and b and a["date"] != b["date"] and a["employees"] and abs(b["employees"] / a["employees"] - 1) <= 0.6:
                rows.append((t, (b["employees"] / a["employees"] - 1) * 100, a["employees"], b["employees"], ""))
        s = summarize(rows)
        if s and s["companies"] >= 20:
            years.append(dict(s, year=y))
    big = [r for r in now_rows if r[3] >= 1000]
    return {"asOf": now_iso(), "now": summarize(now_rows), "sectors": sectors, "byYear": years,
            "excluded": [{"ticker": r[0], "yoyPct": round(r[1], 1), "employees": r[3], "before": r[2], "asOf": r[5], "from": r[6]} for r in sorted(outliers, key=lambda r: -abs(r[1]))],
            "cutting": [{"ticker": r[0], "yoyPct": round(r[1], 1), "employees": r[3], "before": r[2], "asOf": r[5], "from": r[6]} for r in sorted(big, key=lambda r: r[1])[:15]],
            "growing": [{"ticker": r[0], "yoyPct": round(r[1], 1), "employees": r[3], "before": r[2], "asOf": r[5], "from": r[6]} for r in sorted(big, key=lambda r: -r[1])[:15]],
            "note": "cutting ≤ −2 % YoY, growing ≥ +2 %; latest headcount within 15 months vs the point nearest a year earlier (±75 days); moves beyond ±60 % (mergers, source mismatches) left out"}


def latest_fy_end(fin):
    """The fiscal-year end of the company's latest annual report (the books' income statements)."""
    ds = [d(x.get("date")) for x in (fin or {}).get("income") or [] if d(x.get("date"))]
    return max(ds) if ds else None


def main():
    uni = universe()
    log(f"{len(uni)} companies")
    tick = set(uni)
    fins = {}
    for t, info in uni.items():
        if info.get("book"):
            try:
                fins[t] = get_json(f"{RAW}/{info['book']}/main/data/financials/{urllib.parse.quote(t)}.json", timeout=30)
            except Exception:
                pass
    log(f"financials for {len(fins)} companies")
    old = {t: (read(OUT / f"{t}.json") or {}) for t in tick}
    adds = {t: [] for t in tick}
    for t, rows in sec_points(uni).items():
        adds[t] += [{"date": dt, "employees": v, "source": "sec", "form": f} for dt, v, f in rows]
    for t, rows in wikidata_points(uni).items():
        adds[t] += [{"date": dt, "employees": v, "source": "wikidata"} for dt, v in rows]
    tk_pts, tk_seen = tenk_points(uni, old, {t: info.get("employees") for t, info in uni.items()})
    for t, rows in tk_pts.items():
        adds[t] += [{"date": dt, "employees": v, "source": "tenk", "form": f, "acc": a} for dt, v, f, a in rows if dt]
    order = sorted(tick, key=lambda t: (old[t].get("fmpAt") or "", t))
    fmp = fmp_points(order)
    for t, rows in fmp.items():
        adds[t] += [{"date": dt, "employees": v, "source": "filing", "form": f} for dt, v, f in rows]
    today = date.today()
    for t, info in uni.items():
        e = info.get("employees")
        if not (e and e > 0):
            continue
        e = int(e)
        # z152: the quote page's count is the latest ANNUAL report's - date it at that fiscal-year end (from the
        # books' income statements) so it lines up with the reported history; today only when unknown
        fy = latest_fy_end(fins.get(t))
        at = fy if (fy and (today - fy).days <= 550) else today
        known = points_from(observe(seed_observations(old[t]), adds[t], today.isoformat()))
        reported = [p for p in known if p["source"] != "profile"]
        if reported and reported[-1]["employees"] == e:
            continue                                         # the quote page repeats the latest report - nothing new
        adds[t].append({"date": at.isoformat(), "employees": e, "source": "profile", "fy": at != today})
    filed = (read(OUT.parent / "derived" / "fundamentals.json") or {}).get("tickers") or {}                # z359
    docs = {}
    for t, info in uni.items():
        # z152: undated quote-page points from the first run are dropped - the dated one above replaces them
        obs = observe(seed_observations(old[t]), adds[t], date.today().isoformat())     # z156: the archive only grows
        pts = points_from(obs)
        if not pts:
            continue
        doc = {"ticker": t, "name": info.get("name"), "sector": info.get("sector"), "points": pts, "observations": obs, "updatedAt": now_iso(),
               "fmpAt": now_iso() if t in fmp else old[t].get("fmpAt"),
               "tenk": tk_seen.get(t, old[t].get("tenk") or {}), "tenkAt": now_iso() if t in tk_seen else old[t].get("tenkAt")}
        left = misreads(merge([], [{k: v for k, v in o.items() if k not in ("firstSeen", "lastSeen")} for o in obs]))
        if left:                                             # z348: what was left out of the series, for the page to say
            doc["leftOut"] = [{"date": p["date"], "employees": p["employees"], "source": p["source"]} for p in left]
        doc["metrics"] = metrics(pts, fins.get(t), info, filed_revenue(filed.get(t), (fins.get(t) or {}).get("currency") or info.get("currency")))
        write(OUT / f"{t}.json", doc)
        docs[t] = doc
    index = {t: {"employees": doc["metrics"]["latest"]["employees"], "date": doc["metrics"]["latest"]["date"],
                 "yoyPct": doc["metrics"].get("yoyPct"), "fromPeakPct": doc["metrics"].get("fromPeakPct"),
                 "cadence": doc["metrics"].get("cadence"), "rpe": (doc["metrics"].get("rpeNow") or {}).get("rpe"), "points": len(doc["points"])}
             for t, doc in docs.items() if doc.get("metrics")}
    write(OUT / "index.json", {"asOf": now_iso(), "tickers": index})
    s_ = breadth(docs, uni)
    write(OUT / "summary.json", s_)
    n = s_.get("now") or {}
    multi = sum(1 for doc in docs.values() if len(doc["points"]) > 1)
    kept = sorted(p.stem for p in OUT.glob("*.json") if not p.stem.startswith("_") and p.stem not in ("index", "summary") and p.stem not in docs)
    if kept:
        log(f"{len(kept)} companies no longer in the universe keep their files and history (not rewritten, never deleted)")
    log(f"{len(docs)} companies with headcount ({multi} with a history) · now: {n.get('pctCutting')} % cutting, {n.get('pctGrowing')} % growing, "
        f"aggregate {n.get('aggregateYoY')} % YoY over {n.get('companies')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
