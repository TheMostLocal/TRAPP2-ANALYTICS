# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   pipeline/spx_long.py
#  z235 - THE S&P 500'S LONG DAILY HISTORY, with highs and lows where they exist (owner 12-19 0925 ET: "make another
#  task to build out the data to 1923"). TRAPP2-1's data/history/^GSPC.json holds closes only, from 2006-09-29; the
#  context facts (pipeline/context_facts.py) and Collin's Wednesday-low to Friday-high stat need more.
#
#  WHAT EXISTS (researched 12-19, not assumed):
#    1918-1927  the Standard Statistics composite - WEEKLY only (S&P's own data profile: "calculated and published
#               weekly, with historical values available back to 1918"). No daily S&P series exists for 1923-1927 from
#               any source; a daily stand-in for those years would be another index (Schwert / MeasuringWorth daily Dow
#               closes). Not loaded here - it is Collin's call whether a labelled non-S&P stand-in belongs in the file.
#    1928-01-03 the S&P 90, daily (S&P: "calculated daily"). Yahoo's ^GSPC through yfinance starts 1928-01-13 (12-19
#               run); the file's first row is whatever Yahoo serves, and segments[] says so.
#    1957-03-04 the 500-stock index. Yahoo's ^GSPC is the S&P 90 before this date and the S&P 500 after.
#    highs/lows Yahoo's ^GSPC carries open = high = low = close before 1962 (no intraday range); real highs and lows
#               from 1962-01-02 (38 later days still close-only, listed by the check). This file marks every row:
#               "hl": true when the high and low are a real range, false when they are the close.
#    the open   on most days before 2007 Yahoo's open is the previous close, not a traded open (12-19 run: 238 of 252
#               days in 1962, 107 of 251 in 2006, 39 in 2007). Kept as served; checks.openEqualsPrevClose counts it by
#               year. Don't use the open before 2007.
#    Saturdays  the NYSE traded Saturdays until 1952; Yahoo's ^GSPC has no Saturday rows, so before 1952 a week's
#               last row is its Friday, not its last session.
#
#  WRITES (data/history_long/):
#    GSPC.json        {"cols": [date, open, high, low, close, volume, hl], "rows": [...], "segments", "source", "checks"}
#                     open / volume null where Yahoo has 0; rows with no close dropped; nothing invented, nothing filled.
#    rally_wed_fri.json  Collin's stat checked on this file: every week whose last two sessions rallied 6%+ from the
#                     session before them (Wednesday's low to Friday's high in a modern week), with the S&P's 1-, 3- and
#                     12-month forward price returns (21 / 63 / 252 sessions after the week's last close) and the same
#                     returns for every week as the baseline. Three bases, never mixed: intraday highs/lows (1962+ only),
#                     closes (every year), and the same with a Saturday session counted as the week's last (pre-1952).
#  CHECKS (in GSPC.json "checks", and in the job log): the closes against TRAPP2-1's daily ^GSPC on every shared date
#  (0.05 % tolerance), the first date with a real high/low, the open-zero range, Saturday sessions, gaps of 6+ calendar
#  days between sessions (1933 bank holiday, 1914 is before the file), high < low / close outside the range.
#
#  Run:  python pipeline/spx_long.py            (Yahoo -> the file -> the checks -> the rally scan)
#        python pipeline/spx_long.py --offline  (the rally scan again on the file already in data/history_long/)
#  No secrets: public data only. Never touches TRAPP2-1's files or any other data.
# ============================================================
import gzip
import json
import math
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "history_long"
SYM = "^GSPC"
RAW_T21 = "https://raw.githubusercontent.com/TheMostLocal/TRAPP2-1/main/data/history/%5EGSPC.json"
TOL = 0.0005                     # 0.05 % - the context facts' year-end tolerance
THRESH = 0.06                    # Collin's +6%
HORIZONS = (("1m", 21), ("3m", 63), ("12m", 252))
COLS = ["date", "open", "high", "low", "close", "volume", "hl"]

FIRST = "1928-01-03"                                       # the first daily S&P session
# z354: the five sessions the refresh of 2026-12-26 dropped, as this file had them on 2026-12-19
LOST_1226 = [[d, c, c, c, c, None, False] for d, c in (("1928-01-13", 17.58), ("1928-01-16", 17.29), ("1928-01-17", 17.3),
                                                       ("1928-01-18", 17.26), ("1928-01-19", 17.38))]
SEGMENTS = [
    {"from": None, "to": "1928-01-02", "what": "No daily S&P exists. The Standard Statistics composite was weekly "
     "(1918-1927); not in this file."},
    {"from": "1928-01-03", "to": "1957-03-01", "what": "S&P 90, daily closes (Yahoo ^GSPC; Saturday sessions "
     "before 1952 not in Yahoo's series)."},
    {"from": "1957-03-04", "to": None, "what": "S&P 500, daily (Yahoo ^GSPC)."},
]


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


# ------------------------------------------------------------------------------------------------ fetching ---
def _get(url, timeout=60, tries=3, ua="Mozilla/5.0 (valuatio-spx-long)"):
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
                if (r.headers.get("Content-Encoding") or "").lower() == "gzip":
                    raw = gzip.decompress(raw)
            return json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
        except Exception:                                   # noqa: BLE001
            pass
        time.sleep(2 * (k + 1))
    return None


def fetch_yfinance():
    """[(iso, o, h, l, c, v)] from yfinance, unadjusted (an index has no splits or dividends to adjust anyway)."""
    import yfinance as yf
    df = None
    for span in ({"start": FIRST}, {"period": "max"}):      # z354: "max" is the last 99 years - it lets go of a week of 1928 every week
        try:
            got = yf.Ticker(SYM).history(interval="1d", auto_adjust=False, actions=False, **span)
        except Exception as e:                              # noqa: BLE001
            print(f"[spx-long] yfinance {span}: {e!r}")
            continue
        df = got if df is None or len(got) > len(df) else df
    if df is None:
        return []
    out = []
    for ts, r in df.iterrows():
        out.append((ts.date().isoformat(), _num(r.get("Open")), _num(r.get("High")), _num(r.get("Low")),
                    _num(r.get("Close")), _num(r.get("Volume"))))
    return out


def fetch_chart():
    """The same series from Yahoo's chart endpoint (the fallback when yfinance fails)."""
    now = int(time.time()) + 86400
    url = (f"https://query2.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(SYM)}"
           f"?period1=-1325635200&period2={now}&interval=1d&includePrePost=false&events=")
    doc = _get(url)
    res = (((doc or {}).get("chart") or {}).get("result") or [None])[0]
    if not res:
        return []
    q = ((res.get("indicators") or {}).get("quote") or [{}])[0]
    off = int((res.get("meta") or {}).get("gmtoffset") or 0)
    out = []
    for i, t in enumerate(res.get("timestamp") or []):
        d = datetime.fromtimestamp(t + off, tz=timezone.utc).date().isoformat()
        g = lambda k: _num((q.get(k) or [None] * (i + 1))[i])  # noqa: E731
        out.append((d, g("open"), g("high"), g("low"), g("close"), g("volume")))
    return out


# --------------------------------------------------------------------------------------------- the file ---
def clean(raw):
    """Yahoo rows -> file rows. Nothing invented: a 0 open / volume -> null; a high/low equal to the close (or
    missing) -> hl false with high = low = close; the last row for a date wins."""
    by = {}
    for d, o, h, lo, c, v in raw:
        if not c or c <= 0:
            continue
        o = o if o and o > 0 else None
        v = int(v) if v and v > 0 else None
        if not h or not lo or h <= 0 or lo <= 0:
            h = lo = c
        hl = not (abs(h - lo) < 1e-9 and abs(h - c) < 1e-9)
        by[d] = [d, None if o is None else round(o, 4), round(h, 4), round(lo, 4), round(c, 4), v, hl]
    return [by[d] for d in sorted(by)]


def keep(rows, old):
    """z354: a session on file that this pull doesn't have stays on file (nothing before the first S&P session, nothing past
    the pull's last). Yahoo's window moved on by a week between two Saturdays and the file lost Jan 13-19, 1928 with it.
    -> (rows, the dates kept)"""
    have = {r[0] for r in rows}
    last = max(have) if have else ""
    kept = {r[0]: list(r) for r in old if FIRST <= r[0] < last and r[0] not in have}
    return sorted([r for r in rows if r[0] >= FIRST] + list(kept.values()), key=lambda r: r[0]), sorted(kept)


def checks(rows, t21=None):
    out = {"rows": len(rows), "first": rows[0][0] if rows else None, "last": rows[-1][0] if rows else None}
    hl = [r for r in rows if r[6]]
    out["firstIntraday"] = hl[0][0] if hl else None
    pre = [r for r in rows if out["firstIntraday"] and r[0] >= out["firstIntraday"] and not r[6]]
    out["closeOnlyAfterFirstIntraday"] = len(pre)
    oz = [r[0] for r in rows if r[1] is None]
    out["openMissing"] = {"count": len(oz), "first": oz[0] if oz else None, "last": oz[-1] if oz else None}
    oz_after = [d for d in oz if out["firstIntraday"] and d >= out["firstIntraday"]]
    out["openMissingAfterFirstIntraday"] = {"count": len(oz_after), "last": oz_after[-1] if oz_after else None}
    by_y = {}
    for p, r in zip(rows, rows[1:]):
        if r[6] and r[1] is not None:
            t = by_y.setdefault(r[0][:4], [0, 0])
            t[1] += 1
            t[0] += abs(r[1] - p[4]) < 1e-6
    over = [y for y, (k, n) in sorted(by_y.items()) if k * 2 > n]
    out["openEqualsPrevClose"] = {"byYear": {y: v for y, v in sorted(by_y.items()) if v[0]},
                                  "lastYearOverHalf": over[-1] if over else None}
    sat = [r[0] for r in rows if date.fromisoformat(r[0]).weekday() == 5]
    out["saturdays"] = {"count": len(sat), "first": sat[0] if sat else None, "last": sat[-1] if sat else None}
    gaps = []
    for a, b in zip(rows, rows[1:]):
        n = (date.fromisoformat(b[0]) - date.fromisoformat(a[0])).days
        if n >= 6:
            gaps.append({"after": a[0], "next": b[0], "days": n})
    out["gaps6plus"] = gaps
    bad = [r[0] for r in rows if r[6] and (r[3] > r[2] or r[4] > r[2] * (1 + 1e-6) or r[4] < r[3] * (1 - 1e-6)
                                           or (r[1] is not None and (r[1] > r[2] * (1 + 1e-6) or r[1] < r[3] * (1 - 1e-6))))]
    out["rangeErrors"] = {"count": len(bad), "dates": bad[:25]}
    if t21 is not None:
        mine = {r[0]: r[4] for r in rows}
        shared = sorted(set(mine) & set(t21))
        off = [{"date": d, "long": mine[d], "trapp2_1": t21[d], "pct": round((mine[d] / t21[d] - 1) * 100, 4)}
               for d in shared if abs(mine[d] / t21[d] - 1) > TOL]
        span = (min(t21), max(t21)) if t21 else (None, None)
        in_span = [d for d in mine if span[0] and span[0] <= d <= span[1]]
        out["vsTrapp2_1"] = {
            "status": "ok" if shared and not off else ("missing" if not shared else "differs"),
            "trapp2_1Span": list(span), "shared": len(shared), "differ": len(off), "differences": off[:25],
            "onlyInLong": sorted(set(in_span) - set(t21))[:25], "onlyInTrapp2_1": sorted(set(t21) - set(mine))[:25],
            "tolerancePct": TOL * 100}
    else:
        out["vsTrapp2_1"] = {"status": "unread"}
    return out


def read_t21():
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import t21_mirror
        t21_mirror.install()
    except Exception:                                       # noqa: BLE001
        pass
    doc = _get(RAW_T21, ua="valuatio-spx-long")
    rows = doc if isinstance(doc, list) else ((doc or {}).get("rows") or (doc or {}).get("data") or [])
    out = {}
    for r in rows:
        if isinstance(r, dict):
            d, c = str(r.get("date") or "")[:10], _num(r.get("close"))
            if len(d) == 10 and c and c > 0:
                out[d] = c
    return out or None


# ------------------------------------------------------------------------------------------- the rally scan ---
def weeks(rows):
    """Rows grouped by ISO week (Monday-Sunday), sessions in date order."""
    by = {}
    for i, r in enumerate(rows):
        y, w, _ = date.fromisoformat(r[0]).isocalendar()
        by.setdefault((y, w), []).append(i)
    return [by[k] for k in sorted(by)]


def fwd(rows, i):
    c = rows[i][4]
    return {k: (round((rows[i + n][4] / c - 1) * 100, 2) if i + n < len(rows) else None) for k, n in HORIZONS}


def scan(rows, basis, thresh=THRESH):
    """basis 'intraday': Wednesday's low -> Friday's high, Friday the week's last session, both rows hl (1962+).
       basis 'close':    Wednesday's close -> Friday's close, Friday the week's last session (every year).
       basis 'last2':    the close of the session before the week's last two -> the week's last close (a Saturday
                         session would count as the last, but Yahoo has none; a holiday week uses the sessions it had).
    Returns (events, eligible-week count, every eligible week's forward returns)."""
    ev, base, n = [], [], 0
    for wk in weeks(rows):
        last = wk[-1]
        if basis == "last2":
            if len(wk) < 3:
                continue
            a, lo_v, hi_v = wk[-3], rows[wk[-3]][4], rows[last][4]
        else:
            wd = {date.fromisoformat(rows[i][0]).weekday(): i for i in wk}
            if 2 not in wd or 4 not in wd or wd[4] != last:
                continue
            a = wd[2]
            if basis == "intraday":
                if not (rows[a][6] and rows[last][6]):
                    continue
                lo_v, hi_v = rows[a][3], rows[last][2]
            else:
                lo_v, hi_v = rows[a][4], rows[last][4]
        n += 1
        f = fwd(rows, last)
        base.append(f)
        move = hi_v / lo_v - 1
        if move >= thresh:
            ev.append({"weekEnd": rows[last][0], "from": rows[a][0], "fromLevel": round(lo_v, 2),
                       "toLevel": round(hi_v, 2), "movePct": round(move * 100, 2), "fwd": f})
    return ev, n, base


def summarize(fs):
    out = {}
    for k, _ in HORIZONS:
        v = [f[k] for f in fs if f.get(k) is not None]
        out[k] = ({"n": len(v), "medianPct": round(statistics.median(v), 2), "meanPct": round(statistics.mean(v), 2),
                   "positiveShare": round(sum(1 for x in v if x > 0) / len(v), 3)} if v else {"n": 0})
    return out


def rally_report(rows, thresh=THRESH):
    out = {"threshold": thresh, "horizons": {k: n for k, n in HORIZONS},
           "claim": {"by": "third-party post Collin quoted 12-19 0924 ET (unverified)",
                     "says": "114 weeks since 1923 ended with a 6%+ rally, Wednesday's low to Friday's high; the "
                             "first 63 in the Great Depression; 3 in October 1929; 24 in Liberation Day, COVID, the "
                             "GFC and the dot-com collapse; one in Dec 2018; 6 in the 1970s oil crisis."},
           "bases": {}}
    for b in ("intraday", "close", "last2"):
        ev, n, base = scan(rows, b, thresh)
        yrs = [e["weekEnd"][:4] for e in ev]
        out["bases"][b] = {
            "eligibleWeeks": n, "events": len(ev),
            "span": [ev[0]["weekEnd"], ev[-1]["weekEnd"]] if ev else None,
            "byDecade": {f"{d}s": sum(1 for y in yrs if y[:3] + "0" == str(d)) for d in sorted({int(y[:3] + "0") for y in yrs})},
            "oct1929": sum(1 for e in ev if e["weekEnd"].startswith("1929-10")),
            "before1940": sum(1 for y in yrs if y < "1940"),
            "since1990": sum(1 for y in yrs if y >= "1990"),
            "1970s": sum(1 for y in yrs if "1970" <= y < "1980"),
            "dec2018": [e["weekEnd"] for e in ev if e["weekEnd"].startswith("2018-12")],
            "after": summarize([e["fwd"] for e in ev]), "allWeeks": summarize(base),
            "list": ev}
    return out


# ------------------------------------------------------------------------------------------------- main ---
def write(path, doc):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, separators=(",", ":")) + "\n", encoding="utf-8")


def main(argv):
    if "--offline" in argv:
        doc = json.loads((OUT / "GSPC.json").read_text(encoding="utf-8"))
        rows = doc["rows"]
    else:
        raw, via = [], None
        try:
            raw, via = fetch_yfinance(), "yfinance"
        except Exception as e:                              # noqa: BLE001
            print(f"[spx-long] yfinance failed: {e!r}")
        if len(raw) < 20000:
            alt = fetch_chart()
            if len(alt) > len(raw):
                raw, via = alt, "Yahoo chart API"
        rows = clean(raw)
        if len(rows) < 20000:
            print(f"::error::[spx-long] only {len(rows)} rows from Yahoo - file not written")
            return 1
        try:
            old = json.loads((OUT / "GSPC.json").read_text(encoding="utf-8")).get("rows") or []
        except (OSError, ValueError):
            old = []
        rows, kept = keep(rows, LOST_1226 + old)
        ck = checks(rows, read_t21())
        ck["keptFromBefore"] = {"count": len(kept), "first": kept[0] if kept else None, "last": kept[-1] if kept else None}
        segs = [dict(x) for x in SEGMENTS]
        segs[1]["firstRow"] = rows[0][0]
        doc = {"symbol": SYM, "build": "z235",
               "source": f"Yahoo Finance ^GSPC via {via}, unadjusted price index",
               "fetched": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "cols": COLS, "segments": segs,
               "notes": ["hl true: high and low are a real intraday range; false: Yahoo gives only the close "
                         "(high = low = close here).",
                         "open null: Yahoo has 0 or nothing for the open. On most days before 2007 the open is "
                         "the previous close (checks.openEqualsPrevClose) - not a traded open.",
                         "No Saturday sessions (the NYSE traded Saturdays until 1952; Yahoo's series has none).",
                         "Before 1957-03-04 the series is the S&P 90."],
               "checks": ck, "rows": rows}
        write(OUT / "GSPC.json", doc)
        print("[spx-long] " + json.dumps({k: v for k, v in ck.items() if k not in ("gaps6plus",)})[:3000])
        v = ck["vsTrapp2_1"]
        if v.get("status") == "differs":
            print(f"::warning::[spx-long] {v['differ']} of {v['shared']} shared closes differ from TRAPP2-1 by > 0.05 %")
    rep = rally_report(rows)
    rep["file"] = {"first": rows[0][0], "last": rows[-1][0], "rows": len(rows)}
    write(OUT / "rally_wed_fri.json", rep)
    for b, r in rep["bases"].items():
        print(f"[spx-long] rally {b}: {r['events']} of {r['eligibleWeeks']} weeks; span {r['span']}; "
              f"oct1929 {r['oct1929']}; <1940 {r['before1940']}; 1970s {r['1970s']}; 1990+ {r['since1990']}; "
              f"after {json.dumps(r['after'])}; all {json.dumps(r['allWeeks'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
