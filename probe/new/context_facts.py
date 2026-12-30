#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   pipeline/context_facts.py
#  z231 - + the calendar-window fact (window, below).
#  z223 - CONTEXT FACTS: today's numbers set against history, one plain sentence each (owner 12-18: "Random but
#  important facts ... If the year ended right now, SPX will have put up its 44th best calendar return out of 70 years.
#  So, a little worse than an average year (since 1957)" - "I'd like our system to say" these).
#  Called by pipeline/market_wrap.py (doc["context"] in data/wrap/latest.json; the app's Market Wrap shows them on the
#  Daily tab as "In context"). Every sentence is built from computed numbers; a fact whose inputs are missing or fail a
#  check is left out and listed under "skipped" with the reason - nothing is ever estimated.
#
#  Inputs
#    year-end closes  config/spx_year_end.json (1956-2025, price index, last trading day of each year; source and
#                     checks in the file) - a year TRAPP2-1's daily ^GSPC has in full (2006+) is taken from the daily
#                     file instead, so the table only has to carry the years before it
#    daily closes     TRAPP2-1 data/history/^GSPC.json (from 2006-09-29), as market_wrap's Market loads it
#    the latest level market_wrap's Market.last("^GSPC"): the trends card, provisional while the session trades
#    Shiller         data/warning/series/SPXM.json (monthly averages, 1871+) - a cross-check only
#
#  Facts (kind: rule)
#    yearRank   always: the year-to-date PRICE change (latest level / last year's final close - 1) ranked against
#               every complete calendar year since 1957 (the year the S&P 500 became a 500-stock index). Rank 1 = best;
#               ties share the better rank. "If the year ended today" = the partial year is compared as if it were
#               complete. Verdict from the rank's place in the field (0 = best, 1 = worst): <= .10 one of the best ·
#               <= .35 better than average · < .45 a little better · <= .55 about average · < .65 a little worse ·
#               < .90 worse than average · else one of the worst. The mean and median year are given beside it.
#               Total return (dividends) is NOT used: no dividend series here.
#    drawdown   when the index is >= 5% below its 52-week (252-session) closing high, or at a new one: how often since
#               the daily history starts it has been this far or farther below its 52-week high
#    streak     3+ sessions up (or down) in a row: the longest such streak since <date>
#    bigDay     the latest session's move when no move as large in the same direction happened in the previous 63
#               sessions: "the biggest one-day gain since <date>"
#    volatility 21-session realised volatility (daily log returns, annualised by sqrt(252)) when it sits in the top
#               or bottom fifth of every 21-session stretch in the daily history
#    window     z231 (owner 12-18: Collin's 1930 Christmas-week stat - "I think this is a good direction for facts in
#               our system"): this week's run of 3+ sessions in the same direction (e.g. up Wednesday, Thursday and
#               Friday) with a move of 2% or more, set against the same weekdays in every week of the same calendar
#               month in earlier years. A week matches when those weekdays were consecutive sessions, all moved the
#               same way and the move from the close before them was at least as big (in whole percent, as the
#               owner's stat put it: "+5%"). Shown only when no earlier year, or just one, matches, and only with
#               10+ earlier years of that month in the daily history (since 2006: "since at least 2006", never more).
#  Checks (they ride into the wrap's Checks tab and the Review feed like any wrap check)
#    context.yearend.daily     the table vs TRAPP2-1's daily year-end closes (2006+), 0.05 % tolerance
#    context.yearend.shiller   the table vs Shiller's December average, 10 % tolerance (a year-end close and a
#                              monthly average differ; 1991's December rally is the largest gap since 1956, 7.4 %)
#    context.facts             ok when every always-on fact was built
# ============================================================
import functools
import json
import math
import statistics
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ontime  # noqa: E402  - the repo's NYSE calendar: a pair of closes with a session missing between them is a hole

ROOT = Path(__file__).resolve().parent.parent
REF_PATH = ROOT / "config" / "spx_year_end.json"
FIRST_YEAR = 1957
TOL_DAILY = 0.0005
TOL_SHILLER = 0.10
DD_MIN = -0.05
STREAK_MIN = 3
BIGDAY_LOOKBACK = 63
VOL_WIN = 21
VOL_EDGE = 0.20
HIGH_WIN = 252
WIN_MIN = 3                                       # z231: sessions in this week's run
WIN_MOVE_MIN = 0.02                               # z231: the run's move, from the close before it
WIN_MAX_MATCH = 1                                 # z231: shown when 0 or 1 earlier weeks match
WIN_MIN_YEARS = 10                                # z231: earlier years of the month in the daily history
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def _d(s):
    return date.fromisoformat(str(s)[:10])


def dlab(d):
    return f"{d:%b} {d.day}, {d.year}"


def mlab(d):
    return f"{d:%b} {d.year}"


def ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def spct(x, nd=2):
    return f"{x * 100:+.{nd}f}%"


def apct(x, nd=2):
    return f"{abs(x) * 100:.{nd}f}%"


def level(x):
    return f"{x:,.2f}"


def load_reference(path=REF_PATH):
    try:
        doc = json.loads(Path(path).read_text())
        return {int(y): float(v) for y, v in (doc.get("closes") or {}).items() if float(v) > 0}
    except Exception:                                   # noqa: BLE001 - a missing table only skips the year rank
        return {}


def year_ends_from_daily(daily, through_year):
    """{year: (date, close)} for complete years in the daily file: the year is over (< through_year) and the file has
    its last week of December (a year that starts mid-file, 2006, still has a true last close)."""
    out = {}
    for iso in sorted(daily):
        d = _d(iso)
        if d.year < through_year:
            out[d.year] = (d, daily[iso])
    return {y: v for y, v in out.items() if v[0] >= date(y, 12, 24)}


def december_average(spxm):
    out = {}
    for row in spxm or []:
        try:
            iso, v = row[0], float(row[1])
        except (TypeError, ValueError, IndexError):
            continue
        if str(iso)[5:7] == "12" and v > 0:
            out[int(str(iso)[:4])] = v
    return out


def verdict(rank, n):
    pos = (rank - 1) / (n - 1) if n > 1 else 0.5
    for cut, word in ((0.10, "one of the best years"), (0.35, "a better-than-average year")):
        if pos <= cut:
            return word, pos
    if pos < 0.45:
        return "a little better than an average year", pos
    if pos <= 0.55:
        return "about an average year", pos
    if pos < 0.65:
        return "a little worse than an average year", pos
    if pos < 0.90:
        return "a worse-than-average year", pos
    return "one of the worst years", pos


# ------------------------------------------------------------------------------------------------ the facts ---
def year_rank(closes, S, lvl, provisional):
    y = S.year
    need = [k for k in range(FIRST_YEAR - 1, y) if k not in closes]
    if need:
        return None, f"no year-end close for {', '.join(map(str, need[:6]))}{' ...' if len(need) > 6 else ''}"
    rets = {k: closes[k] / closes[k - 1] - 1 for k in range(FIRST_YEAR, y)}
    cur = lvl / closes[y - 1] - 1
    better = sum(1 for r in rets.values() if r > cur)
    beats = sum(1 for r in rets.values() if r < cur)
    n = len(rets) + 1
    rank = better + 1
    word, pos = verdict(rank, n)
    mean, med = statistics.mean(rets.values()), statistics.median(rets.values())
    best = max(rets, key=rets.get)
    worst = min(rets, key=rets.get)
    tail = (f" (at {level(lvl)}, provisional while the session trades)" if provisional else f" (at the {dlab(S)} close, {level(lvl)})")
    text = (f"If the year ended today, the S&P 500's {spct(cur)} year-to-date would rank {ordinal(rank)} best of {n} "
            f"calendar years since {FIRST_YEAR} - {word}. The average year since {FIRST_YEAR} gained {spct(mean)}, the "
            f"median year {spct(med)}{tail}.")
    return {"id": "spx.yearRank", "kind": "yearRank", "sym": "^GSPC", "text": text, "provisional": provisional,
            "values": {"ytd": round(cur * 100, 3), "rank": rank, "of": n, "beats": beats, "position": round(pos, 4),
                       "verdict": word, "meanYear": round(mean * 100, 3), "medianYear": round(med * 100, 3),
                       "priorClose": closes[y - 1], "level": round(lvl, 4), "best": [best, round(rets[best] * 100, 2)],
                       "worst": [worst, round(rets[worst] * 100, 2)]},
            "basis": f"price index (no dividends), year-end close to year-end close, {FIRST_YEAR}-{y - 1} complete years; "
                     f"{y} = latest level / {y - 1} final close"}, None


def _series(daily, S, lvl):
    pts = sorted((_d(k), v) for k, v in daily.items() if _d(k) < S)
    pts.append((S, lvl))
    return pts


def drawdown(pts, provisional):
    if len(pts) < HIGH_WIN * 2:
        return None, f"only {len(pts)} daily closes (need {HIGH_WIN * 2})"
    vals = [v for _, v in pts]
    dds = []
    for i in range(HIGH_WIN - 1, len(vals)):
        hi = max(vals[i - HIGH_WIN + 1:i + 1])
        dds.append(vals[i] / hi - 1)
    cur = dds[-1]
    win = pts[-HIGH_WIN:]
    hd, hv = max(win, key=lambda p: p[1])
    since = pts[HIGH_WIN - 1][0]
    hist = dds[:-1]
    if cur >= 0:
        text = (f"The S&P 500 closed at a 52-week high{' (provisional)' if provisional else ''}, "
                f"{level(pts[-1][1])}.")
        return {"id": "spx.drawdown", "kind": "drawdown", "sym": "^GSPC", "text": text, "provisional": provisional,
                "values": {"fromHigh": 0.0, "high": round(hv, 4), "highDate": hd.isoformat()},
                "basis": f"{HIGH_WIN}-session closing high, daily closes since {pts[0][0].isoformat()}"}, None
    if cur > DD_MIN:
        return None, f"{apct(cur)} below the 52-week high (shown from {apct(DD_MIN, 0)})"
    share = sum(1 for x in hist if x <= cur) / len(hist)
    text = (f"The S&P 500 is {apct(cur)} below its 52-week closing high ({level(hv)} on {dlab(hd)}){' (provisional)' if provisional else ''}. "
            f"Since {mlab(since)} it has been this far or farther below its 52-week high on {share * 100:.0f}% of trading days.")
    return {"id": "spx.drawdown", "kind": "drawdown", "sym": "^GSPC", "text": text, "provisional": provisional,
            "values": {"fromHigh": round(cur * 100, 3), "high": round(hv, 4), "highDate": hd.isoformat(),
                       "shareOfDays": round(share * 100, 2), "days": len(hist)},
            "basis": f"{HIGH_WIN}-session closing high; days from {since.isoformat()} (the first with a full year behind it)"}, None


def _joined(pts):
    """ok[i] (i >= 1): pts[i - 1] and pts[i] are consecutive NYSE sessions. A hole in the daily file (a missing
    session) breaks streaks and is never read as one day's move. (Unscheduled closures the calendar doesn't know -
    e.g. 2012-10-29/30 - also read as holes: that only ever breaks a run, it never makes one.)"""
    ok, td = [False], functools.lru_cache(maxsize=None)(ontime.trading_day)
    for i in range(1, len(pts)):
        d, good = pts[i - 1][0] + timedelta(days=1), True
        while d < pts[i][0]:
            if td(d):
                good = False
                break
            d += timedelta(days=1)
        ok.append(good)
    return ok


def _runs(pts, ok):
    """[(end_index, length, sign)] of consecutive same-sign daily changes; a flat day or a hole breaks a run."""
    runs, n, sg = [], 0, 0
    for i in range(1, len(pts)):
        c = pts[i][1] - pts[i - 1][1] if ok[i] else 0
        s = (c > 0) - (c < 0)
        if s and s == sg:
            n += 1
        else:
            if n:
                runs.append((i - 1, n, sg))
            n, sg = (1, s) if s else (0, 0)
    if n:
        runs.append((len(pts) - 1, n, sg))
    return runs


def streak(pts, provisional):
    if len(pts) < HIGH_WIN:
        return None, f"only {len(pts)} daily closes (need {HIGH_WIN})"
    ok = _joined(pts)
    runs = _runs(pts, ok)
    if not ok[-1]:
        return None, "a session is missing before the latest one"
    if not runs or runs[-1][0] != len(pts) - 1:
        return None, "the latest session was flat"
    _, n, sg = runs[-1]
    if n < STREAK_MIN:
        return None, f"{n}-session streak (shown from {STREAK_MIN})"
    word = "risen" if sg > 0 else "fallen"
    kind = "winning" if sg > 0 else "losing"
    prior = [r for r in runs[:-1] if r[2] == sg and r[1] >= n]
    start_val = pts[-1 - n][1]
    move = pts[-1][1] / start_val - 1
    if prior:
        e, m, _ = prior[-1]
        tail = f"the longest {kind} streak since {dlab(pts[e][0])} ({m} sessions)"
        since = pts[e][0].isoformat()
    else:
        tail = f"the longest {kind} streak in the daily history since {mlab(pts[0][0])}"
        since = None
    text = (f"The S&P 500 has {word} {n} sessions in a row ({spct(move)}){' (provisional)' if provisional else ''}, {tail}.")
    return {"id": "spx.streak", "kind": "streak", "sym": "^GSPC", "text": text, "provisional": provisional,
            "values": {"sessions": n, "direction": "up" if sg > 0 else "down", "move": round(move * 100, 3), "since": since},
            "basis": f"consecutive daily closes, daily history since {pts[0][0].isoformat()}"}, None


def big_day(pts, provisional):
    if len(pts) < HIGH_WIN:
        return None, f"only {len(pts)} daily closes (need {HIGH_WIN})"
    ok = _joined(pts)
    if not ok[-1]:
        return None, "a session is missing before the latest one"
    ch = [(pts[i][0], pts[i][1] / pts[i - 1][1] - 1) for i in range(1, len(pts)) if ok[i]]
    d, c = ch[-1]
    if c == 0:
        return None, "flat session"
    hit = next((i for i in range(len(ch) - 2, -1, -1) if (ch[i][1] >= c if c > 0 else ch[i][1] <= c)), None)
    prior = [ch[hit]] if hit is not None else []
    gap = (len(ch) - 1 - hit) if hit is not None else None
    if gap is not None and gap <= BIGDAY_LOOKBACK:
        return None, f"a {spct(c)} day; a larger one {gap} sessions ago"
    kind = "gain" if c > 0 else "drop"
    if prior:
        pd, pv = prior[-1]
        tail = f"the biggest one-day {kind} since {dlab(pd)} ({spct(pv)})"
    else:
        tail = f"the biggest one-day {kind} in the daily history since {mlab(pts[0][0])}"
    text = f"The S&P 500's {spct(c)} on {d:%a} {dlab(d)}{' (provisional)' if provisional else ''} was {tail}."
    return {"id": "spx.bigDay", "kind": "bigDay", "sym": "^GSPC", "text": text, "provisional": provisional,
            "values": {"date": d.isoformat(), "chg": round(c * 100, 3), "since": prior[-1][0].isoformat() if prior else None},
            "basis": f"close-to-close daily change, daily history since {pts[0][0].isoformat()}"}, None


def volatility(pts, provisional):
    if len(pts) < HIGH_WIN * 2:
        return None, f"only {len(pts)} daily closes (need {HIGH_WIN * 2})"
    ok = _joined(pts)
    if not all(ok[-VOL_WIN:]):
        return None, f"a session is missing in the last {VOL_WIN}"
    lr = [math.log(pts[i][1] / pts[i - 1][1]) for i in range(1, len(pts)) if ok[i]]
    vols = []
    for i in range(VOL_WIN - 1, len(lr)):         # sample stdev of each 21-return window (statistics.stdev is ~50x slower)
        w = lr[i - VOL_WIN + 1:i + 1]
        m = sum(w) / VOL_WIN
        vols.append(math.sqrt(sum((x - m) ** 2 for x in w) / (VOL_WIN - 1)) * math.sqrt(252))
    cur, hist = vols[-1], vols[:-1]
    below = sum(1 for v in hist if v < cur) / len(hist)
    if VOL_EDGE < below < 1 - VOL_EDGE:
        return None, f"volatility at the {below * 100:.0f}th percentile (shown in the top or bottom fifth)"
    side = (f"higher than {below * 100:.0f}%" if below >= 0.5 else f"lower than {(1 - below) * 100:.0f}%")
    text = (f"Over the last {VOL_WIN} sessions the S&P 500's daily moves annualise to {cur * 100:.1f}% volatility"
            f"{' (provisional)' if provisional else ''}, {side} of {VOL_WIN}-session stretches since {mlab(pts[0][0])}.")
    return {"id": "spx.volatility", "kind": "volatility", "sym": "^GSPC", "text": text, "provisional": provisional,
            "values": {"vol": round(cur * 100, 2), "percentile": round(below * 100, 2), "windows": len(hist)},
            "basis": f"{VOL_WIN}-session stdev of daily log returns x sqrt(252), daily history since {pts[0][0].isoformat()}"}, None


def _and(xs):
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def window(pts, provisional):
    """z231: this week's same-direction run against the same weekdays in the same calendar month in earlier years."""
    if len(pts) < HIGH_WIN:
        return None, f"only {len(pts)} daily closes (need {HIGH_WIN})"
    ok = _joined(pts)
    S = pts[-1][0]
    wk = S.isocalendar()[:2]
    if not ok[-1]:
        return None, "a session is missing before the latest one"
    sg = (pts[-1][1] > pts[-2][1]) - (pts[-1][1] < pts[-2][1])
    if not sg:
        return None, "the latest session was flat"
    n = 0                                          # this week's run, ending today
    while (n < len(pts) - 1 and ok[len(pts) - 1 - n] and pts[len(pts) - 1 - n][0].isocalendar()[:2] == wk
           and ((pts[-1 - n][1] > pts[-2 - n][1]) - (pts[-1 - n][1] < pts[-2 - n][1])) == sg):
        n += 1
    if n < WIN_MIN:
        return None, f"{n}-session run this week (shown from {WIN_MIN})"
    move = pts[-1][1] / pts[-1 - n][1] - 1
    bar = math.floor(abs(move) * 100 + 1e-9) / 100   # whole percent, as the owner's stat ("+5%")
    if bar < WIN_MOVE_MIN:
        return None, f"a {spct(move)} run (shown from {WIN_MOVE_MIN * 100:.0f}%)"
    pat = [pts[len(pts) - n + k][0].weekday() for k in range(n)]
    years = sorted({d.year for d, _ in pts[:-n] if d.month == S.month and d.year < S.year})
    if len(years) < WIN_MIN_YEARS:
        return None, f"only {len(years)} earlier {S:%B}s in the daily history (need {WIN_MIN_YEARS})"
    hits = []
    for i in range(1, len(pts) - n):
        d0 = pts[i][0]
        if d0.year >= S.year or d0.month != S.month or d0.weekday() != pat[0] or i + n > len(pts) - n:
            continue
        w0, good = d0.isocalendar()[:2], True
        for k in range(n):
            d, c = pts[i + k][0], pts[i + k][1] - pts[i + k - 1][1]
            if not ok[i + k] or d.weekday() != pat[k] or d.isocalendar()[:2] != w0 or (c > 0) - (c < 0) != sg:
                good = False
                break
        if not good:
            continue
        m = pts[i + n - 1][1] / pts[i - 1][1] - 1
        if (m >= bar) if sg > 0 else (m <= -bar):
            hits.append((d0, m))
    if len(hits) > WIN_MAX_MATCH:
        return None, f"{len(hits)} earlier {S:%B} weeks match (shown at {WIN_MAX_MATCH} or fewer)"
    names = _and([DAYS[x] for x in pat])
    word, gl = ("rose", "a gain") if sg > 0 else ("fell", "a loss")
    lead = (f"The S&P 500 {word} {names} this week for {spct(move)}{' (provisional)' if provisional else ''}")
    crit = f"{names} all {'up' if sg > 0 else 'down'} with {gl} of {bar * 100:.0f}% or more"
    if not hits:
        tail = f"no {S:%B} week since {years[0]} (as far back as the daily history goes) had {crit}"
    else:
        d0, m = hits[0]
        tail = (f"only one other {S:%B} week since {years[0]} (as far back as the daily history goes) had {crit}: "
                f"the one starting {d0:%a} {dlab(d0)} ({spct(m)})")
    text = f"{lead} - {tail}."
    return {"id": "spx.window", "kind": "window", "sym": "^GSPC", "text": text, "provisional": provisional,
            "values": {"sessions": n, "days": [DAYS[x] for x in pat], "direction": "up" if sg > 0 else "down",
                       "move": round(move * 100, 3), "bar": round(bar * 100), "month": S.month,
                       "years": len(years), "since": years[0],
                       "matches": [{"start": d.isoformat(), "move": round(m * 100, 3)} for d, m in hits]},
            "basis": (f"the same weekdays in every {S:%B} week {years[0]}-{years[-1]}: consecutive sessions, all "
                      f"{'up' if sg > 0 else 'down'}, move from the close before >= {bar * 100:.0f}% (whole percent); "
                      f"price index, daily history since {pts[0][0].isoformat()}")}, None


# ------------------------------------------------------------------------------------------------- the block ---
def build(S, lvl, provisional, daily, spxm=None, ref=None):
    """The wrap's "context" block. S: the latest session (date); lvl: the S&P 500 there (None -> the daily file's last
    close); daily: {iso: close} final closes; spxm: Shiller monthly [[iso, value]]; ref: {year: close} (None -> the
    config table)."""
    ref = load_reference() if ref is None else ref
    daily = {k: float(v) for k, v in (daily or {}).items() if v}
    checks, facts, skipped = [], [], []
    if lvl is None and daily:
        last = max(daily)
        if _d(last) == S:
            lvl, provisional = daily[last], False
    if lvl is None:
        return {"facts": [], "skipped": [{"kind": "all", "why": f"no S&P 500 level for {S.isoformat()}"}],
                "checks": [{"id": "context.facts", "sev": "error", "title": "Context facts: no S&P 500 level for the session",
                            "detail": "Neither the trends card nor TRAPP2-1's daily ^GSPC has the latest session."}]}

    # year-end closes: the table, then the daily file's complete years
    closes = dict(ref)
    dye = year_ends_from_daily(daily, S.year)
    bad = []
    for y, (d, c) in sorted(dye.items()):
        if y in ref and abs(c / ref[y] - 1) > TOL_DAILY:
            bad.append(f"{y}: table {level(ref[y])} vs daily {level(c)} ({d.isoformat()})")
        closes[y] = c
    both = sorted(set(ref) & set(dye))
    if bad:
        checks.append({"id": "context.yearend.daily", "sev": "error",
                       "title": f"Context facts: {len(bad)} year-end close(s) in config/spx_year_end.json disagree with TRAPP2-1's daily ^GSPC",
                       "detail": "; ".join(bad[:6]) + ". The daily close is used; the year rank is left out while any differs by more than 1%.",
                       "fix": "Correct the table (or the daily file) so the two agree."})
    elif both:
        checks.append({"id": "context.yearend.daily", "sev": "ok",
                       "title": f"Context facts: year-end closes {both[0]}-{both[-1]} agree with TRAPP2-1's daily ^GSPC (within {TOL_DAILY * 100:.2f}%)",
                       "detail": ""})
    big_gap = any(abs(c / ref[y] - 1) > 0.01 for y, (d, c) in dye.items() if y in ref)
    dec = december_average(spxm)
    far = [f"{y}: close {level(c)} vs December average {level(dec[y])}" for y, c in sorted(ref.items())
           if y in dec and abs(c / dec[y] - 1) > TOL_SHILLER]
    if far:
        checks.append({"id": "context.yearend.shiller", "sev": "error",
                       "title": f"Context facts: {len(far)} year-end close(s) are more than {TOL_SHILLER * 100:.0f}% from Shiller's December average",
                       "detail": "; ".join(far[:6]) + ". The year rank is left out until this is resolved.",
                       "fix": "Check those years in config/spx_year_end.json against a second source."})
    elif dec:
        n = sum(1 for y in ref if y in dec)
        checks.append({"id": "context.yearend.shiller", "sev": "ok",
                       "title": f"Context facts: {n} year-end closes within {TOL_SHILLER * 100:.0f}% of Shiller's December average",
                       "detail": ""})

    if far or big_gap:
        skipped.append({"kind": "yearRank", "why": "year-end closes failed a check (see Checks)"})
    else:
        f, why = year_rank(closes, S, lvl, provisional)
        (facts.append(f) if f else skipped.append({"kind": "yearRank", "why": why}))

    pts = _series(daily, S, lvl)
    for kind, fn in (("drawdown", drawdown), ("streak", streak), ("bigDay", big_day), ("volatility", volatility),
                     ("window", window)):
        if len(pts) < 2:
            skipped.append({"kind": kind, "why": "no daily ^GSPC history"})
            continue
        try:
            f, why = fn(pts, provisional)
        except Exception as e:                        # noqa: BLE001 - one fact never stops the others
            f, why = None, f"{type(e).__name__}: {e}"
        (facts.append(f) if f else skipped.append({"kind": kind, "why": why}))

    if any(f["kind"] == "yearRank" for f in facts):
        checks.append({"id": "context.facts", "sev": "ok", "title": f"Context facts: {len(facts)} built from computed data",
                       "detail": ""})
    else:
        checks.append({"id": "context.facts", "sev": "error", "title": "Context facts: the S&P 500 year rank was not built",
                       "detail": next((s["why"] for s in skipped if s["kind"] == "yearRank"), "")})
    return {"asOf": S.isoformat(), "level": round(lvl, 4), "provisional": provisional, "facts": facts, "skipped": skipped,
            "checks": checks,
            "sources": {"yearEnd": "config/spx_year_end.json " + (f"{min(ref)}-{max(ref)}" if ref else "(missing)")
                                   + (f" + TRAPP2-1 daily ^GSPC {min(dye)}-{max(dye)}" if dye else ""),
                        "daily": f"TRAPP2-1 data/history/^GSPC.json {min(daily)} .. {max(daily)}" if daily else "missing",
                        "crossCheck": "data/warning/series/SPXM.json (Shiller monthly)" if dec else "missing"}}
