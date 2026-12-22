#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   pipeline/fetch_short.py
#
#  z158 - SHORT SELLING, from FINRA (official):
#    volume   - Reg SHO daily short-sale volume for every NMS stock (FINRA's public daily files, no key):
#               short share of volume today, 5- and 20-day averages, and how unusual today is (z-score)
#    interest - consolidated short interest (twice a month; FINRA API with FINRA_CLIENT_ID / SECRET):
#               shares short, change, average daily volume, days to cover. Probed like the bond data -
#               if the free API tier doesn't include it the log says so and the rest still runs.
#  Our universe only (S&P members + the books' US stocks).  -> data/short/index.json
#
#  z207 - THE NEWEST SETTLEMENT, WHOLE. The interest pull pages through every settlement of the last 45 days, and FINRA
#  returns about 20,000 issues a settlement in settlement / symbol order - three settlements filled the old 12-page
#  (60,000-row) cap, so the newest one stopped part-way through the alphabet (11-25: A-O on 11-13, P-Z still on 10-30).
#  Now: up to 40 pages, stopping at FINRA's own Record-Total; a log line if the cap is ever reached; a "settlements"
#  summary (the newest date, how many of our companies it covers, the one before); FINRA's stock-split flag carried
#  (a split between settlements makes the change in shares short meaningless, so it is not computed); today's short share
#  of volume scored against the 20 sessions BEFORE it (today was inside its own baseline, which shrank every z).
#
#  z255 - SHORT-INTEREST HISTORY, POINT IN TIME (build order #23; positioning (1) after z206; owner 12-22 §1r entry 36:
#  "save all history", point-in-time testing). FINRA publishes consolidated short interest twice a month - the 15th and
#  the last business day's positions, made public on the 7th business day after (finra.org, Equity Short Interest) - and
#  keeps five rolling years online. index.json held only the newest settlement, so the most-shorted basket and days to
#  cover were known for today only. Now every settlement is kept, write-once:
#    data/short/history/<settlement>.json  {settlementDate, published (7 business days after - when it was public),
#                                           n, t: {TICKER: [shares short, avg daily volume, days to cover]}, split}
#    data/short/history/index.json         every settlement held, its publication date and coverage, the backfill floor
#  A newer copy of a settlement replaces the old one only when it covers more of our companies (the newest is filled in as
#  FINRA's pages arrive). Each run also backfills up to SHORT_BACKFILL_MAX older settlements (default 4) toward
#  SHORT_HISTORY_FROM (default 2022-01-01), so five years fill in over a couple of weeks of twice-daily runs without
#  hammering the API; a window FINRA returns empty sets the floor. as_of(day) = the newest settlement PUBLISHED by that
#  day - what a test may know, never the settlement date itself.
# ============================================================
import base64
import json
import os
import statistics
import sys
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "short"
TOKEN_URL = "https://ews.fip.finra.org/fip/rest/ews/oauth2/access_token?grant_type=client_credentials"
API = "https://api.finra.org"


def log(*a):
    print("[short]", *a, flush=True)


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sym(s):
    return str(s or "").upper().replace(".", "-").replace("/", "-").strip()


MAX_PAGES, PAGE = 40, 5000
SPLIT_FLAGS = {"S", "Y", "T", "1", "TRUE"}


def http(url, data=None, headers=None, method=None, timeout=60, want_headers=False):
    req = urllib.request.Request(url, data=data, method=method, headers=dict({"User-Agent": "valuatio-short"}, **(headers or {})))
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read()
        return (body, r.headers) if want_headers else body


def daily_file(d):
    """{SYMBOL: (short, total)} from FINRA's consolidated NMS short-volume file for one day, or None."""
    try:
        txt = http(f"https://cdn.finra.org/equity/regsho/daily/CNMSshvol{d:%Y%m%d}.txt", timeout=40).decode("utf-8", "replace")
    except Exception:
        return None
    out = {}
    for line in txt.splitlines()[1:]:
        p = line.split("|")
        if len(p) < 5:
            continue
        try:
            sv, tv = float(p[2]), float(p[4])
        except ValueError:
            continue
        if tv > 0:
            out[sym(p[1])] = (sv, tv)
    return out or None


def short_volume(tickers, days=20):
    files, d = [], date.today()
    tries = 0
    while len(files) < days + 1 and tries < 45:
        if d.weekday() < 5:
            f = daily_file(d)
            if f:
                files.append((d.isoformat(), f))
        d -= timedelta(days=1)
        tries += 1
        time.sleep(0.2)
    out = {}
    for t in tickers:
        ser = [(dd, f[t][0] / f[t][1], f[t][1]) for dd, f in files if t in f]
        if not ser:
            continue
        r = [x[1] for x in ser]
        base = r[1:days + 1]                                  # z207: the sessions before today, not including it
        mu, sd = (statistics.mean(base), statistics.stdev(base)) if len(base) >= 5 else (None, 0)
        out[t] = {"date": ser[0][0], "ratio1d": round(r[0] * 100, 1), "ratio5d": round(statistics.mean(r[:5]) * 100, 1),
                  "ratio20d": round(statistics.mean(r[:days]) * 100, 1),
                  "z": round((r[0] - mu) / sd, 2) if sd > 0 else None, "totalVolume": int(ser[0][2])}
    log(f"daily short volume: {len(files)} sessions read ({files[-1][0] if files else '—'} … {files[0][0] if files else '—'}) · {len(out)} of our companies")
    return out


def finra_token():
    cid, sec = os.environ.get("FINRA_CLIENT_ID", "").strip(), os.environ.get("FINRA_CLIENT_SECRET", "").strip()
    if not (cid and sec):
        log("short interest skipped - FINRA_CLIENT_ID / FINRA_CLIENT_SECRET not set in this repo")
        return None
    try:
        return json.loads(http(TOKEN_URL, data=b"", method="POST", headers={"Authorization": "Basic " + base64.b64encode(f"{cid}:{sec}".encode()).decode()}, timeout=30).decode())["access_token"]
    except Exception as e:
        log(f"short interest: FINRA sign-in failed ({e})")
        return None


def short_interest(tickers, tok=None, keep=None):
    """Each of our companies at its newest settlement of the last 45 days. z255: keep (a list) receives every row."""
    tok = tok or finra_token()
    if not tok:
        return {}
    start, end = (date.today() - timedelta(days=45)).isoformat(), date.today().isoformat()
    rows = pull(tok, start, end)
    if rows is None:
        return {}
    if keep is not None:
        keep.extend(rows)
    latest = pick_latest(rows, set(tickers))
    s = settlements(latest)
    log(f"short interest: {len(rows)} rows · {len(latest)} of our companies · "
        f"newest settlement {s.get('latest') or '—'} covers {s.get('names', 0)} of them"
        + (f", the one before ({s['previous']}) {s['previousNames']}" if s.get("previous") else ""))
    return latest


def pull(tok, start, end):
    """Every FINRA consolidated short-interest row with a settlement date in [start, end], paged to FINRA's Record-Total;
    None when FINRA refuses."""
    rows, offset, total = [], 0, None
    for _ in range(MAX_PAGES):
        body = {"limit": PAGE, "offset": offset, "dateRangeFilters": [{"fieldName": "settlementDate", "startDate": start, "endDate": end}]}
        try:
            b, hdr = http(f"{API}/data/group/otcMarket/name/consolidatedShortInterest", data=json.dumps(body).encode(), method="POST",
                          headers={"Authorization": f"Bearer {tok}", "Accept": "application/json", "Content-Type": "application/json"},
                          want_headers=True)
        except urllib.error.HTTPError as e:
            log(f"short interest: FINRA answered {e.code} for consolidatedShortInterest - {'not on this API tier' if e.code in (401, 403, 404) else 'error'}; skipped")
            return None
        if total is None:
            try:
                total = int(str(hdr.get("Record-Total") or "").strip())
            except ValueError:
                total = None
        page = json.loads(b.decode() or "[]")
        page = page if isinstance(page, list) else (page.get("data") or [])
        rows += page
        if len(page) < PAGE or (total is not None and len(rows) >= total):
            break
        offset += PAGE
    else:
        log(f"short interest: WARNING - stopped at the {MAX_PAGES}-page cap ({len(rows)} rows"
            + (f" of {total}" if total else "") + ") - the newest settlement may be incomplete")
    if total is not None:
        log(f"short interest: {start} .. {end}: {len(rows)} rows (FINRA: {total})")
    return rows


# --------------------------------------------------------------------------------------------- z255: the history ---
HIST = OUT / "history"
HISTORY_FROM = os.environ.get("SHORT_HISTORY_FROM", "2022-01-01")
BACKFILL_MAX = int(os.environ.get("SHORT_BACKFILL_MAX", "4") or 4)
PUBLISH_LAG = 7                                              # business days after the settlement date (FINRA's schedule)


def _trading_day(d):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import ontime                                            # the same NYSE calendar the on-time loop uses
    return ontime.trading_day(d)


def published(settlement):
    """When FINRA made a settlement public: the 7th business day after it (2026: Jan 15 -> Jan 27, Jan 30 -> Feb 10)."""
    d, n = date.fromisoformat(str(settlement)[:10]), 0
    while n < PUBLISH_LAG:
        d += timedelta(days=1)
        if _trading_day(d):
            n += 1
    return d.isoformat()


def by_settlement(rows, tset):
    """{settlement date: {"t": {TICKER: [shares short, avg daily volume, days to cover]}, "split": [TICKER ...]}} for our
    companies, every settlement in the rows."""
    out = {}
    for r in rows:
        t = sym(r.get("symbolCode") or r.get("issueSymbolIdentifier"))
        sd = str(r.get("settlementDate") or "")[:10]
        if t not in tset or len(sd) != 10:
            continue
        cur = r.get("currentShortPositionQuantity")
        if cur is None:
            continue
        e = out.setdefault(sd, {"t": {}, "split": []})
        e["t"][t] = [cur, r.get("averageDailyVolumeQuantity"), r.get("daysToCoverQuantity")]
        if str(r.get("stockSplitFlag") or "").strip().upper() in SPLIT_FLAGS:
            e["split"].append(t)
    return out


def write_history(bys, hist=None):
    """Write-once per settlement; a copy covering more of our companies replaces a thinner one. -> dates written."""
    hist = Path(hist or HIST)
    hist.mkdir(parents=True, exist_ok=True)
    wrote = []
    for sd, e in sorted(bys.items()):
        path = hist / f"{sd}.json"
        try:
            old_n = int(json.loads(path.read_text()).get("n") or 0)
        except Exception:                                    # noqa: BLE001 - absent / unreadable: write
            old_n = -1
        if len(e["t"]) <= old_n:
            continue
        doc = {"settlementDate": sd, "published": published(sd), "src": "FINRA consolidated short interest",
               "fields": ["shares short", "average daily volume", "days to cover"], "n": len(e["t"]),
               "t": dict(sorted(e["t"].items())), "split": sorted(set(e["split"]))}
        path.write_text(json.dumps(doc, separators=(",", ":")))
        wrote.append(sd)
    return wrote


def held(hist=None):
    """{settlement date: n} for every settlement file held."""
    out = {}
    for f in sorted(Path(hist or HIST).glob("????-??-??.json")):
        try:
            out[f.stem] = int(json.loads(f.read_text()).get("n") or 0)
        except Exception:                                    # noqa: BLE001
            continue
    return out


FLOOR_AGE = 1640          # days: FINRA keeps five rolling years - an empty window older than ~4.5 years is its floor


def backfill(tok, tset, hist=None, start_from=None, max_n=None, pull_fn=None, today=None):
    """Older settlements, newest-missing first: windows of 20 days walking back from the oldest one held, up to max_n
    windows a run, stopping at start_from. An empty window older than ~4.5 years is FINRA's floor (kept in the index, no
    more backfill); a newer empty one only ends this run (a hiccup is retried next run). -> (dates written, floor)."""
    hist = Path(hist or HIST)
    start_from = start_from or HISTORY_FROM
    max_n = BACKFILL_MAX if max_n is None else max_n
    pull_fn = pull_fn or (lambda a, b: pull(tok, a, b))
    today = today or date.today()
    floor = _read_index(hist).get("floor")
    have = held(hist)
    if not have or floor:
        return [], floor
    end = date.fromisoformat(min(have)) - timedelta(days=1)
    wrote = []
    for _ in range(max_n):
        start = end - timedelta(days=19)
        if end.isoformat() < start_from:
            break
        rows = pull_fn(max(start.isoformat(), start_from), end.isoformat())
        if rows is None:
            break
        if not rows:
            if (today - end).days > FLOOR_AGE:
                floor = end.isoformat()
                log(f"short interest history: FINRA has nothing for {start} .. {end} - its floor (five rolling years)")
            else:
                log(f"short interest history: FINRA returned nothing for {start} .. {end} - tried again next run")
            break
        wrote += write_history(by_settlement(rows, tset), hist)
        end = start - timedelta(days=1)
    return wrote, floor


def _read_index(hist):
    try:
        return json.loads((Path(hist) / "index.json").read_text())
    except Exception:                                        # noqa: BLE001
        return {}


def write_index(hist=None, floor=None):
    hist = Path(hist or HIST)
    have = held(hist)
    idx = {"src": "FINRA consolidated short interest (twice a month: the 15th and the last business day; public 7 business "
                  "days after)", "from": min(have) if have else None, "to": max(have) if have else None, "count": len(have),
           "floor": floor or _read_index(hist).get("floor"), "historyFrom": HISTORY_FROM,
           "settlements": [{"date": d, "published": published(d), "n": n} for d, n in sorted(have.items())]}
    old = _read_index(hist)
    if old != idx:
        hist.mkdir(parents=True, exist_ok=True)
        (hist / "index.json").write_text(json.dumps(idx, separators=(",", ":")))
    return idx


def as_of(day, hist=None):
    """The newest settlement PUBLISHED on or before `day` - what a point-in-time test may know -> its doc, or None."""
    day = str(day)[:10]
    best = None
    for sd in sorted(held(hist), reverse=True):
        if published(sd) <= day:
            best = sd
            break
    if not best:
        return None
    return json.loads((Path(hist or HIST) / f"{best}.json").read_text())


def pick_latest(rows, tset):
    """Each of our companies at its newest settlement in the rows FINRA returned."""
    latest = {}
    for r in rows:
        t = sym(r.get("symbolCode") or r.get("issueSymbolIdentifier"))
        if t not in tset:
            continue
        sd = str(r.get("settlementDate") or "")[:10]
        if t not in latest or sd > latest[t]["settlementDate"]:
            cur, prev = r.get("currentShortPositionQuantity"), r.get("previousShortPositionQuantity")
            split = str(r.get("stockSplitFlag") or "").strip().upper() in SPLIT_FLAGS
            latest[t] = {"settlementDate": sd, "shares": cur, "prevShares": prev,
                         "changePct": None if split else (round((cur - prev) / prev * 100, 1) if (cur is not None and prev) else r.get("changePercent")),
                         "avgDailyVolume": r.get("averageDailyVolumeQuantity"), "daysToCover": r.get("daysToCoverQuantity")}
            if split:
                latest[t]["split"] = True
    return latest


def settlements(latest):
    """{latest, names, previous, previousNames} - how much of our universe the newest settlement covers."""
    from collections import Counter
    c = Counter(v["settlementDate"] for v in latest.values() if v.get("settlementDate"))
    if not c:
        return {}
    ds = sorted(c, reverse=True)
    out = {"latest": ds[0], "names": c[ds[0]]}
    if len(ds) > 1:
        out.update(previous=ds[1], previousNames=c[ds[1]])
    return out


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from fetch_headcount import universe
    tickers = sorted(universe())
    vol = short_volume(tickers)
    tok = finra_token()
    rows = []
    si = short_interest(tickers, tok=tok, keep=rows) if tok else {}
    if rows:                                                 # z255: every settlement kept, then older ones backfilled
        try:
            tset = set(tickers)
            wrote = write_history(by_settlement(rows, tset))
            back, floor = backfill(tok, tset)
            idx = write_index(floor=floor)
            log(f"short interest history: {len(wrote)} settlement(s) written from this pull, {len(back)} backfilled · "
                f"{idx['count']} held ({idx['from']} .. {idx['to']})" + (f" · FINRA's floor {idx['floor']}" if idx.get("floor") else ""))
        except Exception as e:                               # noqa: BLE001 - the history never stops today's file
            log(f"::warning::short interest history not written ({type(e).__name__}: {e})")
    old = {}
    try:
        old = json.loads((OUT / "index.json").read_text())
    except Exception:
        pass
    OUT.mkdir(parents=True, exist_ok=True)
    interest = si or old.get("interest") or {}
    (OUT / "index.json").write_text(json.dumps({"asOf": now_iso(), "volume": vol or old.get("volume") or {},
                                                "interest": interest, "settlements": settlements(interest),
                                                "note": "short share of volume = Reg SHO short volume ÷ total reported volume (FINRA consolidated NMS); interest = FINRA consolidated short interest"},
                                               separators=(",", ":")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
