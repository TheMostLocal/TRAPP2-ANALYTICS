#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   pipeline/fetch_earnings.py
#
#  z136 - every index member's earnings: past reports (date, EPS estimate, reported EPS,
#  surprise) and the next report date + estimate, from Yahoo (yfinance earnings dates), plus
#  price and market cap for weighting.
#    -> data/earnings/tickers/<T>.json { ticker, updatedAt, price, marketCap,
#         next: { date, time, epsEstimate }, history: [ { date, time, epsEstimate, epsActual, surprisePct } ] }
#  Incremental: a ticker is re-read when its file is older than 7 days, or a report is due or
#  just happened (within -1..+3 days), or it has no file. EARNINGS_FULL=1 re-reads all.
#  "time": "BMO" (before the open, before 0930 ET) / "AMC" (after the close, from 1600 ET) / "".
#
#  z316 - THE NEXT REPORT DATE, RIGHT AND LABELLED (SR-133: UNH stood at Jan 12, the company says Jan 15). Measured
#  12-26 on the 72 S&P 500 companies with a company-set date by Feb 5: 41 of ours were wrong, 25 of them one day early.
#  Two causes: a stored date could only ever move EARLIER (a later one was refused for good), and Finnhub's dates are
#  often a day early (right on 39 of 69) with the wrong side of the session.
#    next: { date, time, epsEstimate, status, call, source, checkedAt }
#    status  "confirmed" = Yahoo marks the date as the company's own (isEarningsDateEstimate false) AND the company's call
#            is scheduled for that day or the next (reports after the close, call in the morning). Checked 12-26 against
#            12 companies' own releases (JPM NFLX GE PG TRV HAL BNY COF JNJ DAL UNH STZ): date and call time right on
#            all 12.  "estimated" = everything else: a guess from past reports, which can move by days.
#    call    the company's call, Eastern ("2027-01-15T08:00"), confirmed dates only
#
#  z354 - A NEW INDEX MEMBER'S SEASON. Finnhub's free calendar only goes back a month (12-30: nothing before Dec 1), so a
#  company that joined with a new index (z340: the S&P 400 and 600) had its next date and no report, its file was "fresh"
#  for a week, and the MidCap 400 stood at "285 of 400 reported" at the end of December. A member never read from Yahoo is
#  read on the next run, ahead of the weekly top-ups (NEW_MAX a run). + ccy: the currency of the EPS on file where it
#  isn't the dollar (earnings_common.eps_ccy).
#  Yahoo's date is read for the reports due soon (index members first, nearest first), again every few days; a Finnhub
#  date is used only where Yahoo's hasn't been read, always the newest one (it can move either way), as "estimated".
# ============================================================
try:                                   # z211: TRAPP2-1 (disabled on GitHub since 11-24) from the local runner's mirror
    import t21_mirror as _t21          # - every urlopen of a TRAPP2-1 raw URL in this process tries it first (t21_mirror.py)
    _t21.install()
except Exception:                      # the module not committed yet: GitHub only, as before
    _t21 = None
import os
import sys
import time
from datetime import date, datetime, timedelta, timezone

from earnings_common import BOOKS, OUT, TICK, eps_ccy, fx_usd, num, now_iso, read, read_book, today_ny, write

FULL = os.environ.get("EARNINGS_FULL", "").strip() not in ("", "0", "false")
LIMIT = int(os.environ.get("EARNINGS_MAX", "700"))
PAUSE = float(os.environ.get("EARNINGS_PAUSE", "0.35"))
NEW_MAX = int(os.environ.get("EARNINGS_NEW_MAX", "250"))       # z354: index members never read from Yahoo, per run, on top
NEXT_MAX = int(os.environ.get("EARNINGS_NEXT_MAX", "450"))     # z316: Yahoo next-date reads per run
NEXT_DAYS = 75                                                  # ... for reports due inside this many days
SAME_REPORT = 45                                                # two dates this close are the same quarter's report


def log(*a):
    print("[earnings]", *a, flush=True)


def et(ts):
    from zoneinfo import ZoneInfo
    return ts.astimezone(ZoneInfo("America/New_York"))


def never_read(doc):
    """z354: a file only the calendar wrote - no Yahoo read, and none tried in the last two days."""
    if not doc or doc.get("yahooAt") or doc.get("price") is not None:
        return False
    try:
        return (datetime.now(timezone.utc) - datetime.fromisoformat(str(doc["yahooTriedAt"]).replace("Z", "+00:00"))).days >= 2
    except (KeyError, ValueError):
        return True


def due(path, today, finnhub=False):
    doc = read(path)
    if not doc or FULL or never_read(doc):
        return True
    if finnhub and doc.get("history") and len(doc["history"]) >= 6:
        # the calendar keeps this season current; Yahoo only tops up depth once a week
        try:
            return (datetime.now(timezone.utc) - datetime.fromisoformat(str(doc.get("yahooAt") or doc["updatedAt"]).replace("Z", "+00:00"))).days >= 7
        except Exception:
            return True
    try:
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(doc["updatedAt"].replace("Z", "+00:00"))).days
    except Exception:
        return True
    if age >= 7:
        return True
    dates = [h.get("date") for h in doc.get("history") or []] + [((doc.get("next") or {}).get("date"))]
    for d in dates:
        if not d:
            continue
        try:
            delta = (date.fromisoformat(d) - today).days
        except ValueError:
            continue
        if -1 <= delta <= 3:
            return True
    return False


def last_try(t):
    d = read(TICK / f"{t}.json")
    return (d is None, str((d or {}).get("yahooTriedAt") or (d or {}).get("yahooAt") or (d or {}).get("updatedAt") or ""), t)


def tried(t):
    """z316: a read that brought nothing goes to the back of the line, not to the front of every run."""
    d = read(TICK / f"{t}.json")
    if d:
        d["yahooTriedAt"] = now_iso()
        write(TICK / f"{t}.json", d)


def fetch_one(t):
    import yfinance as yf
    tk = yf.Ticker(t)
    df = tk.get_earnings_dates(limit=12)
    hist, nxt = [], None
    if df is not None and len(df):
        for ts, r in df.iterrows():
            e = et(ts.to_pydatetime() if hasattr(ts, "to_pydatetime") else ts)
            m = e.hour * 60 + e.minute
            row = {"date": e.date().isoformat(), "time": "BMO" if m < 570 else ("AMC" if m >= 960 else ""),
                   "epsEstimate": num(r.get("EPS Estimate")), "epsActual": num(r.get("Reported EPS")),
                   "surprisePct": num(r.get("Surprise(%)"))}
            hist.append(row)
    hist.sort(key=lambda x: x["date"])
    today = today_ny().isoformat()
    future = [h for h in hist if h["date"] >= today and h["epsActual"] is None]
    nxt = future[0] if future else None
    past = [h for h in hist if h["epsActual"] is not None]
    price = cap = None
    try:
        fi = tk.fast_info
        price, cap = num(fi.get("last_price")), num(fi.get("market_cap"))
    except Exception:
        pass
    return {"ticker": t, "updatedAt": now_iso(), "price": price, "marketCap": cap,
            "next": ({"date": nxt["date"], "time": nxt["time"], "epsEstimate": nxt["epsEstimate"]} if nxt else None),
            "history": past[-12:]}


# ---------------------------------------------------------------- the next report date (z316)
def usual_time(hist):
    """The side of the session the company reports on: 3 in 4 of its last 8 reports, at least 4 of them - else ""."""
    ts = [h.get("time") for h in (hist or [])[-8:] if h.get("time") and h.get("source") != "finnhub"]
    for t in ("BMO", "AMC"):
        if len(ts) >= 4 and ts.count(t) * 4 >= len(ts) * 3:
            return t
    return ""


def yahoo_next(info, now):
    """Yahoo's quote info -> {date, time, status, call} for the next report, or None (no date ahead)."""
    def at(k):
        v = num((info or {}).get(k))
        return et(datetime.fromtimestamp(v, timezone.utc)) if v else None
    a, call = at("earningsTimestampStart") or at("earningsTimestamp"), at("earningsCallTimestampStart")
    today = et(now).date()
    if not a or a.date() < today:
        return None
    m = a.hour * 60 + a.minute
    sure = info.get("isEarningsDateEstimate") is False and call is not None and 0 <= (call.date() - a.date()).days <= 1
    out = {"date": a.date().isoformat(), "time": "BMO" if m < 570 else ("AMC" if m >= 960 else ""),
           "status": "confirmed" if sure else "estimated"}
    if sure:
        out["call"] = call.strftime("%Y-%m-%dT%H:%M")
    return out


def set_next(doc, y, stamp):
    """Yahoo's date becomes the next report; the estimates of the same quarter's report stay with it."""
    old = doc.get("next") or {}
    n = dict(y, source="yahoo", checkedAt=stamp)
    try:
        same = old.get("date") and abs((date.fromisoformat(old["date"]) - date.fromisoformat(y["date"])).days) <= SAME_REPORT
    except ValueError:
        same = False
    for k in ("epsEstimate", "revenueEstimate"):
        if same and old.get(k) is not None:
            n[k] = old[k]
    n.setdefault("epsEstimate", None)
    doc["next"] = n
    return doc


def next_queue(docs, first, today, cap=NEXT_MAX):
    """Whose date to read from Yahoo now: a report due inside NEXT_DAYS (or a date that has passed), not read lately -
    every day inside a week of it, every 3 days while it is an estimate, weekly once confirmed. `first` (the index
    members) go ahead of the rest, the nearest report first."""
    out = []
    for t, doc in docs.items():
        n = doc.get("next") or {}
        try:
            days = (date.fromisoformat(n["date"]) - today).days
        except (KeyError, TypeError, ValueError):
            continue
        if days > NEXT_DAYS:
            continue
        seen = str(n.get("checkedAt") or "")[:10]
        every = 1 if days <= 7 else 7 if n.get("status") == "confirmed" else 3
        if seen and (today - date.fromisoformat(seen)).days < every:
            continue
        out.append((t not in first, bool(seen), days, t))
    return [t for *_, t in sorted(out)][:cap]


def refresh_next(tickers, first, today, get=None):
    """Read Yahoo's next-report date for the queue. A read that fails leaves the ticker as it was."""
    def yahoo(t):
        import yfinance as yf
        return yf.Ticker(t).get_info() or {}
    get = get or yahoo
    docs = {t: d for t in tickers if (d := read(TICK / f"{t}.json"))}
    todo, ok, sure, moved, fails = next_queue(docs, first, today), 0, 0, 0, 0
    for t in todo:
        try:
            y = yahoo_next(get(t), datetime.now(timezone.utc))
        except Exception as e:                        # noqa: BLE001
            fails += 1
            if fails >= 25 and not ok:                # Yahoo isn't answering at all: leave it for the next run
                log(f"next dates: Yahoo refuses ({e}) - {len(todo)} waiting")
                break
            continue
        if y:
            was = (docs[t].get("next") or {}).get("date")
            write(TICK / f"{t}.json", set_next(docs[t], y, now_iso()))
            ok += 1
            sure += y["status"] == "confirmed"
            moved += was != y["date"]
        time.sleep(PAUSE)
    log(f"next dates: {ok} of {len(todo)} read from Yahoo · {sure} set by the company · {moved} moved · {fails} failed")
    return ok


# ---------------------------------------------------------------- Finnhub calendar (z158)
PROXY = (os.environ.get("KEY_PROXY") or "").strip()


def finnhub_calendar(start, end):
    """Every company's earnings between two dates - date, before-open / after-close, EPS and REVENUE
    estimate and actual - one request per week, through the key proxy (the Finnhub key lives on Vercel).
    Returns {ticker: [rows]} or None when Finnhub can't be reached (the per-ticker Yahoo path then carries
    the season, as before)."""
    import json as _json
    import urllib.parse
    import urllib.request
    if not PROXY:
        return None
    out, d0, ok = {}, start, 0
    while d0 <= end:
        d1 = min(end, d0 + timedelta(days=6))
        url = f"https://finnhub.io/api/v1/calendar/earnings?from={d0.isoformat()}&to={d1.isoformat()}"
        try:
            req = urllib.request.Request(PROXY + "?u=" + urllib.parse.quote(url, safe=""), headers={"User-Agent": "valuatio-earnings"})
            with urllib.request.urlopen(req, timeout=60) as r:
                rows = (_json.loads(r.read().decode()) or {}).get("earningsCalendar") or []
            ok += 1
            for x in rows:
                s = str(x.get("symbol") or "").upper().replace(".", "-")
                if s:
                    out.setdefault(s, []).append(x)
        except Exception as e:
            log(f"Finnhub {d0}…{d1}: {e}")
        d0 = d1 + timedelta(days=1)
        time.sleep(1.1)                                          # 60 calls / minute on the free plan
    return out if ok else None


def _hour(h):
    return {"bmo": "BMO", "amc": "AMC"}.get(str(h or "").lower(), "")


def own_surprise(h):
    """z364 (SR-233): a report's surprise is measured on the estimate it is filed with. A row that takes Finnhub's
    estimate and actual (source 'finnhub') kept the surprise that Yahoo had measured on Yahoo's own estimate: WFC's
    Oct 13 report read Finnhub's 1.8724 vs 1.87 (a miss) beside Yahoo's +0.8 %; 220 such rows had the wrong sign on
    Dec 30. -> True when it changed the row."""
    if h.get("source") != "finnhub":
        return False
    a, e = num(h.get("epsActual")), num(h.get("epsEstimate"))
    s = round((a - e) / abs(e) * 100, 2) if (a is not None and e not in (None, 0)) else None
    if s == h.get("surprisePct"):
        return False
    if s is None:
        h.pop("surprisePct", None)
    else:
        h["surprisePct"] = s
    return True


def repair_surprises(today=None):
    """z364: the files read before z364, once per run (cheap, no requests). -> how many files changed."""
    n = 0
    for p in sorted(TICK.glob("*.json")):
        doc = read(p) or {}
        if sum(own_surprise(h) for h in doc.get("history") or []):
            write(p, doc)
            n += 1
    return n


def apply_finnhub(doc, rows, today):
    """Merge Finnhub's rows into a ticker's record: reported quarters into history (EPS and revenue,
    surprises), the next unreported date into next. Same report = dates within 3 days.
    z316: next is the nearest date in THESE rows - later or earlier than the one on file (it used to accept only an
    earlier one, so a company that announced a later day kept the old guess) - and never replaces a date read from Yahoo
    itself (checkedAt), only its estimates."""
    hist = list(doc.get("history") or [])
    nxt = doc.get("next")
    ahead = None
    for x in sorted(rows, key=lambda r: r.get("date") or ""):
        d = str(x.get("date") or "")[:10]
        if not d:
            continue
        ea, ee, ra, re_ = num(x.get("epsActual")), num(x.get("epsEstimate")), num(x.get("revenueActual")), num(x.get("revenueEstimate"))
        if ea is not None and d <= today:
            row = {"date": d, "time": _hour(x.get("hour")), "epsEstimate": ee, "epsActual": ea,
                   "surprisePct": round((ea - ee) / abs(ee) * 100, 2) if ee not in (None, 0) else None,
                   "revenueEstimate": re_, "revenueActual": ra,
                   "revenueSurprisePct": round((ra - re_) / abs(re_) * 100, 2) if (ra is not None and re_ not in (None, 0)) else None,
                   "fiscal": f"{x.get('year')}Q{x.get('quarter')}" if x.get("year") and x.get("quarter") else None, "source": "finnhub"}
            same = next((h for h in hist if h.get("date") and abs((date.fromisoformat(h["date"]) - date.fromisoformat(d)).days) <= 3), None)
            if same:
                for k, v in row.items():
                    if v is not None and (k != "surprisePct" or same.get("surprisePct") is None or same.get("source") == "finnhub"):
                        same[k] = v
                own_surprise(same)                                  # z364: on the estimate it now holds
            else:
                hist.append(row)
        elif d >= today and ea is None:
            if ahead is None:
                ahead = {"date": d, "time": usual_time(hist) or _hour(x.get("hour")), "epsEstimate": ee, "revenueEstimate": re_,
                         "status": "estimated", "source": "finnhub"}
    if ahead:
        if nxt and nxt.get("checkedAt") and (nxt.get("date") or "") >= today:
            if abs((date.fromisoformat(nxt["date"]) - date.fromisoformat(ahead["date"])).days) <= SAME_REPORT:
                nxt.update({k: ahead[k] for k in ("epsEstimate", "revenueEstimate") if ahead[k] is not None})
        else:
            nxt = ahead
    hist.sort(key=lambda h: h.get("date") or "")
    if nxt and nxt.get("date") and nxt["date"] < today:
        nxt = None
    doc["history"] = hist[-12:]
    doc["next"] = nxt
    return doc


def book_rows():
    """US-listed equities held in the books - so every stock you value has its own earnings, not only index members.
    {ticker: its row}. Read from GitHub (raw); a book that fails is skipped (z321: after four tries)."""
    import re
    out = {}
    for b in BOOKS:                                  # EARNINGS_MAX still caps the calls
        try:
            for x in read_book(b):
                t = str(x.get("ticker") or "").upper().strip()
                ac = str(x.get("asset_class") or "Equity")
                if t and ac in ("Equity", "") and not re.search(r"\.[A-Z]{1,3}$|^\^|=X$|=F$|-USD$", t):
                    out.setdefault(t, x)
        except Exception as e:
            log(f"{b}: book read failed ({e})")
    return out


def tag_currency(tickers, rows, rates):
    """z354: + ccy on the files whose EPS isn't in dollars; taken off again when it is. A ticker no book has keeps its tag."""
    n = 0
    for t in tickers:
        x = rows.get(t)
        if not x or str(x.get("currency") or "USD").upper() != "USD":
            continue
        fin = str(x.get("financialCurrency") or "USD").upper()
        doc = read(TICK / f"{t}.json") if fin != "USD" else None
        if not doc:
            continue
        c = eps_ccy(doc.get("history"), fin, x.get("eps"), x.get("price"), rates.get(fin))
        n += bool(c)
        if c != doc.get("ccy"):
            doc.pop("ccy", None)
            if c:
                doc["ccy"] = c
            write(TICK / f"{t}.json", doc)
    log(f"EPS not in dollars: {n} companies")
    return n


def main():
    uni = read(OUT / "universe.json", {}) or {}
    books = book_rows()              # z359: 'rows' is a company's calendar rows below - the two shared the name, and tag_currency got the wrong one
    tickers = sorted({m["ticker"] for ix in (uni.get("indices") or {}).values() for m in ix.get("members") or [] if m.get("ticker")} | set(books))
    if not tickers:
        log("no universe yet (run fetch_index_members.py)")
        return 0
    today = today_ny()
    # z158: Finnhub's calendar first - the whole season (100 days back, 60 ahead) for every company in ~23
    # requests, with revenue. Yahoo, one call per ticker, then only deepens history (weekly) - or carries
    # everything, as before, if Finnhub is unreachable.
    cal = finnhub_calendar(today - timedelta(days=100), today + timedelta(days=60))
    if cal is not None:
        n = 0
        tset = set(tickers)
        for t, rows in cal.items():
            if t not in tset:
                continue
            doc = read(TICK / f"{t}.json") or {"ticker": t, "history": [], "next": None}
            doc = apply_finnhub(doc, rows, today.isoformat())
            doc["finnhubAt"] = now_iso()
            doc.setdefault("updatedAt", now_iso())
            write(TICK / f"{t}.json", doc)
            n += 1
        log(f"Finnhub calendar: {sum(len(v) for v in cal.values())} rows · {n} of our companies updated")
    fixed = repair_surprises()
    if fixed:
        log(f"z364: surprise measured again on the row's own estimate in {fixed} companies' files")
    limit = min(LIMIT, int(os.environ.get("EARNINGS_YAHOO_WITH_FINNHUB", "150"))) if cal is not None else LIMIT
    # z316: the date itself from Yahoo, for every report due soon
    members = {m["ticker"] for ix in (uni.get("indices") or {}).values() for m in ix.get("members") or [] if m.get("ticker")}
    refresh_next(tickers, members, today)
    # z316: longest-waiting first - the list was alphabetical, so names that fail every run (no Yahoo history) held the
    # front and the end of the alphabet stood still for weeks (UNH: Nov 6)
    new = sorted(t for t in members if never_read(read(TICK / f"{t}.json")))[:NEW_MAX]          # z354: first, and on top of the cap
    first = set(new)
    todo = new + sorted((t for t in tickers if t not in first and due(TICK / f"{t}.json", today, finnhub=cal is not None)), key=last_try)[:limit]
    log(f"{len(tickers)} members · {len(todo)} to deepen from Yahoo{' (full)' if FULL else ''}" + (f" · {len(new)} of them read for the first time" if new else ""))
    ok = fail = 0
    for t in todo:
        try:
            doc = fetch_one(t)
            old = read(TICK / f"{t}.json") or {}
            if old.get("finnhubAt"):
                # keep Finnhub's revenue and its fresher next date; Yahoo adds depth
                fh = {h["date"]: h for h in old.get("history") or [] if h.get("source") == "finnhub"}
                for h in doc["history"]:
                    m = next((v for k, v in fh.items() if abs((date.fromisoformat(k) - date.fromisoformat(h["date"])).days) <= 3), None)
                    if m:
                        h.update({k: v for k, v in m.items() if v is not None and k != "surprisePct"})
                        own_surprise(h)                             # z364: Finnhub's estimate, so its surprise
                have = {h["date"] for h in doc["history"]}
                doc["history"] = sorted(doc["history"] + [v for k, v in fh.items() if not any(abs((date.fromisoformat(k) - date.fromisoformat(x)).days) <= 3 for x in have)],
                                        key=lambda h: h["date"])[-12:]
                if old.get("next") and (old["next"].get("source") == "finnhub" or old["next"].get("checkedAt")) \
                        and old["next"].get("date", "") >= today.isoformat():       # z316: a date read from Yahoo itself too
                    doc["next"] = old["next"]
                doc["finnhubAt"] = old["finnhubAt"]
            doc["yahooAt"] = now_iso()
            if doc["history"] or doc["next"]:
                write(TICK / f"{t}.json", doc)
                ok += 1
            else:
                fail += 1
                tried(t)
        except Exception as e:
            fail += 1
            log(f"{t}: {e}")
            tried(t)
        time.sleep(PAUSE)
    log(f"refreshed {ok} · empty / failed {fail}")
    tag_currency(tickers, books, fx_usd())
    return 0


if __name__ == "__main__":
    sys.exit(main())
