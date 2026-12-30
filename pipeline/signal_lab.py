#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   pipeline/signal_lab.py
#  z217 - THE QUANT SIGNAL LIBRARY. Quant-style buy and sell signals on every daily history in the four books
#  (stocks, ETFs, gold / silver / oil futures, bitcoin and ether, the VIX, FX), each one written as a formula,
#  back-tested as an event study, judged by the same rules as the hypothesis lab (z197), scanned on the latest
#  session, and graded live when its horizon passes. The model for the family: "Gold's margin-call puke - a 4-5
#  sigma panic day that usually reverses within a week" (Goldman Sachs trading desk, 2026) = sigma_puke on gold.
#
#  THE SIGNALS (r = today's log return, sigma = stdev of the 60 log returns BEFORE today, C = close, V = volume)
#    sigma_puke          BUY   r / sigma <= -4                         forced selling, margin calls -> reversal (5 d)
#    sigma_spike         SELL  r / sigma >= +4                         a short squeeze / blow-off day fades (5 d)
#    capitulation_volume BUY   V >= 3 x its 50-day mean, r <= -2 sigma  a selling climax (5 d)
#    climax_top          SELL  V >= 3 x mean, r >= +2 sigma, C >= 1.25 x 50-day mean   a buying climax (10 d)
#    rsi2_washout        BUY   RSI(2) <= 5 with C above its 200-day mean          Connors: a dip in an uptrend (5 d)
#    rsi2_exhaustion     SELL  RSI(2) >= 95 with C below its 200-day mean         a pop in a downtrend (5 d)
#    five_down           BUY   five lower closes in a row                         seller exhaustion (5 d)
#    stretch_below       BUY   ln(C / 50-day mean) / (5 sigma) <= -2.5            a rubber band far below (10 d)
#    stretch_above       SELL  ln(C / 50-day mean) / (5 sigma) >= +2.5            ... far above (10 d)
#    high52_breakout     BUY   C above every close of the last 252, that high at least 63 sessions old (21 d)
#    low52_breakdown     SELL  C below every close of the last 252, that low at least 63 sessions old (21 d)
#    golden_cross        BUY   the 50-day mean crosses above the 200-day (63 d)
#    death_cross         SELL  the 50-day mean crosses below the 200-day (63 d)
#    vix_spike           BUY   SPY when the VIX closes >= 1.3 x its 10-day mean and >= 20 (5 d)
#    vix_term_inversion  BUY   SPY when the 9-day VIX >= 1.10 x the 30-day VIX - panic in the front (5 d)
#    panic_breadth       BUY   SPY on a 90 % down day: <= 10 % of the books' liquid US stocks closed up (5 d)
#    breadth_thrust      BUY   SPY on Zweig's thrust: the 10-day EMA of up / (up + down) from < 0.40 to > 0.615
#                              inside 10 sessions (21 d)
#    ninety_up_after_down BUY  SPY on a 90 % up day within 10 sessions of a 90 % down day (Lowry) (21 d)
#  An asset re-fires a signal only after its horizon has passed (no overlapping events).
#
#  THE TEST (per signal x scope: equity / etf / index / gold / silver / crypto / commodity / rates / fx / vol)
#    the move after the event: ln(C[t+h] / C[t]) for h = 1, 5, 10, 21, 63 sessions, signed for the side (a SELL
#    wins when the price falls), less the asset's own average h-session move (its drift); stocks and ETFs only when
#    tradeable that day (>= $5, >= $10M a day on average, USD); judged at the signal's own horizon, NET of a round
#    trip's cost (equity 10 bp, ETF / gold / silver / commodity 5, crypto 20, index 0 - not tradeable itself).
#    Events whose windows overlap in time share one market, so the t-statistic is over non-overlapping blocks of h
#    sessions (each block = the mean of its events). Train 2006-2017, test 2018-today.
#    supported   test mean net > 0 at t >= 2, train the same sign at t >= 1, >= 20 test blocks, and the test p
#                survives Benjamini-Hochberg at q <= 10 % across every signal x scope tested
#    rejected    the test mean is the wrong side at t <= -2, or train and test both the wrong side at t <= -1
#    too few     < 20 test blocks · inconclusive: the rest
#  Survivorship: the books hold TODAY's listings - names that were delisted are missing, which flatters
#  buy-the-dip on single stocks; index, ETF, futures, crypto and FX scopes carry far less of it.
#
#  OUT  data/signals/library.json (definitions + every scope's numbers + the live record), active.json (the
#  latest session's events + the 5 before, each with its verdict), ledger.json (dated predictions, graded when
#  their horizon passes), events/<session>.json (the archive TRAPP2-QUANT's lab replays: each session's events, written
#  once - the first run backfills the last 90 sessions, marked "backfilled" with today's verdicts - plus index.json).
#  Reads the books checked out under books/ by .github/workflows/analytics.yml (03:00 UTC after a trading day) -
#  disk only, no HTTP. SIGNAL_BOOKS_DIR overrides; SIGNAL_NOW=ISO for tests. Never fails the job.
# ============================================================
import json
import math
import os
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path

import numpy as np

BUILD = "z217"
SCHEMA = "valuatio-signal-library/v1"
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "signals"
BOOKS = ("TRAPP2", "TRAPP2-2", "TRAPP2-3", "TRAPP2-4", "TRAPP2-5", "TRAPP2-6")
TRAIN_END = "2017-12-31"
HORIZONS = (1, 5, 10, 21, 63)
COST_BPS = {"equity": 10, "etf": 5, "index": 0, "gold": 5, "silver": 5, "crypto": 20, "commodity": 5, "rates": 3, "fx": 2, "vol": 10}
MIN_PRICE, MIN_DV = 5.0, 10e6
MIN_BLOCKS, Q_MAX, T_TEST, T_TRAIN = 20, 0.10, 2.0, 1.0
LOOKBACK_SESSIONS = 5
ARCHIVE_BACKFILL = 90               # sessions the archive is filled back to (TRAPP2-QUANT's lab replays the last 60)
MARKET = "SPY"

GOLD = {"GC=F", "IAU", "GLD", "GLDM", "SGOL", "IAUM", "BAR", "AAAU", "OUNZ", "PHYS"}
SILVER = {"SI=F", "SLV", "SIVR", "PSLV"}
CRYPTO_FUNDS = {"IBIT", "FBTC", "GBTC", "BITB", "ARKB", "BITO", "ETHA", "ETHE", "BTCO", "HODL", "EZBC", "BRRR"}
VOL = {"UVXY", "VXX", "VIXY", "SVXY", "UVIX", "SVIX", "VIXM"}
INDEX = {"SPY", "QQQ", "IWM", "DIA", "VOO", "IVV", "SPLG", "ES=F", "NQ=F", "RTY=F", "YM=F"}
RATES = {"ZB=F", "ZN=F", "ZF=F", "ZT=F"}

SIGNALS = [
    # id, side, horizon, scope kind (asset | market), name, formula, why
    ("sigma_puke", "buy", 5, "asset", "Margin-call puke (σ-shock down)",
     "r / σ60 ≤ −4", "Forced selling (margin calls, deleveraging) overshoots; Goldman's gold note: a 4-5σ day usually reverses within a week."),
    ("sigma_spike", "sell", 5, "asset", "Blow-off day (σ-shock up)",
     "r / σ60 ≥ +4", "A squeeze or blow-off overshoots the other way and fades."),
    ("capitulation_volume", "buy", 5, "asset", "Selling climax",
     "V ≥ 3 × mean(V, 50) and r ≤ −2σ60", "Capitulation volume on a big down day marks exhausted sellers."),
    ("climax_top", "sell", 10, "asset", "Buying climax",
     "V ≥ 3 × mean(V, 50), r ≥ +2σ60, C ≥ 1.25 × SMA50", "Climactic volume far above trend marks exhausted buyers."),
    ("rsi2_washout", "buy", 5, "asset", "RSI(2) washout in an uptrend",
     "RSI2 ≤ 5 and C > SMA200", "Connors & Alvarez: short-term oversold inside a long-term uptrend mean-reverts."),
    ("rsi2_exhaustion", "sell", 5, "asset", "RSI(2) exhaustion in a downtrend",
     "RSI2 ≥ 95 and C < SMA200", "Short-term overbought inside a downtrend fades."),
    ("five_down", "buy", 5, "asset", "Five down closes",
     "C lower than the day before, five sessions running", "Seller exhaustion after a losing streak."),
    ("stretch_below", "buy", 10, "asset", "Stretched far below the 50-day",
     "ln(C / SMA50) / (5 σ60) ≤ −2.5", "A move of 2.5 fifty-day sigmas below trend snaps back toward it."),
    ("stretch_above", "sell", 10, "asset", "Stretched far above the 50-day",
     "ln(C / SMA50) / (5 σ60) ≥ +2.5", "... and far above it."),
    ("high52_breakout", "buy", 21, "asset", "Fresh 52-week-high breakout",
     "C > max(C, prior 252), that high ≥ 63 sessions old", "George & Hwang: a break above an old high is under-reacted to."),
    ("low52_breakdown", "sell", 21, "asset", "Fresh 52-week-low breakdown",
     "C < min(C, prior 252), that low ≥ 63 sessions old", "... and a break below an old low."),
    ("golden_cross", "buy", 63, "asset", "Golden cross",
     "SMA50 crosses above SMA200", "Trend-following: the medium trend turns up."),
    ("death_cross", "sell", 63, "asset", "Death cross",
     "SMA50 crosses below SMA200", "Trend-following: the medium trend turns down."),
    ("vix_spike", "buy", 5, "market", "VIX spike",
     "VIX ≥ 1.3 × SMA10(VIX) and VIX ≥ 20 → buy SPY", "Fear spikes revert; the index bounces after a VIX stretch."),
    ("vix_term_inversion", "buy", 5, "market", "VIX term-structure panic",
     "VIX9D ≥ 1.10 × VIX → buy SPY", "Front-end panic (9-day implied vol above 30-day) marks short-term capitulation."),
    ("panic_breadth", "buy", 5, "market", "90 % down day",
     "≤ 10 % of the books' liquid US stocks up → buy SPY", "Lowry: a 90 % downside day is panic selling."),
    ("breadth_thrust", "buy", 21, "market", "Zweig breadth thrust",
     "EMA10(up / (up + down)) from < 0.40 to > 0.615 within 10 sessions → buy SPY", "Zweig: a thrust from oversold to overbought breadth starts a new leg."),
    ("ninety_up_after_down", "buy", 21, "market", "90 % up day after a 90 % down day",
     "≥ 90 % up within 10 sessions of a ≤ 10 % up day → buy SPY", "Lowry: the follow-through that confirms a panic low."),
]
SIG = {s[0]: s for s in SIGNALS}


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def now_utc():
    v = os.environ.get("SIGNAL_NOW")
    if v:
        t = datetime.fromisoformat(v.replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc)


def _read(p, default=None):
    try:
        return json.loads(Path(p).read_text())
    except Exception:                             # noqa: BLE001
        return default


# ----------------------------------------------------------------------------------------- the universe ---
def scope_of(t, meta):
    t = t.upper()
    if t in GOLD:
        return "gold"
    if t in SILVER:
        return "silver"
    if t.endswith("-USD") or t in CRYPTO_FUNDS:
        return "crypto"
    if t.startswith("^VIX") or t == "^MOVE" or t in VOL:
        return "vol"
    if t in INDEX or t.startswith("^"):
        return "index"
    if t in RATES:
        return "rates"
    if t.endswith("=X") or t == "DX-Y.NYB":
        return "fx"
    if t.endswith("=F"):
        return "commodity"
    m = meta or {}
    if str(m.get("isetf")).lower() == "true" or str(m.get("isfund")).lower() == "true":
        return "etf"
    return "equity"


def load_meta(books_dir):
    meta = {}
    for b in BOOKS:
        rows = _read(Path(books_dir) / b / "data" / "master.json", []) or []
        if isinstance(rows, dict):
            rows = rows.get("rows") or rows.get("stocks") or []
        for r in rows:
            if isinstance(r, dict) and r.get("ticker"):
                meta.setdefault(str(r["ticker"]).upper(), r)
    return meta


def history_files(books_dir):
    """{ticker: path} - the first book that has it (the same order the app reads them in)."""
    out = {}
    for b in BOOKS:
        d = Path(books_dir) / b / "data" / "history"
        if d.is_dir():
            for p in sorted(d.glob("*.json")):
                out.setdefault(p.stem.upper(), p)
    return out


def load_series(path):
    rows = _read(path, []) or []
    d, c, v = [], [], []
    last = ""
    for r in rows:
        if not isinstance(r, dict):
            continue
        dt = str(r.get("date") or "")[:10]
        try:
            x = float(r.get("close"))
        except (TypeError, ValueError):
            continue
        if len(dt) != 10 or not (x > 0 and math.isfinite(x)) or dt <= last:
            continue
        try:
            vol = float(r.get("volume") or 0)
        except (TypeError, ValueError):
            vol = 0.0
        d.append(dt)
        c.append(x)
        v.append(vol if math.isfinite(vol) else 0.0)
        last = dt
    return np.array(d), np.array(c, dtype=float), np.array(v, dtype=float)


# --------------------------------------------------------------------------------------- indicators ---
def rolling_mean(x, k):
    """mean of x[t-k+1 .. t] (NaN before k values)."""
    out = np.full(len(x), np.nan)
    if len(x) >= k:
        cs = np.cumsum(np.insert(x, 0, 0.0))
        out[k - 1:] = (cs[k:] - cs[:-k]) / k
    return out


def prior_std(r, k=60):
    """stdev of r[t-k .. t-1] (ddof 1) - the sigma BEFORE today."""
    n = len(r)
    out = np.full(n, np.nan)
    x = np.where(np.isfinite(r), r, 0.0)
    ok = np.isfinite(r).astype(float)
    cs, cs2, cn = (np.cumsum(np.insert(a, 0, 0.0)) for a in (x, x * x, ok))
    for_t = np.arange(k + 1, n)                   # window r[t-k .. t-1] = indices t-k .. t-1
    s = cs[for_t] - cs[for_t - k]
    s2 = cs2[for_t] - cs2[for_t - k]
    m = cn[for_t] - cn[for_t - k]
    with np.errstate(invalid="ignore", divide="ignore"):
        var = (s2 - s * s / m) / (m - 1)
    good = m >= k * 0.9
    out[for_t[good]] = np.sqrt(np.maximum(var[good], 0))
    return out


def rsi2(c):
    """Wilder's RSI with period 2."""
    n = len(c)
    out = np.full(n, np.nan)
    if n < 4:
        return out
    d = np.diff(c)
    g, l = np.maximum(d, 0), np.maximum(-d, 0)
    ag, al = g[:2].mean(), l[:2].mean()
    for i in range(2, len(d)):
        ag = (ag + g[i]) / 2.0
        al = (al + l[i]) / 2.0
        out[i + 1] = 100.0 if al == 0 else 100.0 - 100.0 / (1.0 + ag / al)
    return out


def down_streak(r):
    out = np.zeros(len(r), dtype=int)
    k = 0
    for i, x in enumerate(r):
        k = k + 1 if (x < 0) else 0
        out[i] = k
    return out


def prior_extreme_age(c, w=252):
    """(max of the prior w closes, its age in sessions, min, its age) for each t >= w."""
    n = len(c)
    hi, hia, lo, loa = (np.full(n, np.nan) for _ in range(4))
    if n > w:
        win = np.lib.stride_tricks.sliding_window_view(c[:-1], w)        # row j = c[j .. j+w-1] -> prior window of t=j+w
        ia, ib = win.argmax(axis=1), win.argmin(axis=1)
        t = np.arange(w, n)
        hi[t] = win[np.arange(len(ia)), ia]
        lo[t] = win[np.arange(len(ib)), ib]
        hia[t] = w - ia
        loa[t] = w - ib
    return hi, hia, lo, loa


def with_cooldown(idx, cool):
    out, last = [], -10 ** 9
    for i in idx:
        if i >= last + cool:
            out.append(int(i))
            last = i
    return out


def asset_events(c, v, start=0):
    """{signal: [index, ...], ...} + the arrays the live scan reports (z, rsi, ...) for every asset signal."""
    n = len(c)
    r = np.full(n, np.nan)
    r[1:] = np.log(c[1:] / c[:-1])
    sig = prior_std(r, 60)
    with np.errstate(invalid="ignore", divide="ignore"):
        z = r / sig
    sma20, sma50, sma200 = rolling_mean(c, 20), rolling_mean(c, 50), rolling_mean(c, 200)
    vm50 = np.full(n, np.nan)
    if n > 51:
        vm50[1:] = rolling_mean(v, 50)[:-1]       # the 50 sessions BEFORE today
    with np.errstate(invalid="ignore", divide="ignore"):
        vr = np.where(vm50 > 0, v / vm50, np.nan)
        stretch = np.log(c / sma50) / (5 * sig)
    rs = rsi2(c)
    ds = down_streak(np.nan_to_num(r, nan=0.0))
    hi, hia, lo, loa = prior_extreme_age(c, 252)
    cross_up = np.zeros(n, dtype=bool)
    cross_dn = np.zeros(n, dtype=bool)
    if n > 201:
        a, b = sma50[1:] - sma200[1:], sma50[:-1] - sma200[:-1]
        ok = np.isfinite(a) & np.isfinite(b)
        cross_up[1:] = ok & (a > 0) & (b <= 0)
        cross_dn[1:] = ok & (a < 0) & (b >= 0)
    with np.errstate(invalid="ignore"):
        cond = {
            "sigma_puke": z <= -4,
            "sigma_spike": z >= 4,
            "capitulation_volume": (vr >= 3) & (z <= -2),
            "climax_top": (vr >= 3) & (z >= 2) & (c >= 1.25 * sma50),
            "rsi2_washout": (rs <= 5) & (c > sma200),
            "rsi2_exhaustion": (rs >= 95) & (c < sma200),
            "five_down": ds >= 5,
            "stretch_below": stretch <= -2.5,
            "stretch_above": stretch >= 2.5,
            "high52_breakout": (c > hi) & (hia >= 63),
            "low52_breakdown": (c < lo) & (loa >= 63),
            "golden_cross": cross_up,
            "death_cross": cross_dn,
        }
    ev = {}
    for k, m in cond.items():
        m = np.asarray(m, dtype=bool)
        m[:max(start, 61)] = False                 # 60 returns of history first
        ev[k] = with_cooldown(np.nonzero(m)[0], SIG[k][2])
    extra = {"z": z, "rsi2": rs, "vr": vr, "stretch": stretch, "sigma": sig, "sma50": sma50, "sma200": sma200, "streak": ds}
    return ev, extra


# ------------------------------------------------------------------------------------- the event study ---
class Study:
    """Events per (signal, scope), kept as arrays: the session index on SPY's calendar, train or test, and per
    horizon the signed forward log move and the same less the asset's drift (NaN past the end of the history)."""

    def __init__(self, cal):
        self.cal = cal                             # np.array of session dates (SPY's)
        self.parts = {}                            # (signal, scope) -> [(ci, train, signed[k, H], excess[k, H])]
        self.rows = self.parts

    def add(self, sid, scope, dates, c, idxs, drift):
        if not len(idxs):
            return
        side = 1.0 if SIG[sid][1] == "buy" else -1.0
        idx = np.asarray(idxs, dtype=int)
        n = len(c)
        lc = np.log(c)
        sg = np.full((len(idx), len(HORIZONS)), np.nan)
        ex = np.full((len(idx), len(HORIZONS)), np.nan)
        for k, h in enumerate(HORIZONS):
            ok = idx + h < n
            f = lc[idx[ok] + h] - lc[idx[ok]]
            sg[ok, k] = side * f
            ex[ok, k] = side * (f - drift.get(h, 0.0))
        ci = np.searchsorted(self.cal, dates[idx], side="left")
        tr = dates[idx] <= TRAIN_END
        self.parts.setdefault((sid, scope), []).append((ci, tr, sg, ex))

    def arrays(self, key):
        ps = self.parts.get(key) or []
        if not ps:
            return None
        return (np.concatenate([p[0] for p in ps]), np.concatenate([p[1] for p in ps]),
                np.concatenate([p[2] for p in ps]), np.concatenate([p[3] for p in ps]))

    def count(self):
        return sum(len(p[0]) for ps in self.parts.values() for p in ps)


def block_stats(arr, mask, h, cost):
    """Stats at horizon h over non-overlapping blocks of h sessions (each block = the mean of its events), net of cost."""
    ci, _, sg, ex = arr
    k = HORIZONS.index(h)
    m = mask & np.isfinite(ex[:, k])
    if not m.any():
        return None
    b = ci[m] // h
    x = ex[m, k]
    ub, inv = np.unique(b, return_inverse=True)
    sums = np.bincount(inv, weights=x)
    cnt = np.bincount(inv)
    bm = sums / cnt - cost
    n_b = len(bm)
    mean = float(np.mean(bm))
    sd = float(np.std(bm, ddof=1)) if n_b > 1 else float("nan")
    t = mean / (sd / math.sqrt(n_b)) if n_b > 1 and sd > 0 else float("nan")
    raw = sg[m, k]
    return {"events": int(m.sum()), "blocks": n_b, "mean": round(mean * 1e4, 1), "t": round(t, 2) if math.isfinite(t) else None,
            "hit": round(float(np.mean(raw > 0)) * 100, 1), "raw": round(float(np.mean(raw)) * 1e4, 1)}


def one_sided_p(t, df):
    """P(T >= t) for Student t, df >= 1 (normal approximation with the small-sample correction)."""
    if t is None or not math.isfinite(t):
        return 1.0
    if df > 1:
        t = t * (1 - 1 / (4 * df)) / math.sqrt(1 + t * t / (2 * df))
    return 0.5 * math.erfc(t / math.sqrt(2))


def bh_q(ps):
    """Benjamini-Hochberg adjusted q-values, same order as ps."""
    m = len(ps)
    if not m:
        return []
    order = sorted(range(m), key=lambda i: ps[i])
    q = [0.0] * m
    prev = 1.0
    for rank in range(m, 0, -1):
        i = order[rank - 1]
        prev = min(prev, ps[i] * m / rank)
        q[i] = prev
    return q


def judge(study):
    """-> {(sid, scope): {train, test, all, horizons, verdict, p, q}}"""
    res = {}
    for key in list(study.parts):
        sid, scope = key
        arr = study.arrays(key)
        if arr is None:
            continue
        h = SIG[sid][2]
        cost = COST_BPS.get(scope, 10) / 1e4
        tr, te, al = arr[1], ~arr[1], np.ones(len(arr[0]), dtype=bool)
        r = {"train": block_stats(arr, tr, h, cost), "test": block_stats(arr, te, h, cost), "all": block_stats(arr, al, h, cost),
             "horizons": {}}
        for hh in HORIZONS:
            if hh != h:
                s = block_stats(arr, te, hh, cost)
                if s:
                    r["horizons"][str(hh)] = {"mean": s["mean"], "t": s["t"], "hit": s["hit"], "blocks": s["blocks"]}
        tst = r["test"] or {}
        r["p"] = one_sided_p(tst.get("t"), max(1, (tst.get("blocks") or 2) - 1)) if tst else 1.0
        res[(sid, scope)] = r
    keys = [k for k, r in res.items() if (r["test"] or {}).get("blocks", 0) >= MIN_BLOCKS]
    qs = bh_q([res[k]["p"] for k in keys])
    for k, q in zip(keys, qs):
        res[k]["q"] = round(q, 4)
    for k, r in res.items():
        tr, te = r["train"] or {}, r["test"] or {}
        q = r.get("q")
        tb, tt, trt = te.get("blocks", 0), te.get("t"), tr.get("t")
        if tb < MIN_BLOCKS or (tr.get("blocks", 0) < 10):
            v = "too few"
        elif (tt is not None and tt >= T_TEST and (te.get("mean") or 0) > 0 and trt is not None and trt >= T_TRAIN
              and (tr.get("mean") or 0) > 0 and q is not None and q <= Q_MAX):
            v = "supported"
        elif (tt is not None and tt <= -T_TEST) or ((te.get("mean") or 0) < 0 and (tr.get("mean") or 0) < 0
                                                    and (tt or 0) <= -1 and (trt or 0) <= -1):
            v = "rejected"
        else:
            v = "inconclusive"
        r["verdict"] = v
    return res


# ------------------------------------------------------------------------------------------- breadth ---
def market_series(series, cal):
    """Breadth per session from the liquid US stocks: (up, down) counts aligned to cal."""
    up = np.zeros(len(cal))
    dn = np.zeros(len(cal))
    for t, (d, c, v, scope, ccy) in series.items():
        if scope != "equity" or ccy != "USD" or len(c) < 2:
            continue
        r = np.diff(c)
        dv = rolling_mean(c * v, 20)
        ok = (c[1:] >= MIN_PRICE) & (np.nan_to_num(dv[1:]) >= MIN_DV)
        pos = np.searchsorted(cal, d[1:])
        on = ok & (pos < len(cal))
        on[on] &= cal[pos[on]] == d[1:][on]
        np.add.at(up, pos[on & (r > 0)], 1)
        np.add.at(dn, pos[on & (r < 0)], 1)
    return up, dn


def market_events(cal, up, dn, vix, vix9):
    """{signal: [cal index]} for the SPY signals."""
    n = len(cal)
    tot = up + dn
    with np.errstate(invalid="ignore", divide="ignore"):
        br = np.where(tot >= 300, up / tot, np.nan)
    ev = {"panic_breadth": [], "breadth_thrust": [], "ninety_up_after_down": [], "vix_spike": [], "vix_term_inversion": []}
    panic = np.nan_to_num(br, nan=0.5) <= 0.10
    ev["panic_breadth"] = with_cooldown(np.nonzero(panic)[0], 5)
    ninety_up = np.nan_to_num(br, nan=0.5) >= 0.90
    nu = [i for i in np.nonzero(ninety_up)[0] if panic[max(0, i - 10):i].any()]
    ev["ninety_up_after_down"] = with_cooldown(nu, 21)
    ema = np.full(n, np.nan)
    a, e = 2 / 11, None
    for i in range(n):
        if math.isfinite(br[i]):
            e = br[i] if e is None else e + a * (br[i] - e)
        ema[i] = e if e is not None else np.nan
    th = []
    for i in range(10, n):
        if math.isfinite(ema[i]) and ema[i] > 0.615 and not (ema[i - 1] > 0.615):
            prior = ema[i - 10:i]
            if np.isfinite(prior).any() and np.nanmin(prior) < 0.40:
                th.append(i)
    ev["breadth_thrust"] = with_cooldown(th, 21)
    if vix is not None:
        sm = rolling_mean(vix, 10)
        with np.errstate(invalid="ignore"):
            m = (vix >= 1.3 * sm) & (vix >= 20)
        ev["vix_spike"] = with_cooldown(np.nonzero(np.nan_to_num(m, nan=0).astype(bool))[0], 5)
    if vix is not None and vix9 is not None:
        with np.errstate(invalid="ignore", divide="ignore"):
            m = (vix9 / vix) >= 1.10
        ev["vix_term_inversion"] = with_cooldown(np.nonzero(np.nan_to_num(m, nan=0).astype(bool))[0], 5)
    return ev, br, ema


def align(cal, d, c):
    """closes of (d, c) on cal - the last close on or before each session (NaN before the first)."""
    out = np.full(len(cal), np.nan)
    j = np.searchsorted(d, cal, side="right") - 1
    ok = j >= 0
    out[ok] = c[j[ok]]
    return out


# ------------------------------------------------------------------------------------------- the run ---
def drift_of(c):
    out = {}
    lc = np.log(c)
    for h in HORIZONS:
        if len(c) > h + 20:
            out[h] = float(np.mean(lc[h:] - lc[:-h]))
    return out


def tradeable_mask(c, v, scope, ccy):
    if scope not in ("equity", "etf"):
        return np.ones(len(c), dtype=bool)
    if ccy != "USD":
        return np.zeros(len(c), dtype=bool)
    dv = rolling_mean(c * v, 20)
    return (c >= MIN_PRICE) & (np.nan_to_num(dv) >= MIN_DV)


def scan_values(sid, i, x, c, v):
    def f(a, nd=2):
        try:
            y = float(a[i])
            return round(y, nd) if math.isfinite(y) else None
        except (TypeError, IndexError):
            return None
    out = {"close": round(float(c[i]), 4), "z": f(x["z"]), "sigma": f(x["sigma"], 4)}
    if sid.startswith("rsi2"):
        out["rsi2"] = f(x["rsi2"], 1)
    if sid in ("capitulation_volume", "climax_top"):
        out["volx"] = f(x["vr"], 1)
    if sid.startswith("stretch"):
        out["stretch"] = f(x["stretch"])
    if sid == "five_down":
        out["streak"] = int(x["streak"][i])
    return out


def run(books_dir, now=None, out_dir=OUT, write=True):
    t0 = time.time()
    now = now or now_utc()
    meta = load_meta(books_dir)
    files = history_files(books_dir)
    if MARKET not in files:
        raise RuntimeError(f"no {MARKET} history under {books_dir} - the books aren't checked out")
    md, mc, mv = load_series(files[MARKET])
    cal = md
    study = Study(cal)
    series, live = {}, []
    latest = str(cal[-1])
    recent = set(str(x) for x in cal[-(LOOKBACK_SESSIONS + 1):])
    arch = set(str(x) for x in cal[-ARCHIVE_BACKFILL:])
    counts = {}
    for t, p in files.items():
        d, c, v = load_series(p)
        if len(c) < 80:
            continue
        m = meta.get(t) or {}
        scope = scope_of(t, m)
        ccy = str(m.get("currency") or "USD").upper()
        if scope in ("equity", "etf") and ccy != "USD":
            continue
        series[t] = (d, c, v, scope, ccy)
        counts[scope] = counts.get(scope, 0) + 1
        ev, x = asset_events(c, v)
        ok = tradeable_mask(c, v, scope, ccy)
        drift = drift_of(c)
        for sid, idxs in ev.items():
            idxs = [i for i in idxs if ok[i]]
            study.add(sid, scope, d, c, idxs, drift)
            for i in idxs:
                if str(d[i]) in arch:
                    live.append({"t": t, "s": sid, "side": SIG[sid][1], "d": str(d[i]), "scope": scope, "h": SIG[sid][2],
                                 "v": scan_values(sid, i, x, c, v), "name": (m.get("name") or "")[:60]})
    # the market signals on SPY
    up, dn = market_series(series, cal)
    vix = align(cal, *series["^VIX"][:2]) if "^VIX" in series else None
    vix9 = align(cal, *series["^VIX9D"][:2]) if "^VIX9D" in series else None
    mev, br, ema = market_events(cal, up, dn, vix, vix9)
    mdrift = drift_of(mc)
    for sid, idxs in mev.items():
        study.add(sid, "index", md, mc, idxs, mdrift)
        for i in idxs:
            if str(md[i]) in arch:
                vals = {"close": round(float(mc[i]), 2), "breadth": round(float(br[i]) * 100, 1) if math.isfinite(br[i]) else None,
                        "up": int(up[i]), "down": int(dn[i])}
                if vix is not None and math.isfinite(vix[i]):
                    vals["vix"] = round(float(vix[i]), 2)
                if vix9 is not None and math.isfinite(vix9[i]):
                    vals["vix9d"] = round(float(vix9[i]), 2)
                if math.isfinite(ema[i]):
                    vals["ema10"] = round(float(ema[i]), 3)
                live.append({"t": MARKET, "s": sid, "side": "buy", "d": str(md[i]), "scope": "index", "h": SIG[sid][2], "v": vals,
                             "name": "SPDR S&P 500 ETF (market signal)"})
    res = judge(study)
    lib = library_doc(res, counts, latest, now)
    pool = active_doc(live, res, latest, now, series, cal)["events"]          # the archive's sessions, with verdicts
    act = active_doc([e for e in live if e["d"] in recent], res, latest, now, series, cal)
    led = ledger_update(_read(Path(out_dir) / "ledger.json", {}) or {}, act, series, cal, now)
    attach_live_record(lib, led)
    lib, act, led = _clean(lib), _clean(act), _clean(led)
    if write:
        Path(out_dir, "events").mkdir(parents=True, exist_ok=True)
        _write(Path(out_dir) / "library.json", lib)
        _write(Path(out_dir) / "active.json", act)
        _write(Path(out_dir) / "ledger.json", led)
        write_archive(Path(out_dir) / "events", _clean(pool), arch, latest, now)
    sup = sum(1 for s in lib["signals"] for sc in s["scopes"].values() if sc["verdict"] == "supported")
    log(f"signal lab {latest}: {len(series)} histories {counts} · {study.count()} events · "
        f"{sup} supported signal x scope · {len(act['events'])} recent events ({sum(1 for e in act['events'] if e['d'] == latest)} today) · "
        f"{time.time() - t0:.0f}s")
    return lib, act, led


def library_doc(res, counts, latest, now):
    sigs = []
    for sid, side, h, kind, name, formula, why in SIGNALS:
        scopes = {}
        for (s2, scope), r in sorted(res.items(), key=lambda kv: kv[0][1]):
            if s2 != sid:
                continue
            scopes[scope] = {"verdict": r["verdict"], "q": r.get("q"), "p": round(r["p"], 4), "train": r["train"], "test": r["test"],
                             "all": r["all"], "horizons": r["horizons"], "cost": COST_BPS.get(scope, 10)}
        sigs.append({"id": sid, "side": side, "h": h, "kind": kind, "name": name, "formula": formula, "why": why, "scopes": scopes})
    return {"_schema": SCHEMA, "build": BUILD, "generatedAt": now.isoformat(timespec="seconds"), "session": latest,
            "universe": counts, "trainEnd": TRAIN_END,
            "rules": {"minBlocks": MIN_BLOCKS, "q": Q_MAX, "tTest": T_TEST, "tTrain": T_TRAIN, "costBps": COST_BPS,
                      "liquidity": f"stocks and ETFs >= ${MIN_PRICE:.0f} and >= ${MIN_DV / 1e6:.0f}M a day (20-day average), USD listings"},
            "method": ("Event study on daily closes: the signed log move over the signal's horizon less the asset's own average "
                       "move (drift), net of a round trip's cost; t over non-overlapping blocks of h sessions (events that share a "
                       "market are one observation); train 2006-2017, test 2018-today; Benjamini-Hochberg q <= 10 % across all "
                       "signal x scope tests. Survivorship: the books hold today's listings, which flatters buy-the-dip on "
                       "single stocks."),
            "signals": sigs}


def active_doc(live, res, latest, now, series, cal):
    out = []
    for e in sorted(live, key=lambda e: (e["d"], e["s"], e["t"]), reverse=True):
        r = res.get((e["s"], e["scope"])) or {}
        te = r.get("test") or {}
        e = dict(e)
        e["verdict"] = r.get("verdict", "untested")
        e["exp"] = {"h": SIG[e["s"]][2], "mean": te.get("mean"), "t": te.get("t"), "hit": te.get("hit"), "blocks": te.get("blocks"), "q": r.get("q")}
        d0 = int(np.searchsorted(cal, e["d"]))
        e["until"] = str(cal[min(len(cal) - 1, d0 + e["h"])]) if d0 + e["h"] < len(cal) else None
        out.append(e)
    by = {}
    for e in out:
        if e["d"] == latest:
            k = (e["s"], e["side"])
            by[k] = by.get(k, 0) + 1
    return {"_schema": "valuatio-signal-active/v1", "build": BUILD, "generatedAt": now.isoformat(timespec="seconds"),
            "session": latest, "lookback": LOOKBACK_SESSIONS,
            "today": [{"s": k[0], "side": k[1], "n": n} for k, n in sorted(by.items(), key=lambda kv: -kv[1])],
            "events": out}


def ledger_update(led, act, series, cal, now):
    """Dated predictions: each event of the latest session, graded once its horizon has passed."""
    preds = {p["id"]: p for p in (led.get("predictions") or []) if isinstance(p, dict) and p.get("id")}
    latest = act["session"]
    for e in act["events"]:
        if e["d"] != latest:
            continue
        pid = f"{e['s']}|{e['t']}|{e['d']}"
        if pid not in preds:
            preds[pid] = {"id": pid, "s": e["s"], "t": e["t"], "d": e["d"], "side": e["side"], "h": e["h"], "scope": e["scope"],
                          "verdict": e["verdict"], "c0": e["v"].get("close"), "until": e.get("until"), "graded": None}
    for p in preds.values():
        if p.get("graded") or not p.get("c0"):
            continue
        s = series.get(p["t"])
        if not s:
            continue
        d, c = s[0], s[1]
        i0 = int(np.searchsorted(d, p["d"]))
        if i0 >= len(d) or str(d[i0]) != p["d"] or i0 + p["h"] >= len(c):
            continue
        f = math.log(c[i0 + p["h"]] / c[i0]) * (1 if p["side"] == "buy" else -1)
        p["graded"] = {"on": str(d[i0 + p["h"]]), "ret": round(f * 1e4, 1), "right": f > 0}
    keep = sorted(preds.values(), key=lambda p: p["d"])[-3000:]
    return {"_schema": "valuatio-signal-ledger/v1", "build": BUILD, "updatedAt": now.isoformat(timespec="seconds"), "predictions": keep}


def attach_live_record(lib, led):
    by = {}
    for p in led.get("predictions") or []:
        g = p.get("graded")
        if g:
            a = by.setdefault(p["s"], [0, 0, 0.0])
            a[0] += 1
            a[1] += 1 if g.get("right") else 0
            a[2] += g.get("ret") or 0
    for s in lib["signals"]:
        a = by.get(s["id"])
        s["live"] = {"graded": a[0], "right": a[1], "hit": round(a[1] / a[0] * 100, 1), "mean": round(a[2] / a[0], 1)} if a else None


def write_archive(d, pool, sessions, latest, now, keep=400):
    """events/<session>.json: each session's events, written once (the latest always; an older session only when its
    file is missing - the first run backfills, with today's verdicts, marked so); then index.json."""
    d = Path(d)
    by = {}
    for e in pool:
        by.setdefault(e["d"], []).append({k: v for k, v in e.items() if k != "name"})
    wrote = 0
    for sess in sorted(sessions):
        p = d / f"{sess}.json"
        if sess != latest and p.exists():
            continue
        _write(p, {"_schema": "valuatio-signal-events/v1", "session": sess, "build": BUILD, "backfilled": sess != latest,
                   "verdictsAsOf": latest, "events": by.get(sess, [])})
        wrote += 1
    prune_archive(d, keep=keep)
    have = sorted(p.stem for p in d.glob("????-??-??.json"))
    _write(d / "index.json", {"_schema": "valuatio-signal-archive/v1", "build": BUILD, "updatedAt": now.isoformat(timespec="seconds"),
                              "sessions": have})
    log(f"archive: {wrote} session file(s) written · {len(have)} on file ({have[0] if have else '-'} .. {have[-1] if have else '-'})")
    return wrote


def prune_archive(d, keep=400):
    fs = sorted(Path(d).glob("????-??-??.json"))
    for p in fs[:-keep]:
        try:
            p.unlink()
        except OSError:
            pass


def _write(p, doc):
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, separators=(",", ":"), ensure_ascii=False, allow_nan=False))
    tmp.replace(p)


def _clean(o):
    """NaN / inf -> None, recursively (allow_nan=False refuses them)."""
    if isinstance(o, float):
        return o if math.isfinite(o) else None
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    return o


def main():
    books = Path(os.environ.get("SIGNAL_BOOKS_DIR") or ROOT / "books")
    try:
        run(books, write=True)
    except Exception as e:                        # noqa: BLE001 - never fails the analytics job
        import traceback
        traceback.print_exc()
        log(f"::warning::signal lab not run: {type(e).__name__}: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
