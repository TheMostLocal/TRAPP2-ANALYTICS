#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   pipeline/treasury_curve.py
#
#  z319 (Claude Duet, SR-103 (b), Collin 12-26 "Fix those four") - THE YIELD CURVE FROM ITS PUBLISHER.
#
#  Why: every yield curve in the app came from FRED's copies of the Federal Reserve's H.15 release (DGS1MO ... DGS30, saved by
#  the macro jobs). H.15 carries a day's yields the next business day, and it skips the days the Board is shut: on Saturday
#  12-26 FRED still ended at Dec 22 (updated Dec 23, next release Dec 28), while the Treasury had posted Dec 23 and Dec 24 on
#  those afternoons. No job had failed; the source was late. H.15's constant-maturity yields ARE the Treasury's, so reading
#  the Treasury first changes no value, only how soon it's there. FRED also has no 2-month series, so the app drew the point
#  halfway between 1 and 3 months (4.39 % on Dec 22; the Treasury's own figure was 4.45 %).
#
#  Source: Daily Treasury Par Yield Curve Rates, home.treasury.gov - its XML feed, no key. Posted ~3:45 PM ET each trading day.
#  Tenors 1, 1.5, 2, 3, 4, 6 months and 1, 2, 3, 5, 7, 10, 20, 30 years; par yields, bond-equivalent, percent.
#
#  Writes data/macro/treasury_curve.json (only when a value changed):
#    {"id", "build", "label", "publisher", "source", "fetchedAt", "latest": "YYYY-MM-DD", "tenors": ["1mo", ...],
#     "rows": [["YYYY-MM-DD", 4.35, null, ...], ...]   oldest first, from January of last year; null = not published
#     "revised": [{"date", "tenor", "was", "now"}]     the Treasury changed a day already on file (kept: the last 50)
#     "check": {"with", "through", "points", "off": [...]}   against the FRED copies in TRAPP2's data/macro, same days}
#  The file never loses a day: a failed or short download keeps what is there. A run reads this month and last month; the
#  first run (or a file with a hole at the start) reads both years.
#  Readers: the app's Bonds tab, Data > Yield curve and the Regime tab's curve card (app.js loadTreasuryCurve).
#    python pipeline/treasury_curve.py
# ============================================================
import json
import os
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

BUILD = "z319"
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "macro" / "treasury_curve.json"
FEED = os.environ.get("TREASURY_FEED_URL") or "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml"
PAGE = "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?type=daily_treasury_yield_curve"
FRED_COPY = "https://raw.githubusercontent.com/TheMostLocal/TRAPP2/main/data/macro/{sid}.json"
UA = "TRAPP2-ANALYTICS treasury-curve (github.com/TheMostLocal)"
EASTERN = ZoneInfo("America/New_York")

# feed field -> the app's tenor key (app.js YC_TENORS) and FRED's series for the check
FIELDS = [("BC_1MONTH", "1mo", "DGS1MO"), ("BC_1_5MONTH", "1.5mo", None), ("BC_2MONTH", "2mo", None), ("BC_3MONTH", "3mo", "DGS3MO"),
          ("BC_4MONTH", "4mo", None), ("BC_6MONTH", "6mo", "DGS6MO"), ("BC_1YEAR", "1yr", "DGS1"), ("BC_2YEAR", "2yr", "DGS2"),
          ("BC_3YEAR", "3yr", "DGS3"), ("BC_5YEAR", "5yr", "DGS5"), ("BC_7YEAR", "7yr", "DGS7"), ("BC_10YEAR", "10yr", "DGS10"),
          ("BC_20YEAR", "20yr", "DGS20"), ("BC_30YEAR", "30yr", "DGS30")]
TENORS = [t for _, t, _ in FIELDS]
MIN_TENORS = 8                    # a day with fewer isn't a curve
LOW, HIGH = 0.0, 25.0             # the Treasury floors its par yields at zero
CHECK_IDS = ("DGS3MO", "DGS2", "DGS10", "DGS30")
CHECK_DAYS = 60
CHECK_TOL = 0.005                 # both print two decimals: any difference is a real one
KEEP_REVISED = 50


def log(msg):
    print(msg, flush=True)


def _get(url, timeout=45, tries=3):
    last = None
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/xml,text/xml,*/*"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (400, 404):
                break
        except Exception as e:                       # network hiccup
            last = e
        time.sleep(2.0 * (k + 1))
    raise RuntimeError(f"{type(last).__name__}: {str(last)[:160]}")


# ------------------------------------------------------------------------------------------------------------------
#  pure (tested offline)
# ------------------------------------------------------------------------------------------------------------------
def _num(v):
    try:
        x = float(str(v).strip())
    except (TypeError, ValueError):
        return None
    return round(x, 2) if x == x and LOW <= x <= HIGH else None


def parse_feed(text, today):
    """The Treasury's Atom feed -> {date: [value per TENORS]}. Days after `today` or with too few tenors are skipped."""
    root = ET.fromstring(text.encode("utf-8") if isinstance(text, str) else text)
    if not root.tag.endswith("feed"):
        raise ValueError(f"not the Treasury feed (root <{root.tag[:40]}>)")
    out = {}
    for props in root.iter():
        if not props.tag.endswith("}properties"):
            continue
        f = {c.tag.rsplit("}", 1)[-1]: c.text for c in props}
        d = str(f.get("NEW_DATE") or "")[:10]
        try:
            datetime.strptime(d, "%Y-%m-%d")
        except ValueError:
            continue
        row = [_num(f.get(k)) for k, _, _ in FIELDS]
        if d <= today and sum(v is not None for v in row) >= MIN_TENORS:
            out[d] = row
    return out


def feed_url(period):
    """period 'YYYY' = the year, 'YYYYMM' = the month."""
    key = "field_tdr_date_value" if len(period) == 4 else "field_tdr_date_value_month"
    return f"{FEED}?data=daily_treasury_yield_curve&{key}={period}"


def periods_to_read(prev_rows, today):
    """Both years when the file doesn't reach back to last January; else this month and the one before."""
    y, m = int(today[:4]), int(today[5:7])
    if not prev_rows or prev_rows[0][0] > f"{y - 1}-01-10" or len(prev_rows) < 200:
        return [str(y - 1), str(y)]
    return [f"{y - (m == 1)}{(m - 2) % 12 + 1:02d}", f"{y}{m:02d}"]


def merge(prev_rows, new, start):
    """The Treasury's newest word wins day by day; a day on file is never dropped, a value never blanked. Returns
    (rows, revised)."""
    days = {r[0]: list(r[1:]) for r in prev_rows or []}
    revised = []
    for d, row in sorted(new.items()):
        old = days.get(d)
        if old is None:
            days[d] = list(row)
            continue
        for k, v in enumerate(row):
            if v is None or old[k] == v:
                continue
            if old[k] is not None:
                revised.append({"date": d, "tenor": TENORS[k], "was": old[k], "now": v})
            old[k] = v
    return [[d] + days[d] for d in sorted(days) if d >= start], revised


def check_fred(rows, copies):
    """The same yields through the Fed: {series: {date: value}} against our rows on the days both have."""
    if not copies:
        return None
    col = {sid: k + 1 for k, (_, _, sid) in enumerate(FIELDS) if sid}
    off, n, through = [], 0, None
    for r in rows[-CHECK_DAYS:]:
        for sid, obs in copies.items():
            a, b = r[col[sid]], obs.get(r[0])
            if a is None or b is None:
                continue
            n += 1
            through = max(through or r[0], r[0])
            if abs(a - b) > CHECK_TOL:
                off.append({"date": r[0], "series": sid, "treasury": a, "fred": b})
    return {"with": "FRED's H.15 copies (TRAPP2 data/macro)", "through": through, "points": n, "off": off[-20:]}


def build(prev_doc, new, copies, today, now=None):
    prev_rows = (prev_doc or {}).get("rows") or []
    if prev_rows and (prev_doc or {}).get("tenors") != TENORS:
        prev_rows = []                                # another layout: start again from the feed
    rows, revised = merge(prev_rows, new, f"{int(today[:4]) - 1}-01-01")
    if not rows:
        return None
    return {
        "id": "treasury_par_yield_curve", "build": BUILD,
        "label": "Daily Treasury Par Yield Curve Rates (constant maturity, bond-equivalent, %)",
        "publisher": "U.S. Department of the Treasury", "source": PAGE,
        "fetchedAt": (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "latest": rows[-1][0], "tenors": TENORS, "rows": rows,
        "revised": (((prev_doc or {}).get("revised") or []) + revised)[-KEEP_REVISED:],
        "check": check_fred(rows, copies) or (prev_doc or {}).get("check"),
    }


def same_data(a, b):
    return bool(a) and bool(b) and all(a.get(k) == b.get(k) for k in ("tenors", "rows", "revised"))


def dumps(doc):
    """One day per line, so a commit's diff is the days that changed."""
    head = {k: v for k, v in doc.items() if k != "rows"}
    body = ",\n".join(json.dumps(r, separators=(",", ":")) for r in doc["rows"])
    return json.dumps(head, indent=1)[:-2] + ',\n "rows": [\n' + body + "\n ]\n}\n"


# ------------------------------------------------------------------------------------------------------------------
def fred_copies():
    out = {}
    for sid in CHECK_IDS:
        try:
            obs = json.loads(_get(FRED_COPY.format(sid=sid), timeout=20, tries=2)).get("observations") or []
            out[sid] = {str(o["date"])[:10]: float(o["value"]) for o in obs[-CHECK_DAYS * 2:] if o.get("value") not in (None, "", ".")}
        except Exception as e:
            log(f"check {sid}: not read ({e})")
    return out


def main():
    today = datetime.now(EASTERN).strftime("%Y-%m-%d")
    try:
        prev_doc = json.loads(OUT.read_text())
    except Exception:
        prev_doc = None
    prev_rows = (prev_doc or {}).get("rows") or []
    new, failed = {}, 0
    for p in periods_to_read(prev_rows, today):
        try:
            got = parse_feed(_get(feed_url(p)), today)
            new.update(got)
            log(f"Treasury {p}: {len(got)} days, last {max(got) if got else 'none'}")
        except Exception as e:
            failed += 1
            log(f"Treasury {p}: FAILED ({e})")
    if not new:
        log("no curve read this run - the file on disk stays" if prev_doc else "no curve read and no file yet")
        return 1
    doc = build(prev_doc, new, fred_copies(), today)
    c = doc.get("check") or {}
    log(f"latest {doc['latest']} · {len(doc['rows'])} days · 10-year {doc['rows'][-1][1 + TENORS.index('10yr')]}")
    log(f"check with FRED: {c.get('points', 0)} points through {c.get('through')}, {len(c.get('off') or [])} different")
    for x in (c.get("off") or [])[:5]:
        log(f"  DIFFERENT {x}")
    if same_data(prev_doc, doc):
        log("unchanged - not rewritten")
        return 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(dumps(doc))
    tmp.replace(OUT)
    log(f"wrote {OUT.relative_to(ROOT)}{' (part of the feed failed)' if failed else ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
