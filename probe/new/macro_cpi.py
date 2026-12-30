#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   pipeline/macro_cpi.py
#
#  z222 - TODAY'S DOLLARS. The Technical Analysis chart's I/A (inflation-adjusted) mode and hover read convert an old
#  price into today's purchasing power: price x CPI(latest month) / CPI(month of the price). The owner (12-18): "please
#  use real hard data to get that value not just guessing" - the app's I/A used a hand-typed table (wrong from 2025 on,
#  stopped at 2026-04). This file is the hard data.
#
#  Series: CPI-U, all items, U.S. city average, NOT seasonally adjusted - BLS CUUR0000SA0 (= FRED CPIAUCNS), index
#  1982-84 = 100, monthly from 1913. It is the series the BLS CPI Inflation Calculator uses; it is never revised.
#  (Seasonally adjusted CPIAUCSL is for reading month-to-month trends; its seasonal factors are re-estimated every year,
#  so it is not used to convert old dollars.)
#
#  Sources: (1) FRED - the FRED API when FRED_API_KEY is set (the same free key the warning series use), else FRED's
#  public fredgraph.csv (no key) - the whole history; (2) the BLS public API v1 (no key) - the last ~3 years straight
#  from the publisher: it cross-checks FRED's recent months and supplies a month FRED has not mirrored yet. A month both
#  have must agree to 0.001 index points; if not, BLS's value is kept and the month is listed in "disagree".
#  The previous file is the floor: history is merged, never shortened (a failed FRED download keeps the old record).
#  A month the BLS never published - October 2025, lost to the federal funding lapse - is filled with the geometric mean
#  of its neighbours and listed in "estimated" with the reason; the app labels it. Nothing is guessed silently.
#
#  Writes data/macro/cpi.json  {"id", "fred", "label", "base", "seasonallyAdjusted": false, "fetchedAt", "sources",
#    "latest": {"month", "value"}, "first", "estimated": [...], "disagree": [...], "jumps": [...], "obs": [[YYYY-MM, v]]}
#  Unchanged data -> no rewrite (no commit). Never fails the job unless there is no usable data at all.
#    python pipeline/macro_cpi.py
# ============================================================
import csv
import io
import json
import math
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "macro" / "cpi.json"
FRED_ID = "CPIAUCNS"
BLS_ID = "CUUR0000SA0"
START = "1913-01-01"
UA = "TRAPP2-ANALYTICS macro-cpi (github.com/TheMostLocal)"
TOL = 0.0015                       # index points; BLS publishes 3 decimals, so 0.001 apart is a real disagreement
JUMP = 0.06                        # a month-over-month move beyond 6% is listed for review (1917-20 and 1946-47 did it)
KNOWN_GAPS = {
    "2025-10": "BLS did not collect October 2025 prices (federal funding lapse, Oct 1 - Nov 12 2025) and published no "
               "October 2025 index. Estimated as the geometric mean of September and November 2025.",
}


def log(msg):
    print(msg, flush=True)


def _get(url, timeout=45, tries=3):
    last = None
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (400, 404):
                break
        except Exception as e:                       # network hiccup / rate limit
            last = e
        time.sleep(2.0 * (k + 1))
    raise RuntimeError(f"{type(last).__name__}: {str(last)[:160]}")


def _num(v):
    try:
        x = float(str(v).strip())
    except (TypeError, ValueError):
        return None
    return x if (x == x and abs(x) != float("inf") and x > 0) else None


# ------------------------------------------------------------------------------------------------------------------
#  parsers (pure - tested offline)
# ------------------------------------------------------------------------------------------------------------------
def parse_fred_csv(text):
    """fredgraph.csv: 'observation_date,CPIAUCNS' then 'YYYY-MM-DD,value' ('.' or blank = not published)."""
    rd = csv.reader(io.StringIO(text or ""))
    head = next(rd, None) or []
    if len(head) < 2 or "<" in "".join(head):
        raise ValueError("not a FRED CSV")
    out = {}
    for r in rd:
        if len(r) < 2 or len(r[0]) < 7:
            continue
        v = _num(r[1])
        if v is not None:
            out[r[0][:7]] = v
    return out


def parse_fred_api(text):
    d = json.loads(text)
    out = {}
    for o in d.get("observations") or []:
        v = _num(o.get("value"))
        if v is not None and len(str(o.get("date") or "")) >= 7:
            out[str(o["date"])[:7]] = v
    return out


def parse_bls(text):
    """BLS public API v1 JSON. period M01..M12 (M13 = annual average, skipped); value '-' = not published."""
    d = json.loads(text)
    if str(d.get("status", "")).upper() != "REQUEST_SUCCEEDED":
        raise ValueError(f"BLS status {d.get('status')}: {'; '.join(map(str, d.get('message') or []))[:160]}")
    out = {}
    for s in (d.get("Results") or {}).get("series") or []:
        for o in s.get("data") or []:
            per = str(o.get("period") or "")
            if not (per.startswith("M") and per[1:].isdigit() and 1 <= int(per[1:]) <= 12):
                continue
            v = _num(o.get("value"))
            if v is not None:
                out[f"{o.get('year')}-{int(per[1:]):02d}"] = v
    return out


# ------------------------------------------------------------------------------------------------------------------
#  merge + gap fill (pure)
# ------------------------------------------------------------------------------------------------------------------
def _next_month(m):
    y, mo = int(m[:4]), int(m[5:7])
    return f"{y + (mo == 12)}-{(mo % 12) + 1:02d}"


def merge(prev, fred, bls):
    """prev / fred / bls: {YYYY-MM: value}. Precedence: prev < fred < bls (BLS is the publisher; CPI-U NSA is never
    revised, so the previous file can only gain months). Returns (actual, disagree)."""
    actual = dict(prev or {})
    actual.update(fred or {})
    disagree = []
    for m, v in sorted((bls or {}).items()):
        f = (fred or {}).get(m)
        if f is not None and abs(f - v) > TOL:
            disagree.append({"month": m, "fred": f, "bls": v, "kept": "bls"})
        actual[m] = v
    return actual, disagree


def fill_gaps(actual):
    """Every month between the first and the last published month gets a value. A missing run is filled log-linearly
    between its neighbours (one missing month = the geometric mean). Returns (obs [[m, v]], estimated [...])."""
    if not actual:
        return [], []
    months = sorted(actual)
    first, last = months[0], months[-1]
    obs, estimated, run = [], [], []
    m = first
    prev_m = None
    while True:
        if m in actual:
            if run:                                      # close the missing run between prev_m and m
                a, b, n = actual[prev_m], actual[m], len(run) + 1
                for k, gm in enumerate(run, start=1):
                    v = round(math.exp(math.log(a) + (math.log(b) - math.log(a)) * k / n), 3)
                    obs.append([gm, v])
                    why = KNOWN_GAPS.get(gm) or (f"Not published by the source. Estimated between {prev_m} and {m} "
                                                 f"(log-linear; one missing month = the geometric mean).")
                    estimated.append({"month": gm, "value": v, "between": [prev_m, m], "why": why})
                run = []
            obs.append([m, round(actual[m], 3)])
            prev_m = m
        else:
            run.append(m)
        if m == last:
            break
        m = _next_month(m)
    return obs, estimated


def jumps(obs):
    out = []
    for (m0, v0), (m1, v1) in zip(obs, obs[1:]):
        ch = v1 / v0 - 1
        if abs(ch) > JUMP:
            out.append({"month": m1, "change": round(ch * 100, 2)})
    return out


def build(prev_doc, fred, bls, sources, now=None):
    prev = {m: v for m, v in (prev_doc or {}).get("obs") or [] if m not in {e.get("month") for e in (prev_doc or {}).get("estimated") or []}}
    actual, disagree = merge(prev, fred, bls)
    obs, estimated = fill_gaps(actual)
    if not obs:
        return None
    est = {e["month"] for e in estimated}
    real = [r for r in obs if r[0] not in est]
    latest = real[-1]
    return {
        "id": BLS_ID, "fred": FRED_ID,
        "label": "CPI-U, all items, U.S. city average, not seasonally adjusted",
        "base": "1982-84=100", "seasonallyAdjusted": False,
        "publisher": "U.S. Bureau of Labor Statistics",
        "use": "today's dollars = price x CPI(latest month) / CPI(month of the price) - the BLS CPI Inflation Calculator method",
        "fetchedAt": (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "sources": sources,
        "first": obs[0][0], "latest": {"month": latest[0], "value": latest[1]},
        "estimated": estimated, "disagree": disagree, "jumps": jumps(obs),
        "obs": obs,
    }


def same_data(a, b):
    keys = ("obs", "estimated", "disagree")
    return bool(a) and bool(b) and all(a.get(k) == b.get(k) for k in keys)


# ------------------------------------------------------------------------------------------------------------------
#  fetch
# ------------------------------------------------------------------------------------------------------------------
def fetch_fred(key):
    if key:
        q = urllib.parse.urlencode({"series_id": FRED_ID, "api_key": key, "file_type": "json", "observation_start": START})
        return parse_fred_api(_get("https://api.stlouisfed.org/fred/series/observations?" + q)), "fred-api"
    q = urllib.parse.urlencode({"id": FRED_ID, "cosd": START})
    return parse_fred_csv(_get("https://fred.stlouisfed.org/graph/fredgraph.csv?" + q)), "fredgraph-csv"


def fetch_bls():
    return parse_bls(_get(f"https://api.bls.gov/publicAPI/v1/timeseries/data/{BLS_ID}")), "bls-api-v1"


def main():
    key = (os.environ.get("FRED_API_KEY") or "").strip()
    try:
        prev_doc = json.loads(OUT.read_text())
    except Exception:
        prev_doc = None
    sources, fred, bls = {}, {}, {}
    try:
        fred, how = fetch_fred(key)
        sources["fred"] = {"ok": True, "via": how, "months": len(fred), "last": max(fred) if fred else None}
        log(f"FRED {FRED_ID}: {len(fred)} months via {how}, last {sources['fred']['last']}")
    except Exception as e:
        sources["fred"] = {"ok": False, "error": str(e)[:200]}
        log(f"FRED {FRED_ID}: FAILED ({e})")
    try:
        bls, how = fetch_bls()
        sources["bls"] = {"ok": True, "via": how, "months": len(bls), "last": max(bls) if bls else None}
        log(f"BLS {BLS_ID}: {len(bls)} months via {how}, last {sources['bls']['last']}")
    except Exception as e:
        sources["bls"] = {"ok": False, "error": str(e)[:200]}
        log(f"BLS {BLS_ID}: FAILED ({e}) - FRED's values stand unchecked this run")
    doc = build(prev_doc, fred, bls, sources)
    if not doc:
        log("no CPI data at all (both sources failed, no previous file)")
        return 1
    for e in doc["estimated"]:
        log(f"  estimated {e['month']} = {e['value']} ({e['why'][:90]})")
    for e in doc["disagree"]:
        log(f"  ::warning::FRED and BLS disagree on {e['month']}: FRED {e['fred']} vs BLS {e['bls']} - BLS kept")
    for e in doc["jumps"][-3:]:
        log(f"  large month-over-month move {e['month']}: {e['change']}%")
    log(f"CPI-U NSA {doc['first']} .. {doc['latest']['month']} = {doc['latest']['value']} ({len(doc['obs'])} months)")
    if same_data(prev_doc, doc):
        log("unchanged - no rewrite")
        return 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(doc, separators=(",", ":")))
    log(f"wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
