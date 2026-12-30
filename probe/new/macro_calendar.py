#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   pipeline/macro_calendar.py
#
#  z315 - THE YEAR AHEAD, FROM THE AGENCIES' OWN SCHEDULES (off-day inspection 12-26, STATUS §1r entry 110: the site had
#  no 2027 Fed dates, no market holidays and no calendar of the inflation and jobs reports).
#    -> data/macro/calendar.json { schema, country, fed: { meetings, projections }, holidays, earlyCloses, releases, sources }
#  Starts from config/macro_calendar.json (read by hand from each agency, with the date it was read) and re-reads what
#  a machine can:
#    * the Fed's meeting calendar (federalreserve.gov fomccalendars.htm): two-day dates, which meetings carry the
#      projections (*), a strategy meeting with no decision, the first meeting of the year after;
#    * the newest Summary of Economic Projections (fomcprojtabl<date>.htm): medians, central tendency, range, the
#      previous medians and the dots. These are the officials' own projections, NOT market odds;
#    * the BEA's release dates (apps.bea.gov release_dates.json): GDP, and income / spending / PCE prices.
#  BLS answers GitHub's runners with 403, and the NYSE publishes its holidays years ahead: both stay as read by hand
#  (tests hold the holidays to pipeline/ontime.py's own NYSE rules).
#  A source that can't be read, or reads as something else, keeps the last good values and says so (sources.<x>.ok =
#  false, .error): a date never disappears because a page was down. Every entry carries its country ("US" - §1r 14).
#  Runs in .github/workflows/calendar.yml (daily, and weekday afternoons). Rewritten when a date or a number changed, or once a day for
#  the "checked" stamps.   Env: MACROCAL_OFFLINE=1 (no fetch) · MACROCAL_NOW=ISO (tests)
# ============================================================
import copy
import html
import json
import os
import re
import sys
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config" / "macro_calendar.json"
OUT = ROOT / "data" / "macro" / "calendar.json"
SCHEMA = "valuatio-macro-calendar/v1"
ET = ZoneInfo("America/New_York")
FED = "https://www.federalreserve.gov/monetarypolicy/"
FOMC_URL = FED + "fomccalendars.htm"
BEA_URL = "https://apps.bea.gov/API/signup/release_dates.json"
# z332 (Opus): the target range after each decision - FRED's copy of the Fed's upper and lower limits (daily, no key)
FRED_RANGE = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}&cosd=2024-01-01"
BEA_KINDS = {"gdp": "Gross Domestic Product", "pce": "Personal Income and Outlays"}
UA = {"User-Agent": "Mozilla/5.0 (valuatio macro calendar)", "Accept": "text/html,application/json,*/*"}
MONTHS = {m: i + 1 for i, m in enumerate(("January", "February", "March", "April", "May", "June", "July", "August",
                                          "September", "October", "November", "December"))}
ROWS = {"change in real gdp": "gdp", "unemployment rate": "unemployment", "pce inflation": "pce",
        "core pce inflation": "corePce", "federal funds rate": "fedFunds"}
RESTAMP_DAYS = 1       # z348: was 7 - a page read every day said "checked" up to a week ago


def log(*a):
    print("[calendar]", *a, flush=True)


def now_utc():
    v = os.environ.get("MACROCAL_NOW")
    return datetime.fromisoformat(v.replace("Z", "+00:00")) if v else datetime.now(timezone.utc)


def fetch(url, timeout=40):
    if os.environ.get("MACROCAL_OFFLINE") == "1":
        raise OSError("offline")
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def _read(p):
    try:
        return json.loads(Path(p).read_text())
    except Exception:                                 # noqa: BLE001 - missing or unreadable: the caller has a fallback
        return None


def _text(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<sup.*?</sup>|<[^>]+>", " ", s, flags=re.S))).strip()


# ---------------------------------------------------------------------------------------------------- the Fed ---
def _two_days(year, month, days):
    """'26-27' in a month, 'Apr/May' + '30-1' across two -> (first, second) dates."""
    names = [x for x in re.split(r"[/\s]+", month) if x]
    nums = [int(x) for x in re.findall(r"\d+", days)]
    mon = [next((i for m, i in MONTHS.items() if m.lower().startswith(n.lower()[:3])), None) for n in names]
    if not nums or None in mon or not mon:
        return None
    a, b = date(year, mon[0], nums[0]), date(year, mon[-1], nums[-1])
    return (a, b) if timedelta(0) <= b - a <= timedelta(days=3) else None


def parse_fomc(page):
    """{year: [{start, date, sep, decision?, note?}]} from the calendar page; unscheduled votes and calls are skipped."""
    out = {}
    heads = [(m.start(), int(m.group(1))) for m in re.finditer(r"(\d{4}) FOMC Meetings", page)]
    for k, (pos, year) in enumerate(heads):
        chunk = page[pos:heads[k + 1][0] if k + 1 < len(heads) else len(page)]
        rows = re.split(r'(?=<div class="[^"]*\bfomc-meeting"[^>]*>)', chunk)[1:]
        got = []
        for r in rows:
            mo = re.search(r"fomc-meeting__month[^>]*>(.*?)</div>", r, flags=re.S)
            da = re.search(r"fomc-meeting__date[^>]*>(.*?)</div>", r, flags=re.S)
            if not mo or not da:
                continue
            days = _text(da.group(1))
            if not re.fullmatch(r"\d{1,2}\s*[-–]\s*\d{1,2}\*?", days):      # '22 (notation vote)', '(unscheduled)'
                continue
            two = _two_days(year, _text(mo.group(1)), days)
            if not two:
                continue
            x = {"start": two[0].isoformat(), "date": two[1].isoformat(), "sep": days.endswith("*")}
            note = re.search(r"<p>\s*([^<]*Strategy[^<]*)</p>", r)
            if note:
                x.update(decision=False, note=_text(note.group(1)))
            got.append(x)
        if got:
            out[year] = sorted(got, key=lambda m: m["date"])
    m = re.search(r"two-day meeting is scheduled for ([A-Z][a-z]+) (\d{1,2}\s*[-–]\s*\d{1,2}), (\d{4})", page)
    if m and int(m.group(3)) not in out:
        two = _two_days(int(m.group(3)), m.group(1), m.group(2))
        if two:
            out[int(m.group(3))] = [{"start": two[0].isoformat(), "date": two[1].isoformat(), "sep": False}]
    return out


def page_updated(page):
    m = re.search(r"Last Update:\s*([A-Z][a-z]+) (\d{1,2}), (\d{4})", _text(page[page.find("lastUpdate"):][:600]) if "lastUpdate" in page else "")
    return date(int(m.group(3)), MONTHS[m.group(1)], int(m.group(2))).isoformat() if m and m.group(1) in MONTHS else None


def merge_meetings(have, page_years, today):
    """The page's meetings for this year on; a year the page shows short (< 8, and not the 'next January' note) keeps what
    we have. Years only we have stay."""
    by = {}
    for m in have:
        by.setdefault(int(m["date"][:4]), []).append(m)
    for y, ms in page_years.items():
        if y < today.year:
            continue
        if len(ms) >= 8 or len(ms) >= len(by.get(y, [])):
            by[y] = ms
    return [m for y in sorted(by) if y >= today.year for m in by[y]]


def _cells(table):
    return [[_text(c) for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", r, flags=re.S)]
            for r in re.findall(r"<tr.*?</tr>", table, flags=re.S)]


def _f(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def _span(s):
    p = [_f(x) for x in re.split(r"\s*[–-]\s*", s or "") if x]
    return (p[0], p[-1]) if p and None not in p else (None, None)


def parse_sep(page, meeting):
    """The projections page -> {meeting, years, rows{gdp, unemployment, pce, corePce, fedFunds}, dots, participants}."""
    tables = [_cells(t) for t in re.findall(r"<table.*?</table>", page, flags=re.S)]
    main = next((t for t in tables if t and t[0] and t[0][0] == "Variable"), None)
    dots = next((t for t in tables if t and t[0] and t[0][0].startswith("Midpoint of target range")), None)
    if not main or not dots:
        raise ValueError("the projection tables are not where they were")
    head = main[1]
    n = len(head) // 3
    if n < 4 or head[:n] != head[n:2 * n]:
        raise ValueError(f"unexpected columns {head}")
    years = ["longer" if h.lower().startswith("longer") else h for h in head[:n]]
    rows, cur = {}, None
    for r in main[2:]:
        name = re.sub(r"[\d\s]+$", "", r[0]).strip().lower() if r else ""
        if name in ROWS and len(r) == 3 * n + 1:
            cur = ROWS[name]
            v = r[1:]
            ct, rg = [_span(x) for x in v[n:2 * n]], [_span(x) for x in v[2 * n:]]
            rows[cur] = {"median": [_f(x) for x in v[:n]], "ctLow": [a for a, _ in ct], "ctHigh": [b for _, b in ct],
                         "low": [a for a, _ in rg], "high": [b for _, b in rg]}
        elif name.endswith("projection") and cur and len(r) == 3 * n + 1:
            rows[cur]["prevMedian"] = [_f(x) for x in r[1:1 + n]]
            cur = None
    if set(rows) != set(ROWS.values()):
        raise ValueError(f"rows missing: {set(ROWS.values()) - set(rows)}")
    dy = ["longer" if h.lower().startswith("longer") else h for h in dots[0][1:]]
    d = {y: [] for y in dy}
    for r in dots[1:]:
        lvl = _f(r[0])
        for y, c in zip(dy, r[1:]):
            if lvl is not None and _f(c):
                d[y].append([lvl, int(float(c))])
    first = years[0]
    return {"meeting": meeting, "participants": sum(c for _, c in d.get(first, [])) or None, "years": years, "rows": rows, "dots": d}


def newest_sep(page, today):
    ds = sorted({m for m in re.findall(r"fomcprojtabl(\d{8})\.htm", page) if m <= today.strftime("%Y%m%d")})
    return ds[-1] if ds else None


# ---------------------------------------------------------------------------------------------------- the BEA ---
def bea_dates(doc, kind):
    """The kind's release dates, Eastern: [(date, 'HH:MM')]."""
    out = []
    for s in (doc.get(BEA_KINDS[kind]) or {}).get("release_dates") or []:
        t = datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(ET)
        out.append((t.date().isoformat(), t.strftime("%H:%M")))
    return sorted(set(out))


def apply_bea(releases, doc, today):
    """Move a release we list when the BEA lists the same year's releases on other days - matched in order, only when the
    year has as many as we hold (else the hand-read list stands: an order match on a different count would mislabel)."""
    out, moved, short = [dict(r) for r in releases], [], []
    for kind in BEA_KINDS:
        for year in sorted({r["date"][:4] for r in out if r["kind"] == kind}):
            ours = sorted((r for r in out if r["kind"] == kind and r["date"][:4] == year), key=lambda r: r["date"])
            theirs = [x for x in bea_dates(doc, kind) if x[0][:4] == year]
            if {(r["date"], r["time"]) for r in ours} <= set(theirs):
                continue                                  # z348: every date we list is the BEA's own (a part of the year is fine)
            if len(theirs) != len(ours):
                short.append(f"{kind} {year}: {len(theirs)} dates, {len(ours)} listed")
                continue
            for r, (d, t) in zip(ours, theirs):
                if (r["date"], r["time"]) != (d, t):
                    moved.append(f"{kind} {r['period']}: {r['date']} -> {d}")
                    r["date"], r["time"] = d, t
    return sorted(out, key=lambda r: (r["date"], r["time"], r["kind"])), moved, short


# ------------------------------------------------------------------------------------------------------- build ---
def _source(src, stamp, ok, error=None, **kw):
    src.update(kw)
    src["ok"], src["checkedAt"] = ok, stamp
    if error:
        src["error"] = str(error)[:160]
    else:
        src.pop("error", None)
        src["readAt"] = stamp[:10]


def newer(a, b):
    """The projections of the later meeting (the file's own copy survives a config that lags it, and the reverse)."""
    return a if (a or {}).get("meeting", "") >= (b or {}).get("meeting", "") else b


def parse_fred_csv(text):
    """FRED's graph CSV (a date column, then the series) -> {date: value}; '.' (no value) is skipped."""
    out = {}
    for line in str(text or "").splitlines()[1:]:
        parts = line.strip().split(",")
        if len(parts) < 2 or not re.match(r"\d{4}-\d{2}-\d{2}$", parts[0]):
            continue
        try:
            out[parts[0]] = float(parts[1])
        except ValueError:
            continue
    return out


def decision_outcomes(meetings, upper, lower, today):
    """z332 (Opus; Collin 12-29 0841 ET 'with something like the Fed rate decision can you please show what the outcome
    was?'): each past decision's result - the target range in force after the decision (it takes effect the next day)
    against the one on the decision's day: {"move": "cut" | "hold" | "hike", "bp", "lower", "upper"}. A meeting with no
    decision, one still to come, or one the series don't reach yet gets none."""
    days = sorted(set(upper) & set(lower))
    def on_or_before(d):
        best = None
        for x in days:
            if x <= d:
                best = x
            else:
                break
        return best
    for m in meetings:
        m.pop("outcome", None)
        d = m.get("date")
        if not d or m.get("decision") is False or d >= today.isoformat():
            continue
        before = on_or_before(d)
        after = next((x for x in days if x > d), None)
        if not before or not after or (date.fromisoformat(after) - date.fromisoformat(d)).days > 7:
            continue
        bp = int(round((upper[after] - upper[before]) * 100))
        m["outcome"] = {"move": "cut" if bp < 0 else "hike" if bp > 0 else "hold", "bp": bp, "lower": lower[after], "upper": upper[after]}
    return meetings


def build(get=fetch, config=None, prev=None, now=None):
    now = now or now_utc()
    today, stamp = now.astimezone(ET).date(), now.strftime("%Y-%m-%dT%H:%M:%SZ")
    base = copy.deepcopy(config if config is not None else _read(CONFIG))
    if not base:
        raise SystemExit("config/macro_calendar.json is missing or not JSON")
    prev = prev or {}
    doc = {"schema": SCHEMA, "builtAt": stamp, "country": base["country"], "fed": base["fed"], "holidays": base["holidays"],
           "earlyCloses": base["earlyCloses"], "releases": base["releases"], "sources": base["sources"]}
    pf = prev.get("fed") or {}
    if pf.get("projections"):
        doc["fed"]["projections"] = newer(pf["projections"], doc["fed"]["projections"])
    src, notes = doc["sources"], []
    for k, s in src.items():                            # a source's last good reading outlives a failed one
        old = (prev.get("sources") or {}).get(k) or {}
        if old.get("readAt", "") > s.get("readAt", ""):
            s.update({x: old[x] for x in ("readAt", "updated", "url") if x in old})
    # the Fed: meetings, then the newest projections
    try:
        page = get(FOMC_URL)
        got = parse_fomc(page)
        if not any(len(v) >= 8 for y, v in got.items() if y >= today.year):
            raise ValueError("no full year of meetings on the page")
        merged = merge_meetings(doc["fed"]["meetings"], got, today)
        had = {m["date"] for m in doc["fed"]["meetings"]}
        years = {d[:4] for d in had}
        if had - {m["date"] for m in merged} - {d for d in had if int(d[:4]) < today.year} or {m["date"] for m in merged if m["date"][:4] in years} - had:
            notes.append("Fed meetings changed")
        doc["fed"]["meetings"] = merged
        _source(src["fomc"], stamp, True, **({"updated": page_updated(page)} if page_updated(page) else {}))
        day = newest_sep(page, today)
        if day:
            iso = f"{day[:4]}-{day[4:6]}-{day[6:]}"
            url = f"{FED}fomcprojtabl{day}.htm"
            try:
                p = parse_sep(get(url), iso)
                old = doc["fed"]["projections"]
                p["prevMeeting"] = old["meeting"] if old["meeting"] < iso else old.get("prevMeeting")
                p["released"], p["url"] = f"{iso}T14:00:00{datetime(int(day[:4]), int(day[4:6]), int(day[6:]), 14, tzinfo=ET).strftime('%z')[:3]}:00", url
                if old["meeting"] != iso:
                    notes.append(f"new projections: {iso}")
                doc["fed"]["projections"] = p
                _source(src["sep"], stamp, True, url=url, published=iso)
            except Exception as e:                      # noqa: BLE001 - the last good projections stay
                _source(src["sep"], stamp, False, e)
    except Exception as e:                              # noqa: BLE001
        pm = [m for m in (pf.get("meetings") or [])]
        if pm and (prev.get("sources") or {}).get("fomc", {}).get("readAt", "") >= src["fomc"]["readAt"]:
            doc["fed"]["meetings"] = pm
        _source(src["fomc"], stamp, False, e)
        _source(src["sep"], stamp, False, "not looked for: the calendar page could not be read")
    # z332: what each past decision did to the target range (FRED); a failed read keeps the last run's outcomes
    try:
        up = parse_fred_csv(get(FRED_RANGE.format(sid="DFEDTARU")))
        lo = parse_fred_csv(get(FRED_RANGE.format(sid="DFEDTARL")))
        if len(up) < 30 or len(lo) < 30:
            raise ValueError("the target range series came back short")
        decision_outcomes(doc["fed"]["meetings"], up, lo, today)
        src.setdefault("fedRange", {"name": "FRED - the Fed's target range (DFEDTARU / DFEDTARL)", "url": "https://fred.stlouisfed.org/series/DFEDTARU"})
        _source(src["fedRange"], stamp, True, last=max(up))
    except Exception as e:                              # noqa: BLE001
        had = {m["date"]: m.get("outcome") for m in (pf.get("meetings") or []) if m.get("outcome")}
        for m in doc["fed"]["meetings"]:
            if m["date"] in had and "outcome" not in m:
                m["outcome"] = had[m["date"]]
        src.setdefault("fedRange", {"name": "FRED - the Fed's target range (DFEDTARU / DFEDTARL)", "url": "https://fred.stlouisfed.org/series/DFEDTARU"})
        _source(src["fedRange"], stamp, False, e)
    # the BEA: moved releases
    try:
        rel, moved, short = apply_bea(doc["releases"], json.loads(get(BEA_URL)), today)
        doc["releases"] = rel
        notes += [f"BEA moved {m}" for m in moved]
        _source(src["bea"], stamp, not short, "; ".join(short) if short else None)
    except Exception as e:                              # noqa: BLE001
        if prev.get("releases") and (prev.get("sources") or {}).get("bea", {}).get("readAt", "") >= src["bea"]["readAt"]:
            pb = [r for r in prev["releases"] if r.get("agency") == "BEA"]
            doc["releases"] = sorted([r for r in doc["releases"] if r["agency"] != "BEA"] + pb, key=lambda r: (r["date"], r["time"], r["kind"]))
        _source(src["bea"], stamp, False, e)
    for k in ("bls", "nyse"):
        src[k]["byHand"] = True                         # no machine reading: the date a person read it
    doc["notes"] = notes
    return doc


def _content(doc):
    d = copy.deepcopy(doc or {})
    for k in ("builtAt", "notes"):
        d.pop(k, None)
    for s in (d.get("sources") or {}).values():
        s.pop("checkedAt", None)
        s.pop("readAt", None)
    return json.dumps(d, sort_keys=True, ensure_ascii=False)


def due(doc, prev, now):
    """Write? A date, a number or a source's state changed - or the stamps are a day old."""
    if not prev or _content(doc) != _content(prev):
        return True
    try:
        return now - datetime.fromisoformat(prev["builtAt"].replace("Z", "+00:00")) >= timedelta(days=RESTAMP_DAYS)
    except (KeyError, ValueError):
        return True


def main():
    now, prev = now_utc(), _read(OUT)
    doc = build(prev=prev, now=now)
    wrote = due(doc, prev, now)
    if wrote:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        tmp = OUT.with_suffix(".tmp")
        tmp.write_text(json.dumps(doc, separators=(",", ":"), ensure_ascii=False))
        tmp.replace(OUT)
    for k, s in doc["sources"].items():
        log(f"{k}: " + ("read by hand " + s["readAt"] if s.get("byHand") else "ok" if s.get("ok") else f"NOT READ ({s.get('error')}) - last good {s['readAt']}"))
        if s.get("ok") is False:
            log(f"::warning::macro calendar: {k} could not be read - the last good dates stay")
    ms = doc["fed"]["meetings"]
    log(f"{len(ms)} Fed meetings to {ms[-1]['date']} · projections of {doc['fed']['projections']['meeting']} · {len(doc['releases'])} releases"
        + (" · " + " · ".join(doc["notes"]) if doc["notes"] else "") + f" · {'written' if wrote else 'unchanged'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
