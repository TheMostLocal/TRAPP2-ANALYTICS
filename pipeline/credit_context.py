#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   pipeline/credit_context.py
#
#  z247 - CREDIT SPREADS, SHOWN AND CONSIDERED - AS CONTEXT, NOT A DRIVER. Build order #7 (TRAPP2-FIRM STATUS §1r entry
#  8). Owner 12-19: "Just concerned about the credit spread ... It's somewhat of doomer statistics but needs to be
#  considered and shown". Owner 12-21 (entry 11): "doomer energy is not really great to have throughout any of the
#  project ... The real problem is when banks + fed show weakness and that's when a recession seems to occur." So every
#  number here is set against what usually happened, both ways, and beside the banks and the Fed - never alone.
#
#  In (this repo, no network): data/warning/series/{BAMLH0A0HYM2, BAA10Y, BAA10YM, USREC, FEDFUNDS, T10Y3M, DRTSCILM,
#      DRTSCIS, DRALACBS}.json (warning_series.py, FRED), data/history_long/GSPC.json (z235: the S&P 500's daily closes
#      since 1928), data/warning/signals.json (the early-warning engine's lender and loss-data pillars, z196).
#  Out: data/derived/credit_context.json - rewritten only when something other than its clock changed. The Market Wrap
#      makes its "credit" In-context sentence from it (wrap_fact); the app's Credit page shows it (TRAPP2-Frontend
#      credit.js, "Credit in context"); transitions.py puts the high-yield band in the prediction table.
#
#  A CREDIT-STRESS EPISODE (one rule, three series):
#    the spread is at least W above its own low of the trailing window -> an episode starts; it ends when the gap to
#    the (rolling) low falls below W / 2. A start within 30 days of the previous episode's end is a RE-TRIGGER
#    (SentimenTrader's word for it in Collin's 12-19 screenshot; their own definition was not seen).
#      hy    ICE BofA high-yield OAS, daily - W = 1.00 pt (100 bp) over 126 sessions. FRED keeps ~3 years (ICE's
#            licence), so this series says what is happening NOW; it is too short to say what usually follows.
#      baa   Moody's Baa yield minus the 10-year Treasury, daily since 1986 - W = 0.50 pt over 126 sessions. The history.
#      baaM  the same spread, monthly since 1953 - W = 0.50 pt over 6 months. The long check (1957, 1970, 1973-75 ...).
#  WHAT FOLLOWED (baa and baaM): the S&P 500's price change 3, 6 and 12 months after each episode's start (the first
#  close on or after the start; the first close on or after the target day, within a week), against the same change
#  from EVERY trading day in the same span - the base rate. Also: NBER recession months in the 12 months after (split
#  into "already in one at the start" and "a new one"), and a 20 % fall within 12 months - each with its base rate.
#  BANKS + FED (entry 11): the early-warning engine's lender and loss-data pillars (0-100; 75+ is its "elevated"), the
#  loan officers' net tightening, all-loan delinquencies, the fed funds rate and its 12-month change, the 10y - 3m curve.
#  banksWeak = the lender or loss-data pillar at 75+. What counts as FED weakness is not defined here - shown, not
#  judged (Collin's call; STATUS §1r z247).
#  THE WRAP'S SENTENCE (wrap_fact): only while an hy or baa episode is on, or the high-yield spread sits at its
#  tightest in a year; else the wrap lists it under "skipped" with the reason.
#  The bot and QUANT do not read this file: context, not a driver (§1d's rules are untouched).
#
#  z248 - FED WEAKNESS, by the books and the professionals (Collin 12-22 0946 ET: "Use your best judgement of books and
#  professionals to determine fed weakness"). The Fed is WEAK when it is pushed into crisis mode - any of:
#    fast cuts        the fed funds rate (monthly average) down 1.00 pt or more within 6 months. Jumbo and emergency
#                     cuts are the "crash cart": the inter-meeting cuts of 1998, 2001 (3), 2007-08 and 2020 came with
#                     stress, and an emergency cut has usually led to more easing. (The 75 bp "insurance" cuts of 1998
#                     and 2019 stay under the bar.)
#    bull-steepening  the 10y - 3m curve was inverted in the last 12 months and is back at or above zero while the
#    un-inversion     3-month bill fell 0.50 pt or more in 3 months - short rates falling as the Fed cuts into weakness.
#                     The inversion warns early; the un-inversion has come within about a year of recessions (in each of
#                     the last eight it was a bull steepening).
#    emergency        the discount window's primary credit (H.4.1, WLCFLPCL) at $25 billion or more - the lender of last
#    lending          resort in use (Bagehot; 2008, 2020, March 2023). Weekly since 2003; live read only.
#  Out of room (fed funds at 0.50 % or less: the main lever spent - Dalio: depressions come when rates are already near
#  zero) is shown as context, not counted: on its own it sits mostly in recoveries.
#  BANKS are weak when loan officers report a net 20 % or more tightening business-loan standards (large / mid firms;
#  the Fed: substantial net tightening came before and during the 2001 and 2008-09 recessions) or the early-warning
#  lender / loss pillar is at 75+.
#  THE EVIDENCE (evidence): every month since 1955 (banks since 1990, when the survey starts), each sign judged with the
#  data published by then (monthly series one month late), against NBER recessions: how often a recession was under way
#  or began within 12 months when the sign was on vs every month, how many recessions it flagged (an on-month from 12
#  months before the peak to 3 after) and how early, and its false alarms. Banks + Fed TOGETHER is entry 11's signal.
# ============================================================
import bisect
import json
import statistics
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

BUILD = "z250"
SCHEMA = "valuatio-credit-context/v1"
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "derived" / "credit_context.json"
SER = "data/warning/series/"
INPUTS = {
    "hy": SER + "BAMLH0A0HYM2.json", "baa": SER + "BAA10Y.json", "baaM": SER + "BAA10YM.json", "usrec": SER + "USREC.json",
    "fedfunds": SER + "FEDFUNDS.json", "curve": SER + "T10Y3M.json", "sloos": SER + "DRTSCILM.json",
    "sloosSmall": SER + "DRTSCIS.json", "dq": SER + "DRALACBS.json", "spx": "data/history_long/GSPC.json",
    "signals": "data/warning/signals.json",
    # z248 - the Fed
    "bill": SER + "DTB3.json", "gs10": SER + "GS10.json", "billM": SER + "TB3MS.json", "lending": SER + "WLCFLPCL.json",
}
RULES = {
    "hy": {"label": "High-yield spread (ICE BofA option-adjusted, via FRED)", "unit": "%", "window": 126, "widen": 1.00,
           "step": "session", "windowLabel": "6-month"},
    "baa": {"label": "Baa spread over the 10-year Treasury (Moody's, daily since 1986)", "unit": "pts", "window": 126,
            "widen": 0.50, "step": "session", "windowLabel": "6-month"},
    "baaM": {"label": "Baa spread over the 10-year Treasury (monthly since 1953)", "unit": "pts", "window": 6, "widen": 0.50,
             "step": "month", "windowLabel": "6-month"},
}
RETRIGGER_DAYS = 30
HORIZONS = (("3m", 91), ("6m", 182), ("12m", 365))
FWD_SLACK_DAYS = 7                     # the close for a target day: the first one on or after it, within a week
DD_LIMIT = -0.20                       # "a 20 % fall": the lowest close within 12 months at least 20 % under the start
BANK_WEAK = 75                         # warning_signals.LEVELS: 75+ is "elevated"
BANK_SLOOS = 20.0                      # z248: net % of loan officers tightening C&I standards (large / mid firms)
FED = {"cutPts": 1.00, "cutMonths": 6, "invertDays": 365, "billDropPts": 0.50, "billDays": 91, "invertMonths": 12,
       "lendingM": 25000.0, "zlb": 0.50}
FED_SOURCES = [
    "Emergency (inter-meeting) cuts: Oct 1998, Jan / Apr / Sep 2001, Aug 2007 (discount rate), Jan and Oct 2008, Mar 2020 - "
    "an emergency cut has usually been followed by more easing (Refinitiv / Reuters, 2020).",
    "Yield-curve un-inversions have been bull steepeners in each of the last eight recessions, short yields falling as the "
    "Fed cut into stress (Reuters, 2024); the un-inversion has come within about a year of the last three (Commonwealth, 2024).",
    "Loan officers' net tightening was substantial before and during the 2001 and 2008-09 recessions (Federal Reserve / FRED).",
    "The lender of last resort: discount-window primary credit (H.4.1) - Bagehot's Lombard Street; 2008, 2020, March 2023.",
    "Out of room: depressions follow when rates have already been pushed to near zero (Dalio, Principles for Navigating Big "
    "Debt Crises).",
]
HY_BANDS = ((300, "tight"), (450, "normal"), (650, "wide"), (900, "stressed"))   # bp - as the app's Credit page (z132)
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


# ---------------------------------------------------------------------------------------------------- helpers ---
def _d(s):
    try:
        return date.fromisoformat(str(s)[:10])
    except Exception:                                   # noqa: BLE001
        return None


def dlab(s, year=True):
    d = _d(s)
    if not d:
        return str(s)
    return f"{MONTHS[d.month - 1]} {d.day}" + (f", {d.year}" if year else "")


def mlab(s):
    d = _d(s)
    return f"{MONTHS[d.month - 1]} {d.year}" if d else str(s)


def pct(x, nd=1, sign=True):
    if x is None:
        return "-"
    v = x * 100
    return (f"{v:+.{nd}f}%" if sign else f"{v:.{nd}f}%")


def load_obs(doc):
    """[(YYYY-MM-DD, float)] from a warning_series file ({obs: [[date, value], ...]}): sorted, one per date, numbers only."""
    out = {}
    for o in (doc or {}).get("obs") or []:
        try:
            d, v = str(o[0])[:10], float(o[1])
        except (TypeError, ValueError, IndexError):
            continue
        if _d(d) and v == v:
            out[d] = v
    return sorted(out.items())


def spx_closes(doc):
    """[(YYYY-MM-DD, close)] from data/history_long/GSPC.json (cols: date, open, high, low, close, volume, hl)."""
    cols = (doc or {}).get("cols") or ["date", "open", "high", "low", "close", "volume", "hl"]
    try:
        ci = cols.index("close")
    except ValueError:
        ci = 4
    out = []
    for r in (doc or {}).get("rows") or []:
        try:
            c = float(r[ci])
        except (TypeError, ValueError, IndexError):
            continue
        if c > 0 and _d(r[0]):
            out.append((str(r[0])[:10], c))
    out.sort()
    return out


def hy_band(pct_value):
    if pct_value is None:
        return None
    bp = pct_value * 100
    for lim, name in HY_BANDS:
        if bp < lim:
            return name
    return "distressed"


# ---------------------------------------------------------------------------------------------------- episodes ---
def rolling_low(obs, window):
    """lows[i] = (date, value) of the lowest value in obs[i - window + 1 .. i] (the latest date wins a tie)."""
    from collections import deque
    dq, lows = deque(), []
    for i, (_, v) in enumerate(obs):
        while dq and dq[0] <= i - window:
            dq.popleft()
        while dq and obs[dq[-1]][1] >= v:
            dq.pop()
        dq.append(i)
        lows.append(obs[dq[0]])
    return lows


def episodes(obs, window, widen):
    """Credit-stress episodes (see the header): [{start, startValue, low{date, value}, peak{date, value}, end, retrigger,
    days}] - end None while it is on. Nothing before the first full window."""
    lows = rolling_low(obs, window)
    eps, cur = [], None
    for i, (d, v) in enumerate(obs):
        if i < window - 1:
            continue
        lo = lows[i]
        gap = v - lo[1]
        if cur is None:
            if gap >= widen - 1e-9:
                cur = {"start": d, "startValue": v, "low": {"date": lo[0], "value": lo[1]}, "peak": {"date": d, "value": v}}
        else:
            if v > cur["peak"]["value"]:
                cur["peak"] = {"date": d, "value": v}
            if gap < widen / 2 - 1e-9:
                cur["end"] = d
                eps.append(cur)
                cur = None
    if cur:
        cur["end"] = None
        eps.append(cur)
    prev_end = None
    for e in eps:
        e["retrigger"] = bool(prev_end and (_d(e["start"]) - _d(prev_end)).days <= RETRIGGER_DAYS)
        e["days"] = ((_d(e["end"]) if e["end"] else _d(obs[-1][0])) - _d(e["start"])).days
        prev_end = e["end"]
    return eps


def widest_since(obs, i):
    """The latest earlier observation at or above obs[i] - None when obs[i] is the widest in the series so far."""
    v = obs[i][1]
    for j in range(i - 1, -1, -1):
        if obs[j][1] >= v - 1e-12:
            return {"date": obs[j][0], "value": obs[j][1]}
    return None


def tightest_since(obs, i):
    v = obs[i][1]
    for j in range(i - 1, -1, -1):
        if obs[j][1] <= v + 1e-12:
            return {"date": obs[j][0], "value": obs[j][1]}
    return None


def change_back(obs, days):
    """The latest value minus the value on or before `days` calendar days earlier (None without one)."""
    if not obs:
        return None
    t = (_d(obs[-1][0]) - timedelta(days=days)).isoformat()
    k = bisect.bisect_right([d for d, _ in obs], t) - 1
    return None if k < 0 else round(obs[-1][1] - obs[k][1], 4)


def series_read(obs, rule):
    """Where the spread stands now: level, gap to its rolling low, changes, its share of days at or below, the recent
    peak and what it was the widest since, and the episode it is in (if any)."""
    if len(obs) < 2:
        return None
    i = len(obs) - 1
    lows = rolling_low(obs, rule["window"])
    lo = lows[-1]
    look = obs[-21:] if rule["step"] == "session" else obs[-3:]
    pk_i = max(range(len(obs) - len(look), len(obs)), key=lambda k: (obs[k][1], k))
    eps = episodes(obs, rule["window"], rule["widen"])
    on = eps[-1] if eps and eps[-1]["end"] is None else None
    vals = [v for _, v in obs]
    read = {"date": obs[i][0], "value": obs[i][1], "first": obs[0][0], "n": len(obs),
            "low": {"date": lo[0], "value": lo[1]}, "gap": round(obs[i][1] - lo[1], 4),
            "chg1m": change_back(obs, 30), "chg3m": change_back(obs, 91),
            "shareAtOrBelow": round(sum(1 for x in vals if x <= obs[i][1] + 1e-12) / len(vals), 4),
            "recentPeak": {"date": obs[pk_i][0], "value": obs[pk_i][1], "widestSince": widest_since(obs, pk_i)},
            "widestSince": widest_since(obs, i), "tightestSince": tightest_since(obs, i),
            "episode": on, "episodes": len(eps), "retriggers": sum(1 for e in eps if e["retrigger"])}
    return read, eps


# -------------------------------------------------------------------------------------------- what followed ---
class Spx:
    def __init__(self, closes):
        self.rows = closes
        self.dates = [d for d, _ in closes]

    def on_after(self, d):
        k = bisect.bisect_left(self.dates, d)
        return self.rows[k] if k < len(self.rows) else None

    def forward(self, d, days):
        a = self.on_after(d)
        if not a:
            return None
        t = _d(a[0]) + timedelta(days=days)
        b = self.on_after(t.isoformat())
        if not b or _d(b[0]) > t + timedelta(days=FWD_SLACK_DAYS):
            return None
        return b[1] / a[1] - 1

    def fell(self, d, days=365, limit=DD_LIMIT):
        """True / False: the lowest close in the next `days` at least 20 % under the close at d; None without the history."""
        a = self.on_after(d)
        if not a:
            return None
        end = _d(a[0]) + timedelta(days=days)
        if not self.rows or _d(self.rows[-1][0]) < end:
            return None
        i = self.dates.index(a[0])
        j = bisect.bisect_right(self.dates, end.isoformat())
        return min(c for _, c in self.rows[i:j]) / a[1] - 1 <= limit


def recession_flags(d, usrec):
    """(in a recession month at d, any recession month in the 12 months after d) from NBER's monthly USREC; None when
    USREC doesn't reach 12 months past d."""
    if not usrec:
        return None
    m = dict(usrec)
    d0 = _d(d)
    last = _d(usrec[-1][0])
    if last is None or (last.year * 12 + last.month) < (d0.year * 12 + d0.month + 12):
        return None
    at = m.get(f"{d0.year:04d}-{d0.month:02d}-01", 0.0) >= 1
    nxt = False
    y, mo = d0.year, d0.month
    for _ in range(12):
        mo += 1
        if mo > 12:
            y, mo = y + 1, 1
        if m.get(f"{y:04d}-{mo:02d}-01", 0.0) >= 1:
            nxt = True
            break
    return at, nxt


def _stats(xs):
    xs = [x for x in xs if x is not None]
    if not xs:
        return {"n": 0}
    return {"n": len(xs), "up": sum(1 for x in xs if x > 0), "upShare": round(sum(1 for x in xs if x > 0) / len(xs), 4),
            "median": round(statistics.median(xs), 4), "mean": round(statistics.mean(xs), 4),
            "worst": round(min(xs), 4), "best": round(max(xs), 4)}


def followed(eps, spx, span_from, usrec):
    """What the S&P 500 did after each episode's start, against every trading day from span_from (the base rate)."""
    out = {"from": span_from, "episodes": len(eps), "horizons": {}, "rows": []}
    base_days = [d for d in spx.dates if d >= span_from]
    for lab, days in HORIZONS:
        after = [spx.forward(e["start"], days) for e in eps]
        base = []
        for d in base_days:
            r = spx.forward(d, days)
            if r is None:
                break
            base.append(r)
        out["horizons"][lab] = {"days": days, "after": _stats(after), "all": _stats(base)}
    rec = [recession_flags(e["start"], usrec) for e in eps]
    rec_ok = [r for r in rec if r is not None]
    base_rec = []
    for d in base_days[::5]:                            # every 5th trading day: the same answer, 1/5 of the work
        r = recession_flags(d, usrec)
        if r is None:
            break
        base_rec.append(r)
    fell = [spx.fell(e["start"]) for e in eps]
    fell_ok = [f for f in fell if f is not None]
    base_fell = []
    for d in base_days[::5]:
        f = spx.fell(d)
        if f is None:
            break
        base_fell.append(f)
    out["recession"] = {"n": len(rec_ok), "atStart": sum(1 for a, _ in rec_ok if a),
                        "newWithin12m": sum(1 for a, b in rec_ok if b and not a),
                        "allDays": {"n": len(base_rec), "newWithin12mShare": round(sum(1 for a, b in base_rec if b and not a) / len(base_rec), 4) if base_rec else None}}
    out["fall20"] = {"n": len(fell_ok), "hits": sum(1 for f in fell_ok if f),
                     "allDays": {"n": len(base_fell), "share": round(sum(1 for f in base_fell if f) / len(base_fell), 4) if base_fell else None}}
    for e, r3 in zip(eps, rec):
        out["rows"].append({"start": e["start"], "low": e["low"], "peak": e["peak"], "end": e["end"], "retrigger": e["retrigger"],
                            "after": {lab: (lambda x: None if x is None else round(x, 4))(spx.forward(e["start"], days)) for lab, days in HORIZONS},
                            "inRecessionAtStart": r3[0] if r3 else None, "recessionWithin12m": r3[1] if r3 else None,
                            "fell20Within12m": spx.fell(e["start"])})
    return out


# -------------------------------------------------------------------------------------------------- banks + Fed ---
def _last(obs):
    return {"date": obs[-1][0], "value": obs[-1][1]} if obs else None


def _mkey(d):
    return str(d)[:7]


def _madd(m, k):
    y, mo = int(m[:4]), int(m[5:7]) + k
    while mo > 12:
        y, mo = y + 1, mo - 12
    while mo < 1:
        y, mo = y - 1, mo + 12
    return f"{y:04d}-{mo:02d}"


def _value_back(obs, days):
    """The value on or before `days` calendar days before the last observation (None without one)."""
    if not obs:
        return None
    t = (_d(obs[-1][0]) - timedelta(days=days)).isoformat()
    k = bisect.bisect_right([d for d, _ in obs], t) - 1
    return None if k < 0 else obs[k][1]


def fed_signs(fedfunds, curve, bill, lending):
    """z248: the live Fed read - each sign with its numbers; weak = any of fast cuts, a bull-steepening un-inversion,
    emergency lending (out of room is context)."""
    out = {}
    ff = fedfunds[-1] if fedfunds else None
    if ff:
        m6 = dict((_mkey(d), v) for d, v in fedfunds).get(_madd(_mkey(ff[0]), -FED["cutMonths"]))
        chg = None if m6 is None else round(ff[1] - m6, 2)
        out["fastCuts"] = {"on": chg is not None and chg <= -FED["cutPts"] + 1e-9, "fedFunds": ff[1], "month": _mkey(ff[0]),
                           "chg6m": chg, "rule": f"fed funds down {FED['cutPts']:.2f} pt or more within {FED['cutMonths']} months"}
    else:
        out["fastCuts"] = {"on": None, "rule": "no fed funds series"}
    if curve:
        last = curve[-1]
        start = (_d(last[0]) - timedelta(days=FED["invertDays"])).isoformat()
        inv = [(d, v) for d, v in curve if d > start and v < 0]
        bchg = None
        if bill:
            b0 = _value_back(bill, FED["billDays"])
            bchg = None if b0 is None else round(bill[-1][1] - b0, 2)
        on = bool(inv) and last[1] >= 0 and bchg is not None and bchg <= -FED["billDropPts"] + 1e-9
        out["bullUninversion"] = {"on": on, "curve": last[1], "date": last[0], "invertedWithin12m": bool(inv),
                                  "lastInverted": inv[-1][0] if inv else None, "billChg3m": bchg,
                                  "bill": bill[-1][1] if bill else None,
                                  "rule": ("10y - 3m inverted in the last 12 months, back at or above zero, and the 3-month bill "
                                           f"down {FED['billDropPts']:.2f} pt or more in 3 months")}
    else:
        out["bullUninversion"] = {"on": None, "rule": "no curve series"}
    if lending:
        v = lending[-1]
        out["emergencyLending"] = {"on": v[1] >= FED["lendingM"], "valueM": v[1], "date": v[0],
                                   "rule": f"discount-window primary credit at ${FED['lendingM'] / 1000:.0f} billion or more"}
    else:
        out["emergencyLending"] = {"on": None, "rule": "discount-window primary credit (H.4.1 WLCFLPCL) - not fetched yet"}
    out["outOfRoom"] = {"on": (ff[1] <= FED["zlb"]) if ff else None, "fedFunds": ff[1] if ff else None,
                        "roomToCutPts": ff[1] if ff else None, "counts": False,
                        "rule": f"fed funds at {FED['zlb']:.2f}% or less - context, not counted"}
    counted = [out[k]["on"] for k in ("fastCuts", "bullUninversion", "emergencyLending") if out[k]["on"] is not None]
    weak = any(counted) if counted else None
    return {"signs": out, "weak": weak, "sources": FED_SOURCES}


def monthly_signals(fedfunds, gs10, billm, sloos):
    """z248: {YYYY-MM: {cut, bull, fed, bank, zlb}} judged with what was published by then - the monthly series are
    used one month late (a month's average is known the next month), the loan-officer survey from the month after its
    survey month for three months."""
    ff = dict((_mkey(d), v) for d, v in fedfunds)
    gs = dict((_mkey(d), v) for d, v in gs10)
    tb = dict((_mkey(d), v) for d, v in billm)
    sl = {}
    for d, v in sloos:
        for k in (1, 2, 3):
            sl[_madd(_mkey(d), k)] = v
    months = sorted(set(_madd(m, 1) for m in ff) & set(_madd(m, 1) for m in gs) & set(_madd(m, 1) for m in tb))
    out = {}
    for m in months:
        k = _madd(m, -1)                                # the latest month published by m
        f6 = ff.get(_madd(k, -FED["cutMonths"]))
        cut = f6 is not None and k in ff and ff[k] - f6 <= -FED["cutPts"] + 1e-9
        curve = (gs[k] - tb[k]) if (k in gs and k in tb) else None
        inv = any((_madd(k, -j) in gs and _madd(k, -j) in tb and gs[_madd(k, -j)] - tb[_madd(k, -j)] < 0)
                  for j in range(1, FED["invertMonths"] + 1))
        t3 = tb.get(_madd(k, -3))
        bull = bool(inv and curve is not None and curve >= 0 and t3 is not None and tb[k] - t3 <= -FED["billDropPts"] + 1e-9)
        bank = (sl[m] >= BANK_SLOOS) if m in sl else None
        out[m] = {"cut": cut, "bull": bull, "fed": cut or bull, "bank": bank,
                  "both": (cut or bull) and bank if bank is not None else None, "zlb": (ff[k] <= FED["zlb"]) if k in ff else None}
    return out


def evidence(sig, usrec):
    """z248: each sign against NBER recessions (see the header)."""
    rec = dict((_mkey(d), v >= 1) for d, v in usrec)
    rk = sorted(rec)
    peaks = [rk[i] for i in range(1, len(rk)) if rec[rk[i]] and not rec[rk[i - 1]]]

    def soon(m):
        return any(rec.get(_madd(m, j)) for j in range(0, 13))

    rows = []
    for key, label, start in (("fed", "Fed weakness (fast cuts or a bull-steepening un-inversion)", "1955-01"),
                              ("cut", "Fast cuts alone", "1955-01"), ("bull", "Bull-steepening un-inversion alone", "1955-01"),
                              ("bank", "Banks weak (loan officers 20 %+ net tightening)", "1990-05"),
                              ("both", "Banks + Fed together", "1990-05"), ("zlb", "Out of room (fed funds 0.50 % or less)", "1955-01")):
        ms = [m for m in sorted(sig) if m >= start and sig[m].get(key) is not None and _madd(m, 12) in rec]
        if not ms:
            continue
        on = [m for m in ms if sig[m][key]]
        base = sum(1 for m in ms if soon(m)) / len(ms)
        flagged = []
        for p in peaks:
            if p < start or p > ms[-1]:
                continue
            hits = [m for m in on if _madd(p, -12) <= m <= _madd(p, 3)]
            lead = None
            if hits:
                y1, m1 = int(hits[0][:4]), int(hits[0][5:7])
                y2, m2 = int(p[:4]), int(p[5:7])
                lead = (y2 - y1) * 12 + (m2 - m1)
            flagged.append({"peak": p, "first": hits[0] if hits else None, "leadMonths": lead})
        eps, cur = [], None
        for m in ms:
            if sig[m][key]:
                cur = [m, m] if cur is None else [cur[0], m]
            elif cur:
                eps.append(cur)
                cur = None
        if cur:
            eps.append(cur)
        false = [e for e in eps if not soon(e[0])]
        rows.append({"key": key, "label": label, "from": ms[0], "to": ms[-1], "months": len(ms), "on": len(on),
                     "recessionSoon": round(sum(1 for m in on if soon(m)) / len(on), 4) if on else None, "base": round(base, 4),
                     "flagged": sum(1 for f in flagged if f["first"]), "recessions": len(flagged), "byRecession": flagged,
                     "episodes": len(eps), "falseAlarms": len(false), "falseAlarmList": [{"from": a, "to": b} for a, b in false][-8:]})
    return {"rows": rows, "rule": ("on-months vs every month: a recession under way or beginning within 12 months (NBER, "
                                   "known later); flagged = an on-month from 12 months before a recession's start to 3 after; "
                                   "monthly series used one month late")}


def banks_fed(signals, fedfunds, curve, sloos, sloos_small, dq):
    pil = (signals or {}).get("pillars") or {}

    def pillar(k):
        p = pil.get(k) or {}
        sc = p.get("score")
        return {"label": p.get("label"), "score": sc, "elevated": sc is not None and sc >= BANK_WEAK}
    lenders, loss = pillar("lenders"), pillar("loss")
    ff = _last(fedfunds)
    if ff:
        ff["chg12m"] = change_back(fedfunds, 365)
    out = {"lenders": lenders, "loss": loss, "sloos": _last(sloos), "sloosSmall": _last(sloos_small),
           "delinquencies": _last(dq), "fedFunds": ff, "curve": _last(curve),
           "signalsDate": (signals or {}).get("date"), "weakAt": BANK_WEAK}
    known = [p for p in (lenders, loss) if p["score"] is not None]
    sl = out["sloos"]
    out["sloosWeak"] = (sl["value"] >= BANK_SLOOS) if sl else None
    out["pillarWeak"] = (any(p["elevated"] for p in known)) if known else None
    parts = [x for x in (out["sloosWeak"], out["pillarWeak"]) if x is not None]
    out["banksWeak"] = any(parts) if parts else None
    out["banksRule"] = f"loan officers {BANK_SLOOS:.0f}%+ net tightening (large / mid firms) or the lender / loss pillar at {BANK_WEAK}+"
    out["fedWeak"] = None                               # z248: filled from fed_signs() in build()
    return out


# ------------------------------------------------------------------------------------------------------- build ---
def build(docs, now=None):
    now_iso = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
    obs = {k: load_obs(docs.get(k)) for k in ("hy", "baa", "baaM", "usrec", "fedfunds", "curve", "sloos", "sloosSmall", "dq",
                                              "bill", "gs10", "billM", "lending")}
    spx = Spx(spx_closes(docs.get("spx")))
    doc = {"schema": SCHEMA, "build": BUILD, "generatedAt": now_iso,
           "note": ("Credit spreads as context, not a driver (STATUS §1r entries 8, 11): each reading is set against what "
                    "usually happened, both ways, and beside the banks and the Fed. The bot and QUANT do not read it."),
           "rules": {k: {"label": r["label"], "window": r["window"], "step": r["step"], "widen": r["widen"],
                         "endsBelow": r["widen"] / 2} for k, r in RULES.items()},
           "retriggerDays": RETRIGGER_DAYS, "series": {}, "followed": {}, "missing": []}
    for k in ("hy", "baa", "baaM"):
        o = obs[k]
        if len(o) < RULES[k]["window"] + 2:
            doc["missing"].append(k)
            continue
        read, eps = series_read(o, RULES[k])
        if k == "hy":
            read["band"] = hy_band(read["value"])
            read["bp"] = round(read["value"] * 100)
        read["recentEpisodes"] = eps[-12:]
        doc["series"][k] = read
        if k in ("baa", "baaM") and spx.rows:
            span_from = o[RULES[k]["window"] - 1][0]
            doc["followed"][k] = followed(eps, spx, span_from, obs["usrec"])
    if not spx.rows:
        doc["missing"].append("spx")
    doc["banksFed"] = banks_fed(docs.get("signals"), obs["fedfunds"], obs["curve"], obs["sloos"], obs["sloosSmall"], obs["dq"])
    # z248: the Fed's side, by the books, and the evidence for banks, the Fed and both together
    doc["fed"] = fed_signs(obs["fedfunds"], obs["curve"], obs["bill"], obs["lending"])
    doc["banksFed"]["fedWeak"] = doc["fed"]["weak"]
    bw, fw = doc["banksFed"]["banksWeak"], doc["fed"]["weak"]
    doc["together"] = {"banksWeak": bw, "fedWeak": fw, "both": (bw and fw) if (bw is not None and fw is not None) else None}
    if obs["fedfunds"] and obs["gs10"] and obs["billM"] and obs["usrec"]:
        doc["evidence"] = evidence(monthly_signals(obs["fedfunds"], obs["gs10"], obs["billM"], obs["sloos"]), obs["usrec"])
    else:
        doc["evidence"] = None
        doc["missing"].append("fed history")
    hy, baa = doc["series"].get("hy"), doc["series"].get("baa")
    on = [k for k in ("hy", "baa") if (doc["series"].get(k) or {}).get("episode")]
    doc["now"] = {"asOf": (hy or baa or {}).get("date"), "episodeOn": on,
                  "hyBand": (hy or {}).get("band"),
                  "confirmedByBanks": (bool(on) and doc["banksFed"]["banksWeak"]) if doc["banksFed"]["banksWeak"] is not None else None,
                  "banksAndFed": doc["together"]["both"],
                  "read": read_line(doc)}
    f, why = wrap_fact(doc)
    doc["fact"], doc["factSkipped"] = f, (None if f else why)
    return doc


def recession_clause(rec, episodes):
    """z250: '; a new recession began within a year after 1 of them (4%), against 10% of all days' - the episodes' own
    share next to the base rate (the 12-22 1020 ET wrap read '1 of them (10% of all days)', as if the 10% were the 1)."""
    n, k = rec.get("n") or 0, rec.get("newWithin12m") or 0
    if not n:
        return ""
    who = "them" if n == episodes else f"the {n} with a year of history after them"
    base = (rec.get("allDays") or {}).get("newWithin12mShare")
    return (f"; a new recession began within a year after {k} of {who} ({k / n * 100:.0f}%)"
            + (f", against {base * 100:.0f}% of all days" if base is not None else ""))


def read_line(doc):
    """One neutral line for the app's card header."""
    hy, baa, bf = doc["series"].get("hy"), doc["series"].get("baa"), doc.get("banksFed") or {}
    bits = []
    if hy:
        e = hy.get("episode")
        bits.append(f"High yield {hy['value']:.2f}% ({hy['band']}), {round(hy['gap'] * 100)} bp above its 6-month low"
                    + (f" - a widening since {dlab(e['start'])}" if e else ""))
    if baa:
        bits.append(f"Baa {baa['value']:.2f} pts, {baa['gap']:+.2f} vs its 6-month low" + (" - a widening" if baa.get("episode") else ""))
    if bf.get("banksWeak") is not None:
        bits.append("banks tightening" if bf["banksWeak"] else "banks not tightening")
    if bf.get("fedWeak") is not None:
        bits.append("the Fed in crisis mode" if bf["fedWeak"] else "no Fed weakness")
    return " · ".join(bits)


def together_sentence(doc):
    """z248: banks and the Fed beside the credit read (STATUS §1r entry 11) - neutral, with the evidence when both weaken."""
    bf = (doc or {}).get("banksFed") or {}
    fed = (doc or {}).get("fed") or {}
    sl = bf.get("sloos")
    bw, fw = bf.get("banksWeak"), fed.get("weak")
    loan = f"net {sl['value']:.1f}% of loan officers tightening business loans, {mlab(sl['date'])} survey" if sl else None
    on = [k for k, v in (fed.get("signs") or {}).items() if v.get("on") and v.get("counts", True)]
    names = {"fastCuts": "fast cuts", "bullUninversion": "a bull-steepening curve un-inversion", "emergencyLending": "emergency lending"}
    fedtxt = ", ".join(names.get(k, k) for k in on)
    if bw and fw:
        row = next((r for r in ((doc.get("evidence") or {}).get("rows") or []) if r["key"] == "both"), None)
        ev = (f" Since {row['from'][:4]}, banks and the Fed weakening together came with a recession under way or within a year in "
              f"{row['recessionSoon'] * 100:.0f}% of those months (every month: {row['base'] * 100:.0f}%), usually as it began."
              if row and row.get("recessionSoon") is not None else "")
        return f"Banks and the Fed are weakening together ({loan or 'banks tightening'}; the Fed: {fedtxt}) - entry 11's signal.{ev}"
    if bw:
        return f"Banks are tightening ({loan or 'the lender / loss pillar at 75+'}) but the Fed shows no sign of weakness: context."
    if fw:
        return f"The Fed shows weakness ({fedtxt}) but banks aren't tightening" + (f" ({loan})" if loan else "") + ": context."
    if bw is False and fw is False:
        short = {"fastCuts": "fast cuts", "bullUninversion": "curve un-inversion", "emergencyLending": "emergency lending"}
        off = [short[k] for k, v in (fed.get("signs") or {}).items() if k in short and v.get("on") is False]
        offtxt = ("no " + (", ".join(off[:-1]) + " or " + off[-1] if len(off) > 1 else off[0])) if off else ""
        inside = "; ".join(x for x in (loan, offtxt) if x)
        return "Neither banks nor the Fed show weakness" + (f" ({inside})" if inside else "") + ": context, not a signal."
    if bw is False:
        return "Banks aren't confirming it" + (f" ({loan})" if loan else "") + ": context, not a signal."
    return "Context, not a signal."


def wrap_fact(doc):
    """The Market Wrap's In-context sentence (or None, why)."""
    hy, baa = (doc or {}).get("series", {}).get("hy"), (doc or {}).get("series", {}).get("baa")
    fol = (doc or {}).get("followed", {}).get("baa")
    bf = (doc or {}).get("banksFed") or {}
    if not hy:
        return None, "no high-yield spread series"
    on = hy.get("episode") or (baa or {}).get("episode")
    tight = hy.get("tightestSince")
    calm = tight is None or (_d(hy["date"]) - _d(tight["date"])).days >= 365
    if not on and not calm:
        return None, (f"no credit-stress episode on (high yield {hy['value']:.2f}%, {round(hy['gap'] * 100)} bp above its "
                      f"6-month low; Baa {baa['gap']:+.2f} pts)" if baa else "no credit-stress episode on")
    s = []
    pk = hy["recentPeak"]
    if on:
        ws = pk.get("widestSince")
        since = (f"the widest since {dlab(ws['date'])}" if ws else f"the widest since FRED's series starts ({mlab(hy['first'])})")
        if pk["date"] != hy["date"]:
            s.append(f"High-yield credit spreads reached {pk['value']:.2f}% on {dlab(pk['date'], False)} - {since} - and stand at "
                     f"{hy['value']:.2f}% ({dlab(hy['date'], False)}), {round(hy['gap'] * 100)} bp above their 6-month low "
                     f"({hy['low']['value']:.2f}% on {dlab(hy['low']['date'], False)}).")
        else:
            s.append(f"High-yield credit spreads are {hy['value']:.2f}% ({dlab(hy['date'], False)}) - {since} - "
                     f"{round(hy['gap'] * 100)} bp above their 6-month low ({hy['low']['value']:.2f}% on {dlab(hy['low']['date'], False)}).")
    else:
        s.append(f"High-yield credit spreads are {hy['value']:.2f}% ({dlab(hy['date'], False)}), the tightest "
                 + (f"since {dlab(tight['date'])}." if tight else f"since FRED's series starts ({mlab(hy['first'])})."))
    if fol and fol["horizons"]["12m"]["after"].get("n"):
        a, b = fol["horizons"]["12m"]["after"], fol["horizons"]["12m"]["all"]
        rec = fol.get("recession") or {}
        s.append(f"In the {fol['episodes']} times since {fol['from'][:4]} that the Baa spread widened half a point off its 6-month "
                 f"low, the S&P 500 was higher a year later in {a['up']} of them ({a['upShare'] * 100:.0f}%, median {pct(a['median'])}), against "
                 f"{b['upShare'] * 100:.0f}% of all 12-month stretches since then (median {pct(b['median'])})"
                 + (recession_clause(rec, fol["episodes"]) + "." if rec.get("n") else "."))
    s.append(together_sentence(doc))
    values = {"hy": hy["value"], "hyDate": hy["date"], "hyGapBp": round(hy["gap"] * 100), "hyBand": hy.get("band"),
              "peak": pk["value"], "peakDate": pk["date"], "widestSince": (pk.get("widestSince") or {}).get("date"),
              "episodeOn": bool(on), "banksWeak": bf.get("banksWeak"), "fedWeak": ((doc or {}).get("fed") or {}).get("weak")}
    if fol and fol["horizons"]["12m"]["after"].get("n"):
        values.update(after12mUp=fol["horizons"]["12m"]["after"]["up"], after12mN=fol["horizons"]["12m"]["after"]["n"],
                      after12mMedian=fol["horizons"]["12m"]["after"]["median"], all12mUpShare=fol["horizons"]["12m"]["all"]["upShare"])
    return {"id": "credit.spread", "kind": "credit", "sym": "HY", "text": " ".join(s), "provisional": False, "values": values,
            "basis": ("ICE BofA high-yield OAS (FRED, ~3 years); Moody's Baa - 10Y daily since 1986; an episode = 1.00 pt (HY) / "
                      "0.50 pt (Baa) above the 126-session low, over when the gap is under half that; S&P 500 daily closes "
                      "(data/history_long/GSPC.json); NBER USREC; banks: loan officers 20%+ net tightening or the early-warning "
                      "lender / loss pillar at 75+; the Fed (z248): fast cuts, a bull-steepening un-inversion, emergency lending")}, None


# --------------------------------------------------------------------------------------------------------- main ---
def _read(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:                                   # noqa: BLE001
        return None


def write_if_changed(path, doc, volatile=("generatedAt",)):
    path = Path(path)
    old = _read(path)
    if isinstance(old, dict) and {k: v for k, v in old.items() if k not in volatile} == {k: v for k, v in doc.items() if k not in volatile}:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    return True


def main():
    try:
        docs = {k: _read(ROOT / p) for k, p in INPUTS.items()}
        doc = build(docs)
        wrote = write_if_changed(OUT, doc)
        hy = doc["series"].get("hy") or {}
        print(f"[credit_context {BUILD}] high yield {hy.get('value')} on {hy.get('date')} ({hy.get('band')}) · episode on: "
              f"{', '.join(doc['now']['episodeOn']) or 'none'} · banks weak: {doc['banksFed']['banksWeak']} · "
              f"{'written' if wrote else 'unchanged'}" + (f" · missing {', '.join(doc['missing'])}" if doc["missing"] else ""))
        if doc["missing"]:
            print(f"::warning::credit_context: no data for {', '.join(doc['missing'])}")
    except Exception as e:                              # noqa: BLE001 - never fails the job
        print(f"::warning::credit_context failed: {type(e).__name__}: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
