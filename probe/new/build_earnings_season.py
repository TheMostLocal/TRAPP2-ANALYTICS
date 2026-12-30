#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   pipeline/build_earnings_season.py
#
#  z136 - the reporting season, bottom-up from each member's own report (the table on
#  Data & Research -> Earnings), for every index in universe.json:
#    per sector, per group (Cyclicals / Near-Cyclicals / Defensives) and in total -
#    # reported / members, % reported, % beating (reported > estimate), % missing (< estimate;
#    equal = in line), aggregate surprise = sum((actual - estimate) x shares) / sum(|estimate| x shares)
#    (shares = index weight / price, or market cap / price), and the return since the quarter
#    end (sector SPDR minus SPY; the index row absolute).
#  Blended quarterly EPS for the index = index level x sum(weight x EPS / price), EPS = reported
#  when out, else the estimate - recorded daily in history.json (tracking starts the day this runs).
#  z354: a member with no Yahoo read yet is "unread", not "unreported" (pctReported is of the members read); one that
#  reported without an analysts' estimate has reported, and is in no beat or miss; EPS in another currency (ccy, PDD's yuan)
#  is weighed in dollars; epsTop = the companies that carry most of the index's EPS.
#    -> data/earnings/season.json, data/earnings/history.json
# ============================================================
try:                                   # z211: TRAPP2-1 (disabled on GitHub since 11-24) from the local runner's mirror
    import t21_mirror as _t21          # - every urlopen of a TRAPP2-1 raw URL in this process tries it first (t21_mirror.py)
    _t21.install()
except Exception:                      # the module not committed yet: GitHub only, as before
    _t21 = None
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

from earnings_common import BOOKS, GROUPS, NEW_BOOKS, OUT, SECTOR_ETF, TICK, fx_usd, now_iso, num, read, read_book, season_quarter, today_ny, write

INDEX_LEVEL = {"SPY": "^GSPC", "QQQ": "^NDX", "DIA": "^DJI"}


def closes(symbols, start):
    """Daily closes since `start` (yfinance). {symbol: [(date, close), ...]}"""
    out = {}
    try:
        import yfinance as yf
        df = yf.download(symbols, start=start, interval="1d", auto_adjust=True, progress=False, group_by="ticker", threads=True)
        for s in symbols:
            try:
                f = df[s] if len(symbols) > 1 else df
                out[s] = [(str(i)[:10], float(c)) for i, c in f["Close"].dropna().items()]
            except Exception:
                pass
    except Exception as e:
        print("[season] price download failed:", e)
    return out


def ret_since(series, qend):
    if not series:
        return None
    base = [c for d, c in series if d <= qend]
    base = base[-1] if base else series[0][1]
    return series[-1][1] / base - 1 if base else None


def stats(rows):
    n = len(rows)
    out = [r for r in rows if r.get("out", r["reported"])]       # z354: reported at all; `rep`: against an estimate
    unread = sum(1 for r in rows if r.get("unread"))
    rep = [r for r in rows if r["reported"]]
    beat = [r for r in rep if r["act"] > r["est"] + 1e-9]
    miss = [r for r in rep if r["act"] < r["est"] - 1e-9]
    num_ = sum((r["act"] - r["est"]) * r["shares"] for r in rep if r["shares"])
    den = sum(abs(r["est"]) * r["shares"] for r in rep if r["shares"])
    return {"members": n, "reported": len(out), "pctReported": len(out) / (n - unread) if n > unread else None, **({"unread": unread} if unread else {}),
            "pctBeat": len(beat) / len(rep) if rep else None, "pctMiss": len(miss) / len(rep) if rep else None,
            "surprise": num_ / den if den else None}


def book_prices(get=read_book):
    """z140: {TICKER: (price USD, market cap USD)} from the books' master.json - Yahoo's fast_info
    returns nothing from GitHub's runners, which left every share count (and so the surprise and the
    blended EPS) empty. z321: + the books that stayed unread."""
    out, missing = {}, []
    for b in BOOKS:
        try:
            for x in get(b):
                t = str(x.get("ticker") or "").upper()
                p, c = num(x.get("price")), num(x.get("marketcap") or x.get("marketCap"))
                if t and p and p > 0 and t not in out and str(x.get("currency") or "USD").upper() == "USD":
                    out[t] = (p, c if c and c > 0 else None)
        except Exception as e:
            if b in NEW_BOOKS and getattr(e, "code", None) == 404:      # z377: not filled yet - nothing was lost
                continue
            missing.append(b)
            print(f"[season] {b} master unavailable ({e})")
    return out, missing


KEEP_DAYS = 7


def guard_weights(new, old, missing, now=None):
    """z321: the weighted figures - every surprise, and the blended EPS - need share prices, which come from the books.
    With a book unread, `new` can hold a surprise built on a few small companies (12-26: 8 % of the index's weight, 7.3 %
    for 3.7 %). When the prices cover under half of the index, or clearly less than in the last file of this season while
    a book is unread, those figures stay the last file's (at most KEEP_DAYS old, dated in weightsAsOf and in the source
    line the page prints); with none to keep they are left out. What was reported, beaten or missed is always this run's.
    -> "own" (`new`'s figures stand), "kept" (the last file's) or "none"."""
    cover, old = new.get("weightCoverage") or 0, old or {}
    had = old.get("weightCoverage") or 0
    if cover > 0.5 and not (missing and cover < had - 0.05):
        return "own"
    asof = str(old.get("weightsAsOf") or "")
    try:
        day = datetime.fromisoformat(asof.replace("Z", "+00:00")).astimezone(ZoneInfo("America/New_York"))
        fresh = had > 0.5 and (datetime.fromisoformat((now or now_iso()).replace("Z", "+00:00")) - day).days < KEEP_DAYS
    except (ValueError, TypeError):
        fresh = False
    for part in ("total", "groups", "sectors"):
        mine, his = new[part], old.get(part) or {}
        for k, st in ([(None, mine)] if part == "total" else mine.items()):
            st["surprise"] = ((his if k is None else his.get(k)) or {}).get("surprise") if fresh else None
    new["blendedEps"] = old.get("blendedEps") if fresh else None
    new.pop("epsTop", None)
    if fresh and old.get("epsTop"):
        new["epsTop"] = old["epsTop"]
    new["weightsAsOf"] = asof if fresh else None
    if not fresh:
        return "none"
    new["weightCoverage"] = had
    new["source"] = f"{new.get('source') or 'index members'} · surprise as of {day:%b} {day.day}"
    return "kept"


def main():
    uni = read(OUT / "universe.json", {}) or {}
    rates = fx_usd()
    ny = today_ny()                                      # z348: New York's day, not the runner's UTC one
    q = season_quarter(ny)
    bp, missing = book_prices()
    print(f"[season] book prices for {len(bp)} tickers" + (f" - unread: {', '.join(missing)}" if missing else ""))
    today = ny.isoformat()
    etfs = sorted(set(SECTOR_ETF.values()) | set(uni.get("indices", {}).keys()) | set(INDEX_LEVEL.values()))
    px = closes(etfs, q["end"][:8] + "01")
    hist = read(OUT / "history.json", {"series": {}}) or {"series": {}}
    last = read(OUT / "season.json", {}) or {}
    last = last if (last.get("quarter") or {}).get("label") == q["label"] else {}
    season = {"quarter": q, "asOf": now_iso(), "indices": {}}
    for etf, ix in (uni.get("indices") or {}).items():
        rows, upcoming, results = [], [], []
        for m in ix.get("members") or []:
            doc = read(TICK / f"{m['ticker']}.json") or {}
            bpx = bp.get(m["ticker"]) or (None, None)
            price = num(doc.get("price")) or bpx[0]
            cap = num(doc.get("marketCap")) or bpx[1]
            w = num(m.get("weight"))
            shares = (w / price) if (w and price) else ((cap / price) if (cap and price) else None)
            ccy = doc.get("ccy")                             # z354: PDD's 21.04 are yuan - weighed in dollars, left out without a rate
            fx = rates.get(ccy) if ccy else 1.0
            shares = shares * fx if shares and fx else None
            inside = [h for h in doc.get("history") or [] if q["from"] <= (h.get("date") or "") <= q["to"] and h.get("epsActual") is not None]
            rep = next((h for h in reversed(doc.get("history") or []) if q["from"] <= (h.get("date") or "") <= q["to"]
                        and h.get("epsActual") is not None and h.get("epsEstimate") is not None), None)
            nxt = doc.get("next") or {}
            est_next = num(nxt.get("epsEstimate")) if q["from"] <= (nxt.get("date") or "") <= q["to"] else None
            r = {"ticker": m["ticker"], "name": m.get("name"), "sector": m.get("sector"), "weight": w, "price": price, "shares": shares,
                 "fx": fx, "out": bool(inside), "unread": not inside and not doc.get("yahooAt"),
                 "reported": rep is not None, "est": num(rep["epsEstimate"]) if rep else est_next, "act": num(rep["epsActual"]) if rep else None,
                 "date": rep["date"] if rep else nxt.get("date"), "time": (rep or nxt).get("time") if (rep or nxt) else ""}
            rows.append(r)
            if rep:
                # z158: revenue too, where Finnhub's calendar carries it
                results.append({k: r[k] for k in ("ticker", "name", "sector", "date", "time", "est", "act")} | {"surprisePct": num(rep.get("surprisePct")),
                                "revEst": num(rep.get("revenueEstimate")), "revAct": num(rep.get("revenueActual")), "revSurprisePct": num(rep.get("revenueSurprisePct")), **({"ccy": ccy} if ccy else {})})
            elif nxt.get("date") and today <= nxt["date"] <= q["to"]:
                upcoming.append({"ticker": m["ticker"], "name": m.get("name"), "sector": m.get("sector"), "date": nxt["date"], "time": nxt.get("time"), "est": est_next,
                                 "st": next_row(nxt)["st"], **({"ccy": ccy} if ccy else {})})     # z316: "c" = the company set the date
        sectors = {}
        for _, names in GROUPS:
            for s in names:
                st = stats([r for r in rows if r["sector"] == s])
                st["returnSinceQEnd"] = ret_since(px.get(SECTOR_ETF[s]), q["end"])
                sectors[s] = st
        groups = {g: stats([r for r in rows if r["sector"] in names]) for g, names in GROUPS}
        total = stats(rows)
        idx_ret = ret_since(px.get(etf), q["end"])
        total["returnSinceQEnd"] = idx_ret
        for s, st in sectors.items():
            st["relReturn"] = (st["returnSinceQEnd"] - idx_ret) if (st["returnSinceQEnd"] is not None and idx_ret is not None) else None
        for g, names in GROUPS:     # group relative return: cap-weighted mean of its sectors' relative returns
            ws = [(sum((r["weight"] or 0) for r in rows if r["sector"] == s), sectors[s]["relReturn"]) for s in names]
            ws = [(a, b) for a, b in ws if b is not None and a > 0]
            groups[g]["relReturn"] = sum(a * b for a, b in ws) / sum(a for a, _ in ws) if ws else None
        # blended quarterly EPS for the index (reported where out, else the estimate)
        lvl_s = px.get(INDEX_LEVEL.get(etf, ""))
        level = lvl_s[-1][1] if lvl_s else None
        terms = [((r["weight"] or 0), (r["act"] if r["act"] is not None else r["est"]), r["price"], r["fx"], r["ticker"]) for r in rows]
        terms = [(a, e * fx, p, t) for a, e, p, fx, t in terms if a and e is not None and p and fx]
        cover = sum(a for a, *_ in terms)
        blended = level * sum(a * e / p for a, e, p, _ in terms) / cover if (level and cover > 0.5) else None
        part = sum(a * e / p for a, e, p, _ in terms)
        eps_top = [[t, round(a * e / p / part, 4)] for a, e, p, t in sorted(terms, key=lambda x: -abs(x[0] * x[1] / x[2]))[:3]] if blended and part > 0 else None
        rv = [x for x in results if x.get("revSurprisePct") is not None]
        total["revenueReported"] = len(rv)
        total["pctRevenueBeat"] = round(sum(1 for x in rv if x["revSurprisePct"] > 0) / len(rv) * 100, 1) if rv else None
        total["revenueSurprise"] = round(sum(x["revSurprisePct"] for x in rv) / len(rv), 2) if rv else None
        results.sort(key=lambda x: x["date"] or "", reverse=True)
        upcoming.sort(key=lambda x: (x["date"], x["time"] or ""))
        season["indices"][etf] = {"name": ix.get("name"), "source": ix.get("source"), "total": total, "groups": groups, "sectors": sectors,
                                  "blendedEps": blended, **({"epsTop": eps_top} if eps_top else {}), "weightCoverage": cover, "results": results[:600], "upcoming": upcoming[:200],
                                  "weightsAsOf": season["asOf"]}
        was = (last.get("indices") or {}).get(etf) or {}
        weighted = guard_weights(season["indices"][etf], {"weightsAsOf": last.get("asOf"), **was}, missing)
        if weighted != "own":
            print(f"[season] {etf}: share prices cover {cover:.0%} of the weight (last file {(was.get('weightCoverage') or 0):.0%}) - "
                  f"surprise and blended EPS {'kept from the last file' if weighted == 'kept' else 'left out'}")
        elif blended is not None:
            ser = hist["series"].setdefault(f"{etf}:{q['label']}", [])
            if ser and ser[-1]["date"] == today:
                ser[-1] = {"date": today, "eps": round(blended, 4)}
            else:
                ser.append({"date": today, "eps": round(blended, 4)})
        print(f"[season] {etf} {q['label']}: {total['reported']}/{total['members']} reported · beat {total['pctBeat']} · surprise {total['surprise']} · blended EPS {season['indices'][etf]['blendedEps']}")
    write(OUT / "season.json", season)
    write(OUT / "history.json", hist)
    write_calendar()
    return 0


def next_row(nx):
    """z316: + st "c" (the company set the date) / "e" (estimated), and the company's call when it is set."""
    if not nx.get("date"):
        return None
    r = {"date": nx["date"], "time": nx.get("time"), "est": num(nx.get("epsEstimate")), "st": "c" if nx.get("status") == "confirmed" else "e"}
    if nx.get("call"):
        r["call"] = nx["call"]
    if nx.get("checkedAt"):
        r["at"] = nx["checkedAt"][:10]
    return r


def _year_ago(history, day):
    """z332: the report about a year before `day` (365 days, give or take 45) - the same quarter last year."""
    from datetime import date as _date
    try:
        target = _date.fromisoformat(str(day)[:10])
    except ValueError:
        return None
    best = None
    for h in history or []:
        try:
            gap = abs((target - _date.fromisoformat(str(h.get("date"))[:10])).days - 365)
        except (TypeError, ValueError):
            continue
        if gap <= 45 and (best is None or gap < best[0]):
            best = (gap, h)
    return best[1] if best else None


def _growth(now, before):
    """Percent change; None where the base is zero or negative (a loss turning into a profit has no growth rate)."""
    now, before = num(now), num(before)
    if now is None or before is None or before <= 0:
        return None
    return round((now / before - 1) * 100, 1)


def quarter_row(history, h):
    """z332 (Opus; Collin 12-29 0841 ET 'hover to see the estimated / reported numbers for EPS and rev, and percentage
    growth'): one report's numbers for the calendar - EPS and revenue, estimated and reported, and the growth on the
    same quarter a year before. Keys are short (2,100 tickers in one file the bot reads too)."""
    ya = _year_ago(history, h.get("date"))
    r = {"d": str(h.get("date"))[:10], "e": num(h.get("epsEstimate")), "a": num(h.get("epsActual")),
         "re": num(h.get("revenueEstimate")), "r": num(h.get("revenueActual"))}
    if ya:
        r["eg"] = _growth(h.get("epsActual"), ya.get("epsActual"))
        r["rg"] = _growth(h.get("revenueActual"), ya.get("revenueActual"))
    return {k: v for k, v in r.items() if v is not None}


def write_calendar():
    """z138 - one small file the bot reads for catalysts: every ticker's next report and its record
    (beat rate and average surprise over its last 8 reports). -> data/earnings/calendar.json
    z332: + "q" - the last report's EPS / revenue, estimated and reported, with growth on a year before; next gains
    "rev" (the revenue estimate) and "eg" / "rg" (the growth the estimates imply on the same quarter a year before)."""
    out = {}
    for p in sorted(TICK.glob("*.json")):
        doc = read(p) or {}
        full = [h for h in (doc.get("history") or []) if h.get("date")]
        hist = [h for h in full if h.get("epsActual") is not None and h.get("epsEstimate") is not None][-8:]
        nx = doc.get("next") or {}
        beats = [h for h in hist if h["epsActual"] > h["epsEstimate"] + 1e-9]
        sur = [num(h.get("surprisePct")) for h in hist if num(h.get("surprisePct")) is not None]
        nrow = next_row(nx)
        if nrow:
            rev = num(nx.get("revenueEstimate"))
            if rev is not None:
                nrow["rev"] = rev
            ya = _year_ago(full, nrow["date"])
            if ya:
                for k, mine, theirs in (("eg", nx.get("epsEstimate"), ya.get("epsActual")), ("rg", nx.get("revenueEstimate"), ya.get("revenueActual"))):
                    g = _growth(mine, theirs)
                    if g is not None:
                        nrow[k] = g
        reported = [h for h in full if h.get("epsActual") is not None or h.get("revenueActual") is not None]
        out[p.stem] = {"next": nrow,
                       "beatRate": round(len(beats) / len(hist), 3) if hist else None,
                       "avgSurprise": round(sum(sur) / len(sur), 2) if sur else None, "n": len(hist),
                       "last": hist[-1]["date"] if hist else None}
        if doc.get("ccy"):
            out[p.stem]["c"] = doc["ccy"]                        # z354: these figures are not in dollars
        if reported:
            out[p.stem]["q"] = quarter_row(full, reported[-1])
    write(OUT / "calendar.json", {"asOf": now_iso(), "tickers": out})
    print(f"[season] calendar: {len(out)} tickers")


if __name__ == "__main__":
    sys.exit(main())
