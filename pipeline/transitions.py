#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   pipeline/transitions.py
#
#  z245 - TRANSITION MATRICES + THE PREDICTION TABLE ("what comes next") - TRAPP2-FIRM STATUS §1r entry 6, build order #5.
#  z247 - + credit.hy: the high-yield spread's band each session (build order #7, §1r entry 8 - credit spreads in the
#  prediction table too, as context). From this repo's FRED copy (data/warning/series/BAMLH0A0HYM2.json); horizons 5 and 21.
#  Owner 12-19: "there should be a general matrix and prediction table to consider for predicting what comes next ... for
#  the whole project ... quant trades, market quad status, bot trader, etc." + "It should also be considered for regime".
#
#  Two state families first - the ones with history:
#    regime         TRAPP2-1 data/regime_history.json (the daily regime read; the same file the Supabase regime_timeline
#                   mirrors). One step = the next snapshot; a gap of more than 4 calendar days breaks the chain (a missed
#                   week is not one step). Horizons: 1 and 5 steps.
#    quad.official  TRAPP2-1 data/macro/quad_history_full.json (the official GDP + CPI quad by month). One step = one
#                   calendar month; a missing month breaks the chain. Horizon: 1 month. The official quad is known about
#                   knownLagMonths after its month - a prediction is for the NEXT month after the newest one known, and is
#                   resolved when that month appears; nothing is ever predicted after the fact.
#
#  -> data/derived/transitions.json   per family: counts (state A followed by state B, k steps on), the row shares (raw)
#     and smoothed (+1 per cell), Wilson 95 % intervals on the current row, run lengths, the base rates, the stationary
#     mix, the current state and "from here" for each horizon, and a WALK-FORWARD test (each step predicted from the
#     history before it only) against two naive forecasts: persistence (it stays) and the base rates. Rewritten only
#     when something other than its clock changed.
#  -> data/predictions/log.jsonl       THE PREDICTION TABLE - one line per prediction, APPEND-ONLY (STATUS §1r entry 3:
#     keep forever). id = subject + horizon + the state's date, so a re-run adds nothing twice. Each line carries what it
#     knew: the state, the distribution, the base rates at the time (to score it later without hindsight).
#  -> data/predictions/outcomes.jsonl  one line per resolved prediction, APPEND-ONLY: the actual state, hit, the
#     probability it gave the actual, the multi-class Brier score and the log loss - and the same for persistence and the
#     base rates, so skill is measured against something.
#  -> data/predictions/scorecard.json  rebuilt from the two logs every run: per subject made / resolved / hit rate /
#     Brier / skill vs persistence and base rates / calibration by confidence / the latest rows.
#  Other parts of the project (the bot, QUANT, the nowcast quad) add rows to the same table later with their own
#  subject: the schema is subject-agnostic. Never fails the job (exit 0, a warning).
#
#  z299 (Claude Duet, main channel, 12-25 - TRAPP2-FIRM STATUS §1r entry 81, Collin 12-23 2138 ET "Can we make these a bit
#  more elaborate" -> "All three"): RICHER PREDICTION TABLES.
#    (1) more horizons: 1 week (5 sessions), 1 month (21) and 1 quarter (63) where the step allows - regime 1/5/21/63,
#        credit.hy 1/5/21/63, quad.official 1 and 3 months.
#    (2) more things predicted, from this repo's own FRED copies (no network): credit.baa (Moody's Baa - 10-year spread,
#        BAA10Y, since 1986), rates.curve (10-year - 3-month, T10Y3M, since 1982), rates.10y (the 10-year yield's move over
#        the last 21 sessions, DGS10, since 1962). Their bands are written below, in plain numbers. Sectors and single
#        tickers are NOT here yet: their histories live in the books, not in this repo (left for a later chip).
#    (3) more shown: each walk-forward test says how many of its outcomes are independent (overlapping k-step windows
#        are not k separate tests) and flags a thin one; every prediction row keeps what drove it (how long the state has
#        held, the matrix row's count and 95 % interval, the history window); the scorecard splits each subject by
#        horizon with a 95 % interval on the hit rate, and a month-by-month hit-rate history.
#  Unchanged: context only - nothing here feeds the bot or QUANT until a family + horizon beats both naive forecasts
#  LIVE (§1b); the logs stay append-only, one row per id.
#
#  z306 (Claude Duet, main channel, 12-25 - Collin's 1236 ET pick "Sector predictions"): SECTORS AGAINST THE S&P 500.
#    One family per Select Sector SPDR (sector.XLK ... sector.XLC): each session, how the sector did against SPY over
#    the last 21 sessions (its return / SPY's return - 1, both from that day's closes and the ones 21 sessions before -
#    only what was known that day): lagging (-2 % or worse), inline, leading (+2 % or better). Horizons 5, 21 and 63
#    sessions: 21 on is the next month's relative move, a momentum test with no overlap with today's state. From the
#    books' daily closes (TRAPP2 data/history/<ETF>.json on GitHub - the same files the site's charts draw); a sector
#    without a file is left out and listed as missing. Context only, as above: nothing feeds the bot.
# ============================================================
import json
import math
import os
import sys
import urllib.error
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

BUILD = "z306"
SCHEMA = "valuatio-transitions/v1"
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "derived" / "transitions.json"
PRED = ROOT / "data" / "predictions"
LOG = PRED / "log.jsonl"
OUTCOMES = PRED / "outcomes.jsonl"
SCORECARD = PRED / "scorecard.json"
RAW_T1 = "https://raw.githubusercontent.com/TheMostLocal/TRAPP2-1/main/data"
RAW_BOOKS = "https://raw.githubusercontent.com/TheMostLocal"     # z306: the books (public)
REGIME_ORDER = ["risk_on_melt_up", "expansion", "neutral", "risk_off"]
QUAD_ORDER = ["1", "2", "3", "4"]
HY_ORDER = ["tight", "normal", "wide", "stressed", "distressed"]   # z247: the Credit page's bands (credit_context.hy_band)
HY_SERIES = ROOT / "data" / "warning" / "series" / "BAMLH0A0HYM2.json"
SERIES_DIR = ROOT / "data" / "warning" / "series"
# z299: the new families' bands (percentage points), written once here
BAA_ORDER = ["tight", "normal", "wide", "stressed"]           # Baa - 10y: < 1.75 · < 2.50 · < 3.50 · 3.50+
CURVE_ORDER = ["inverted", "flat", "normal", "steep"]         # 10y - 3m: < 0 · < 1.00 · < 2.50 · 2.50+
TEN_ORDER = ["falling", "steady", "rising"]                   # 10y change over 21 sessions: <= -0.25 · between · >= +0.25
SECTOR_ORDER = ["lagging", "inline", "leading"]               # z306: vs SPY over 21 sessions: <= -2 % · between · >= +2 %
SECTOR_LOOKBACK = 21
SECTOR_BAND = 0.02
SECTORS = {"XLK": "Technology", "XLF": "Financials", "XLV": "Healthcare", "XLY": "Consumer Discretionary",
           "XLP": "Consumer Staples", "XLE": "Energy", "XLI": "Industrials", "XLB": "Materials", "XLU": "Utilities",
           "XLRE": "Real Estate", "XLC": "Communication Services"}
SECTOR_BOOK = "TRAPP2"                                        # the book whose data/history has all eleven + SPY (12-25 check)
THIN_INDEPENDENT = 30                                         # fewer independent outcomes than this: the test is thin"
REGIME_MAX_GAP_DAYS = 4                       # Friday -> Tuesday after a Monday holiday is still one step
ALPHA = 1.0                                   # +1 per cell (Laplace) for the forecasts; the raw shares are shown too
FAMILIES = {
    "regime": {"label": "Regime (daily read)", "step": "snapshot", "horizons": [1, 5, 21, 63], "order": REGIME_ORDER},
    "quad.official": {"label": "Macro quad (official, monthly)", "step": "month", "horizons": [1, 3], "order": QUAD_ORDER},
    # z247 (build order #7, STATUS §1r entry 8: credit spreads "considered and shown" - in the prediction table too): the
    # high-yield spread's band each session (tight < 300 bp, normal < 450, wide < 650, stressed < 900, distressed),
    # from this repo's FRED copy (~3 years). Context: nothing here feeds the bot.
    "credit.hy": {"label": "High-yield credit band (daily, ICE BofA via FRED)", "step": "session", "horizons": [1, 5, 21, 63], "order": HY_ORDER},
    # z299 - context, both directions shown against the base rates (§1r entries 8 and 11: no doomer bias)
    "credit.baa": {"label": "Baa corporate spread band (Moody's Baa - 10y, FRED BAA10Y)", "step": "session", "horizons": [1, 5, 21, 63],
                   "order": BAA_ORDER, "series": "BAA10Y"},
    "rates.curve": {"label": "Yield curve band (10y - 3m, FRED T10Y3M)", "step": "session", "horizons": [1, 5, 21, 63],
                    "order": CURVE_ORDER, "series": "T10Y3M"},
    "rates.10y": {"label": "10-year yield, its move over the last 21 sessions (FRED DGS10)", "step": "session", "window": 21, "horizons": [1, 5, 21, 63],
                  "order": TEN_ORDER, "series": "DGS10"},
}
# z306: one family per sector ETF, against SPY
for _tk, _nm in SECTORS.items():
    FAMILIES[f"sector.{_tk}"] = {"label": f"{_nm} ({_tk}) vs the S&P 500 (SPY), last 21 sessions", "step": "session", "window": SECTOR_LOOKBACK,
                                 "horizons": [5, 21, 63], "order": SECTOR_ORDER, "ticker": _tk, "sector": _nm}


# ------------------------------------------------------------------------------------------------- sequences ---
def _day(s):
    try:
        return date.fromisoformat(str(s)[:10])
    except Exception:                                   # noqa: BLE001
        return None


def regime_sequence(hist):
    """[(YYYY-MM-DD, regime)] from regime_history.json (a list of dated snapshots) - one per day (the last one of a day
    wins), sorted, unknown / empty regimes dropped."""
    by_day = {}
    for h in hist or []:
        if not isinstance(h, dict):
            continue
        d, r = _day(h.get("date")), h.get("regime")
        if d and isinstance(r, str) and r.strip():
            by_day[d.isoformat()] = r.strip()
    return sorted(by_day.items())


def quad_sequence(doc):
    """[(YYYY-MM, '1'..'4')] from quad_history_full.json ({rows: [{date, quad}]}) or a plain list of rows."""
    rows = doc.get("rows") if isinstance(doc, dict) else doc
    by_month = {}
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        d, q = str(r.get("date") or "")[:7], r.get("quad")
        if len(d) == 7 and str(q) in QUAD_ORDER:
            by_month[d] = str(q)
    return sorted(by_month.items())


def credit_sequence(doc):
    """[(YYYY-MM-DD, band)] from data/warning/series/BAMLH0A0HYM2.json ({obs: [[date, value %], ...]}) - z247."""
    try:
        import credit_context                           # one definition of the bands
        band = credit_context.hy_band
    except Exception:                                   # noqa: BLE001
        def band(v):
            bp = v * 100
            return "tight" if bp < 300 else "normal" if bp < 450 else "wide" if bp < 650 else "stressed" if bp < 900 else "distressed"
    out = {}
    for o in (doc or {}).get("obs") or []:
        try:
            d, v = str(o[0])[:10], float(o[1])
        except (TypeError, ValueError, IndexError):
            continue
        if _day(d) and v == v:
            out[d] = band(v)
    return sorted(out.items())


def baa_band(v):
    return "tight" if v < 1.75 else "normal" if v < 2.5 else "wide" if v < 3.5 else "stressed"


def curve_band(v):
    return "inverted" if v < 0 else "flat" if v < 1.0 else "normal" if v < 2.5 else "steep"


def _obs(doc):
    out = {}
    for o in (doc or {}).get("obs") or []:
        try:
            d, v = str(o[0])[:10], float(o[1])
        except (TypeError, ValueError, IndexError):
            continue
        if _day(d) and v == v:
            out[d] = v
    return sorted(out.items())


def band_sequence(doc, band):
    """z299: [(YYYY-MM-DD, band)] from a FRED copy ({obs: [[date, value], ...]})."""
    return [(d, band(v)) for d, v in _obs(doc)]


def ten_year_sequence(doc, lookback=21, step=0.25):
    """z299: the 10-year yield's move over the last `lookback` observations -> falling / steady / rising (+-0.25 pt).
    Only what was known that day: today's yield against the one `lookback` sessions before it."""
    obs = _obs(doc)
    out = []
    for i in range(lookback, len(obs)):
        ch = obs[i][1] - obs[i - lookback][1]
        out.append((obs[i][0], "falling" if ch <= -step else "rising" if ch >= step else "steady"))
    return out


def _closes(rows):
    """z306: {YYYY-MM-DD: close} from a book's daily file ([{date, close}, ...])."""
    out = {}
    for r in rows or []:
        try:
            d, c = str(r.get("date"))[:10], float(r.get("close") if r.get("close") is not None else r.get("price"))
        except (TypeError, ValueError, AttributeError):
            continue
        if _day(d) and c > 0:
            out[d] = c
    return out


def sector_relative(sector_rows, spy_rows, lookback=SECTOR_LOOKBACK):
    """z306: [(date, relative return)] - the sector's return over the last `lookback` common sessions divided by SPY's,
    minus 1. Both closes known that day; only days with both prices count as sessions."""
    a, b = _closes(sector_rows), _closes(spy_rows)
    days = sorted(set(a) & set(b))
    return [(days[i], (a[days[i]] / a[days[i - lookback]]) / (b[days[i]] / b[days[i - lookback]]) - 1)
            for i in range(lookback, len(days))]


def sector_band(rel, band=SECTOR_BAND):
    return "lagging" if rel <= -band else "leading" if rel >= band else "inline"


def sector_sequence(sector_rows, spy_rows):
    """z306: [(date, lagging / inline / leading)]"""
    return [(d, sector_band(r)) for d, r in sector_relative(sector_rows, spy_rows)]


def _month_index(ym):
    return int(ym[:4]) * 12 + int(ym[5:7]) - 1


def _next_month(ym):
    i = _month_index(ym) + 1
    return f"{i // 12:04d}-{i % 12 + 1:02d}"


def segments(seq, family):
    """Split a dated sequence where the step breaks: regime - more than REGIME_MAX_GAP_DAYS between snapshots;
    quad - a missing month. -> [[(date, state), ...], ...]"""
    out, cur = [], []
    for k, (d, s) in enumerate(seq):
        if cur:
            prev = cur[-1][0]
            if family == "quad.official":
                broken = _month_index(d) - _month_index(prev) != 1
            else:
                broken = (_day(d) - _day(prev)).days > REGIME_MAX_GAP_DAYS
            if broken:
                out.append(cur)
                cur = []
        cur.append((d, s))
    if cur:
        out.append(cur)
    return out


def states_for(seq, order):
    """Every known state in its fixed order (a stable matrix shape even before a state is seen) + any new one."""
    seen = {s for _, s in seq}
    return list(order) + sorted(seen - set(order))


# ---------------------------------------------------------------------------------------------------- matrices ---
def count_pairs(segs, k, states):
    """counts[i][j] = times state i was followed by state j exactly k steps later (inside one unbroken segment)."""
    ix = {s: n for n, s in enumerate(states)}
    c = [[0] * len(states) for _ in states]
    for seg in segs:
        for t in range(len(seg) - k):
            c[ix[seg[t][1]]][ix[seg[t + k][1]]] += 1
    return c


def row_shares(counts, alpha=0.0):
    out = []
    for row in counts:
        tot = sum(row) + alpha * len(row)
        out.append([round((v + alpha) / tot, 4) if tot else None for v in row])
    return out


def wilson(k, n, z=1.96):
    if not n:
        return [None, None]
    p = k / n
    den = 1 + z * z / n
    mid = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return [round(max(0.0, mid - half), 4), round(min(1.0, mid + half), 4)]


def base_rates(seq, states):
    n = len(seq)
    return {s: round(sum(1 for _, x in seq if x == s) / n, 4) if n else None for s in states}


def run_lengths(segs, states):
    """Completed runs per state (a run cut by the end of a segment or the data is not complete) + the current run."""
    done = {s: [] for s in states}
    for si, seg in enumerate(segs):
        run_s, run_n = None, 0
        for k, (_, s) in enumerate(seg):
            if s == run_s:
                run_n += 1
            else:
                if run_s is not None and run_n and k - run_n > 0:        # a run that started inside the segment
                    done[run_s].append(run_n)
                run_s, run_n = s, 1
    out = {}
    for s in states:
        r = sorted(done[s])
        out[s] = {"runs": len(r), "mean": round(sum(r) / len(r), 2) if r else None,
                  "median": r[len(r) // 2] if r else None, "max": max(r) if r else None}
    cur = None
    if segs and segs[-1]:
        last = segs[-1]
        s, n = last[-1][1], 0
        for _, x in reversed(last):
            if x != s:
                break
            n += 1
        cur = {"state": s, "steps": n, "since": last[-n][0], "complete": n < len(last)}
    return out, cur


def stationary(P, iters=500):
    """The long-run mix implied by the smoothed one-step matrix (power iteration)."""
    n = len(P)
    if not n or any(row is None or any(v is None for v in row) for row in P):
        return None
    v = [1.0 / n] * n
    for _ in range(iters):
        v = [sum(v[i] * P[i][j] for i in range(n)) for j in range(n)]
    tot = sum(v)
    return [round(x / tot, 4) for x in v]


def dist_from_row(counts_row, states, alpha=ALPHA):
    tot = sum(counts_row) + alpha * len(states)
    return {s: (counts_row[n] + alpha) / tot for n, s in enumerate(states)} if tot else None


def _round(d):
    return {k: round(v, 4) for k, v in d.items()} if d else None


# -------------------------------------------------------------------------------------------- scoring rules ---
def brier(dist, actual, states):
    return round(sum(((dist.get(s) or 0.0) - (1.0 if s == actual else 0.0)) ** 2 for s in states), 4)


def log_loss(dist, actual, eps=1e-4):
    return round(-math.log(max(eps, dist.get(actual) or 0.0)), 4)


def one_hot(state, states):
    return {s: (1.0 if s == state else 0.0) for s in states}


def walk_forward_steps(segs, states, k, warmup):
    """Each step predicted from what was KNOWN on its day only: the pairs whose outcome date is on or before it (for
    k > 1 a pair that started earlier may end later - it waits), persistence (one-hot on today's state) and the base
    rates of the states seen so far. -> [(origin date, today's state, actual, {forecast: (hit, brier)})]"""
    pairs = []
    for seg in segs:
        for t in range(len(seg) - k):
            pairs.append((seg[t][0], seg[t][1], seg[t + k][1], seg[t + k][0]))
    pairs.sort()
    ix = {s: n for n, s in enumerate(states)}
    c = [[0] * len(states) for _ in states]
    seen = {s: 0 for s in states}
    steps, pending = [], []                            # pending: (outcome date, a, b) not yet known
    for n, (d, a, b, d_out) in enumerate(pairs):
        pending.sort()
        while pending and pending[0][0] <= d:          # outcomes known by today join the counts
            _, a0, b0 = pending.pop(0)
            c[ix[a0]][ix[b0]] += 1
        if n >= warmup:
            m = dist_from_row(c[ix[a]], states)
            tot = sum(seen.values())
            br = {s: (seen[s] + ALPHA) / (tot + ALPHA * len(states)) for s in states}
            res = {}
            for name, dist in (("model", m), ("persistence", one_hot(a, states)), ("baseRates", br)):
                top = max(states, key=lambda s: (dist[s], s == a))
                res[name] = (top == b, brier(dist, b, states))
            steps.append((d, a, b, res))
        pending.append((d_out, a, b))
        seen[a] += 1
    return steps


def apart(name, k):
    """z348: how many steps two outcomes must be apart to be separate evidence: the horizon, and for a state that is itself
    read over a window (the 10-year's and a sector's last 21 sessions) at least that window - a 1-session step of a 21-session
    move is the same 20 sessions again."""
    return max(int(k), int((FAMILIES.get(name) or {}).get("window") or 1))


def walk_forward(segs, states, k, warmup, gap=None):
    """Hit rates and mean Brier of the walk-forward steps, for the matrix, persistence and the base rates."""
    steps = walk_forward_steps(segs, states, k, warmup)
    out = {"tested": len(steps), "warmup": warmup}
    for name in ("model", "persistence", "baseRates"):
        r = [st[3][name] for st in steps]
        out[name] = {"hitRate": round(sum(h for h, _ in r) / len(r), 4) if r else None,
                     "brier": round(sum(b for _, b in r) / len(r), 4) if r else None}
    # z299: overlapping k-step windows are not k separate tests - every k-th one is independent (z348: every `gap`-th)
    out["independent"] = len(steps[::max(gap or k, 1)])
    out["thin"] = out["independent"] < THIN_INDEPENDENT
    m, p, b = out["model"]["brier"], out["persistence"]["brier"], out["baseRates"]["brier"]
    out["beatsPersistence"] = None if m is None or p is None else m < p
    out["beatsBaseRates"] = None if m is None or b is None else m < b
    return out


# ----------------------------------------------------------------------------------------------------- blocks ---
def family_block(name, seq):
    fam = FAMILIES[name]
    states = states_for(seq, fam["order"])
    segs = segments(seq, name)
    runs, cur = run_lengths(segs, states)
    blk = {"label": fam["label"], "step": fam["step"], "states": states, "observations": len(seq),
           "first": seq[0][0] if seq else None, "last": seq[-1][0] if seq else None, "segments": len(segs),
           "baseRates": base_rates(seq, states), "runLengths": runs, "current": cur, "horizons": {}}
    for k in fam["horizons"]:
        c = count_pairs(segs, k, states)
        P = row_shares(c, ALPHA)
        h = {"k": k, "pairs": sum(map(sum, c)), "counts": c, "shares": row_shares(c, 0.0), "smoothed": P}
        if k == 1:
            blk["stationary"] = stationary(P)
        if cur:
            i = states.index(cur["state"])
            row = c[i]
            n = sum(row)
            ne = max(1.0, n / apart(name, k)) if n else 0      # z348: overlapping windows are not n separate cases
            h["fromHere"] = {"state": cur["state"], "n": n, "independent": int(ne), "dist": _round(dist_from_row(row, states)),
                             "interval95": {s: wilson(row[j] / n * ne if n else 0, ne) for j, s in enumerate(states)}}
            d = h["fromHere"]["dist"]
            h["fromHere"]["top"] = max(states, key=lambda s: (d[s], s == cur["state"])) if d else None
        h["walkForward"] = walk_forward(segs, states, k, warmup=max(12, 3 * len(states)), gap=apart(name, k))
        blk["horizons"][str(k)] = h
    return blk


# ------------------------------------------------------------------------------------- the prediction table ---
def load_jsonl(path):
    rows = []
    try:
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                try:
                    rows.append(json.loads(line))
                except Exception:                       # noqa: BLE001 - a bad line is kept in the file, skipped here
                    pass
    except FileNotFoundError:
        pass
    return rows


def append_jsonl(path, rows):
    """Append-only: open in 'a' mode, one JSON object per line. Existing lines are never rewritten."""
    if not rows:
        return 0
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, separators=(",", ":"), sort_keys=True) + "\n")
    return len(rows)


def new_predictions(blocks, seqs, existing_ids, now_iso):
    """One prediction per family and horizon for the step after the newest known state - never for a period that is
    already known. The id fixes subject + horizon + the date of the state it starts from."""
    out = []
    for name, blk in blocks.items():
        cur = blk.get("current")
        if not cur:
            continue
        seq = seqs[name]
        as_of, state = seq[-1]
        for k_s, h in blk["horizons"].items():
            fh = h.get("fromHere")
            if not fh or not fh.get("dist"):
                continue
            pid = f"{name}:{k_s}:{as_of}"
            if pid in existing_ids:
                continue
            row = {"id": pid, "subject": name, "source": "transitions", "horizon": int(k_s), "step": blk["step"],
                   "madeAt": now_iso, "asOf": as_of, "state": state, "dist": fh["dist"], "top": fh["top"],
                   "p": fh["dist"][fh["top"]], "n": fh["n"], "baseRates": blk["baseRates"],
                   "method": f"markov-{k_s} on {blk['observations']} obs {blk['first']}..{blk['last']}, +{ALPHA:g} per cell",
                   # z299: what drove the call, kept on the row as first written (never rewritten)
                   "drivers": {"heldSteps": cur.get("steps"), "rowCount": fh["n"], "interval95": fh.get("interval95"),
                               "window": [blk["first"], blk["last"]], "walkForward": {
                                   kk: (h.get("walkForward") or {}).get(kk) for kk in ("tested", "independent", "thin", "beatsPersistence", "beatsBaseRates")}},
                   "build": BUILD}
            if name == "quad.official":
                t = as_of
                for _ in range(int(k_s)):
                    t = _next_month(t)
                row["target"] = t
            else:
                row["target"] = f"the {blk['step']} {k_s} step(s) after {as_of}"
            out.append(row)
            existing_ids.add(pid)
    return out


def resolve(log_rows, done_ids, seqs, now_iso):
    """Outcome rows for predictions whose target is now known. regime: the k-th snapshot after asOf inside the same
    unbroken stretch (a break -> 'void', not scored); quad: the target month's quad."""
    out = []
    for p in log_rows:
        pid = p.get("id")
        if not pid or pid in done_ids or p.get("subject") not in seqs:
            continue
        seq, states = seqs[p["subject"]], list((p.get("dist") or {}).keys())
        actual, void = None, None
        if p["subject"] == "quad.official":
            actual = dict(seq).get(p.get("target"))
        else:
            dates = [d for d, _ in seq]
            if p.get("asOf") in dates:
                i, k = dates.index(p["asOf"]), int(p.get("horizon") or 1)
                if i + k < len(seq):
                    chain = seq[i:i + k + 1]
                    gaps = [(_day(b[0]) - _day(a[0])).days for a, b in zip(chain, chain[1:])]
                    if max(gaps) > REGIME_MAX_GAP_DAYS:
                        void = f"a {max(gaps)}-day gap in the snapshots"
                    else:
                        actual = seq[i + k][1]
        if actual is None and not void:
            continue
        row = {"id": pid, "subject": p["subject"], "resolvedAt": now_iso, "build": BUILD}
        if void:
            row.update(void=void)
        else:
            dist, base = p.get("dist") or {}, p.get("baseRates") or {}
            if actual not in states:
                states = states + [actual]
            row.update(actual=actual, hit=p.get("top") == actual, pActual=round(dist.get(actual, 0.0), 4),
                       brier=brier(dist, actual, states), logLoss=log_loss(dist, actual),
                       persistence={"hit": p.get("state") == actual, "brier": brier(one_hot(p.get("state"), states), actual, states)},
                       baseRates={"brier": brier(base, actual, states)} if base else None)
        out.append(row)
        done_ids.add(pid)
    return out


STEP_DAYS = {"session": 365.25 / 252, "snapshot": 365.25 / 252, "month": 365.25 / 12}


def separate(r):
    """z348: how many of the resolved predictions don't overlap: one a day at a 63-session horizon is one test a quarter."""
    n, last = 0, {}
    for p, _ in sorted(r, key=lambda x: str(x[0].get("asOf") or "")):
        try:
            d = datetime.fromisoformat(str(p.get("asOf"))[:10])
        except ValueError:
            continue
        key = (p.get("subject"), p.get("horizon"))
        span = apart(p.get("subject"), p.get("horizon") or 1) * STEP_DAYS.get(p.get("step"), 1.0)
        if key not in last or (d - last[key]).days >= span - 1:
            n, last[key] = n + 1, d
    return n


def _hit_stats(r):
    """z299: hit rate with its Wilson 95 % interval, Brier against both naive forecasts, skill. z348: the interval rests on
    the predictions that don't overlap."""
    avg = lambda xs: round(sum(xs) / len(xs), 4) if xs else None    # noqa: E731
    hits = sum(1 for _, o in r if o["hit"])
    mb = avg([o["brier"] for _, o in r])
    pb = avg([o["persistence"]["brier"] for _, o in r])
    bb = avg([o["baseRates"]["brier"] for _, o in r if o.get("baseRates")])
    return {"resolved": len(r), "hitRate": avg([1.0 if o["hit"] else 0.0 for _, o in r]),
            "independent": separate(r), "hitRate95": wilson(hits / len(r) * (separate(r) or 1), separate(r) or 1) if r else None,
            "persistenceHitRate": avg([1.0 if o["persistence"]["hit"] else 0.0 for _, o in r]),
            "brier": mb, "brierPersistence": pb, "brierBaseRates": bb,
            "skillVsPersistence": round(1 - mb / pb, 4) if mb is not None and pb else None,
            "skillVsBaseRates": round(1 - mb / bb, 4) if mb is not None and bb else None}


def _by_horizon(s):
    out = {}
    for p, o in s["rows"]:
        out.setdefault(str(p.get("horizon")), []).append((p, o))
    made = {}
    for p in s.get("all", []):
        made[str(p.get("horizon"))] = made.get(str(p.get("horizon")), 0) + 1
    res = {}
    for k in sorted(set(out) | set(made), key=lambda x: int(x) if str(x).isdigit() else 0):
        res[k] = dict(made=made.get(k, 0), **_hit_stats(out.get(k, [])))
    return res


def _monthly(r):
    """z299: hit rate by the month each prediction resolved in, with the naive 'it stays' beside it."""
    by = {}
    for p, o in r:
        by.setdefault(str(o.get("resolvedAt") or "")[:7], []).append((p, o))
    return [{"month": m, "resolved": len(x), "hitRate": _hit_stats(x)["hitRate"], "persistenceHitRate": _hit_stats(x)["persistenceHitRate"]}
            for m, x in sorted(by.items()) if m]


def scorecard(log_rows, outcome_rows, now_iso):
    outs = {o["id"]: o for o in outcome_rows if o.get("id")}
    subj = {}
    for p in log_rows:
        s = subj.setdefault(p.get("subject") or "?", {"made": 0, "resolved": 0, "void": 0, "rows": [], "all": []})
        s["made"] += 1
        s["all"].append(p)
        o = outs.get(p.get("id"))
        if o and o.get("void"):
            s["void"] += 1
        elif o:
            s["resolved"] += 1
            s["rows"].append((p, o))
    card = {}
    for name, s in subj.items():
        r = s["rows"]
        avg = lambda xs: round(sum(xs) / len(xs), 4) if xs else None    # noqa: E731
        mb = avg([o["brier"] for _, o in r])
        pb = avg([o["persistence"]["brier"] for _, o in r])
        bb = avg([o["baseRates"]["brier"] for _, o in r if o.get("baseRates")])
        bins = []
        for lo, hi in ((0.0, 0.5), (0.5, 0.7), (0.7, 0.9), (0.9, 1.01)):
            b = [(p, o) for p, o in r if lo <= (p.get("p") or 0) < hi]
            if b:
                bins.append({"from": lo, "to": min(hi, 1.0), "n": len(b), "avgP": avg([p.get("p") or 0 for p, _ in b]),
                             "hitRate": avg([1.0 if o["hit"] else 0.0 for _, o in b])})
        latest = sorted(log_rows, key=lambda p: (p.get("madeAt") or "", p.get("id") or ""))
        latest = [p for p in latest if p.get("subject") == name][-8:]
        card[name] = {
            "made": s["made"], "resolved": s["resolved"], "void": s["void"], "open": s["made"] - s["resolved"] - s["void"],
            "hitRate": avg([1.0 if o["hit"] else 0.0 for _, o in r]),
            "persistenceHitRate": avg([1.0 if o["persistence"]["hit"] else 0.0 for _, o in r]),
            "brier": mb, "brierPersistence": pb, "brierBaseRates": bb,
            "skillVsPersistence": round(1 - mb / pb, 4) if mb is not None and pb else None,
            "skillVsBaseRates": round(1 - mb / bb, 4) if mb is not None and bb else None,
            "logLoss": avg([o["logLoss"] for _, o in r]), "calibration": bins,
            "byHorizon": _by_horizon(s),                    # z299
            "history": _monthly(r),                         # z299
            "latest": [{"id": p["id"], "madeAt": p.get("madeAt"), "state": p.get("state"), "top": p.get("top"), "p": p.get("p"),
                        "actual": (outs.get(p["id"]) or {}).get("actual"), "hit": (outs.get(p["id"]) or {}).get("hit")}
                       for p in latest]}
    return {"schema": "valuatio-prediction-scorecard/v1", "build": BUILD, "generatedAt": now_iso,
            "note": ("Live predictions only (the table is append-only). Skill = 1 - Brier / Brier of the naive forecast: above 0 beats it. "
                     "byHorizon splits each subject by horizon (hitRate95 = Wilson 95 % interval on the `independent` ones - predictions whose windows don't overlap); history = hit rate by the month resolved."),
            "subjects": card}


# ---------------------------------------------------------------------------------------------------------- I/O ---
def fetch_json(url, timeout=60, waits=(5, 15, 40)):
    """z327 (Opus; ⏰ 130 (cc)): GitHub's file server answers 503 for a while now and then. A lost SPY read dropped all
    eleven sector families from transitions.json - and once the day's regime snapshot is in, the later runs of the day
    stand down, so What Next went without them until the next morning. Asked again after 5, 15 and 40 s, as
    earnings_common.read_book does (z321); a file that isn't there (404 and the like) is not asked twice."""
    import time
    import urllib.error
    for wait in (*waits, None):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "valuatio-transitions"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:                          # noqa: BLE001
            gone = isinstance(e, urllib.error.HTTPError) and e.code in (401, 403, 404, 410, 451)
            if gone or wait is None:
                print(f"  {url.rsplit('/', 1)[-1]}: not read ({type(e).__name__}{' ' + str(e.code) if isinstance(e, urllib.error.HTTPError) else ''})"
                      + ("" if gone else f" after {len(waits) + 1} tries"))
                return None
            time.sleep(wait)


def write_if_changed(path, doc, volatile=("generatedAt",)):
    """Write only when something other than the clock changed - the trends job runs every 30 minutes."""
    path = Path(path)
    try:
        old = json.loads(path.read_text(encoding="utf-8"))
    except Exception:                                   # noqa: BLE001
        old = None
    strip = lambda d: {k: v for k, v in d.items() if k not in volatile} if isinstance(d, dict) else d   # noqa: E731
    if old is not None and strip(old) == strip(doc):
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=1, sort_keys=False) + "\n", encoding="utf-8")
    return True


def run(regime_hist, quad_doc, now=None, out=OUT, log=LOG, outcomes=OUTCOMES, card_path=SCORECARD, hy_doc=None, series=None,
        sectors=None):
    now_iso = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
    seqs = {}
    rs = regime_sequence(regime_hist)
    if len(rs) >= 10:
        seqs["regime"] = rs
    qs = quad_sequence(quad_doc)
    if len(qs) >= 10:
        seqs["quad.official"] = qs
    cs = credit_sequence(hy_doc)                        # z247
    if len(cs) >= 10:
        seqs["credit.hy"] = cs
    series = series or {}                               # z299: {FRED id: doc} - this repo's own copies
    for name, fn in (("credit.baa", lambda d: band_sequence(d, baa_band)), ("rates.curve", lambda d: band_sequence(d, curve_band)),
                     ("rates.10y", ten_year_sequence)):
        doc_ = series.get(FAMILIES[name]["series"])
        sq = fn(doc_) if doc_ else []
        if len(sq) >= 10:
            seqs[name] = sq
    sectors = sectors or {}                             # z306: {ETF or 'SPY': the book's daily rows}
    rel_now = {}
    for tk in SECTORS:
        if sectors.get(tk) and sectors.get("SPY"):
            rel = sector_relative(sectors[tk], sectors["SPY"])
            if len(rel) >= 10:
                seqs[f"sector.{tk}"] = [(d, sector_band(r)) for d, r in rel]
                rel_now[tk] = rel[-1]
    blocks = {name: family_block(name, seq) for name, seq in seqs.items()}
    for tk, (d, r) in rel_now.items():                  # z306: the sector's figure behind today's state
        blocks[f"sector.{tk}"].update({"ticker": tk, "sector": SECTORS[tk], "relative21": round(r, 5), "relativeAsOf": d,
                                       "band": SECTOR_BAND, "lookback": SECTOR_LOOKBACK})
    doc = {"schema": SCHEMA, "build": BUILD, "generatedAt": now_iso,
           "note": ("Counts of state A followed by state B k steps later; 'smoothed' adds 1 per cell. The walk-forward test "
                    "predicts each step from the history before it only, against persistence (it stays) and the base rates."),
           "families": blocks, "missing": [n for n in FAMILIES if n not in blocks]}
    wrote = write_if_changed(out, doc)
    log_rows = load_jsonl(log)
    out_rows = load_jsonl(outcomes)
    resolved = resolve(log_rows, {o["id"] for o in out_rows if o.get("id")}, seqs, now_iso)
    append_jsonl(outcomes, resolved)
    made = new_predictions(blocks, seqs, {p["id"] for p in log_rows if p.get("id")}, now_iso)
    append_jsonl(log, made)
    card = scorecard(log_rows + made, out_rows + resolved, now_iso)
    write_if_changed(card_path, card)
    return {"families": sorted(blocks), "missing": doc["missing"], "transitionsWritten": wrote,
            "predicted": [r["id"] for r in made], "resolved": [r["id"] for r in resolved]}


def main():
    if os.environ.get("TRANSITIONS_OFFLINE") != "1":
        try:
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            import t21_mirror                            # noqa: E402 - TRAPP2-1 from the local runner's mirror first
            t21_mirror.install()
        except Exception:                               # noqa: BLE001
            pass
    try:
        # egress (the mirror is metered): once today's regime snapshot has been read, the rest of the day's runs skip
        try:
            from zoneinfo import ZoneInfo
            today = datetime.now(ZoneInfo("America/New_York")).date().isoformat()
            have = (json.loads(OUT.read_text(encoding="utf-8")).get("families") or {}).get("regime") or {}
            if have.get("last") == today and os.environ.get("TRANSITIONS_FORCE") != "1":
                print(f"[transitions {BUILD}] today's regime snapshot ({today}) is already in - nothing to read")
                return 0
        except Exception:                               # noqa: BLE001 - no file yet: read
            pass
        hist = fetch_json(f"{RAW_T1}/regime_history.json")
        quad = fetch_json(f"{RAW_T1}/macro/quad_history_full.json")
        try:
            hy_doc = json.loads(HY_SERIES.read_text(encoding="utf-8"))      # z247: this repo's own copy - no network
        except Exception:                               # noqa: BLE001
            hy_doc = None
        series = {}                                     # z299: this repo's own FRED copies - no network
        for sid in ("BAA10Y", "T10Y3M", "DGS10"):
            try:
                series[sid] = json.loads((SERIES_DIR / f"{sid}.json").read_text(encoding="utf-8"))
            except Exception:                           # noqa: BLE001
                pass
        sectors = {}                                    # z306: the books' daily closes (raw GitHub, public)
        for tk in list(SECTORS) + ["SPY"]:
            rows = fetch_json(f"{RAW_BOOKS}/{SECTOR_BOOK}/main/data/history/{tk}.json")
            if isinstance(rows, list) and rows:
                sectors[tk] = rows
        r = run(hist if isinstance(hist, list) else [], quad, hy_doc=hy_doc, series=series, sectors=sectors)
        print(f"[transitions {BUILD}] families {', '.join(r['families']) or 'none'}"
              + (f" · missing {', '.join(r['missing'])}" if r["missing"] else "")
              + f" · transitions.json {'written' if r['transitionsWritten'] else 'unchanged'}"
              + f" · predicted {len(r['predicted'])} {r['predicted']} · resolved {len(r['resolved'])} {r['resolved']}")
        if r["missing"]:
            print(f"::warning::transitions: no history for {', '.join(r['missing'])} (regime / quad: the TRAPP2-1 mirror; "
                  f"credit.hy: data/warning/series/BAMLH0A0HYM2.json; credit.baa / rates.curve / rates.10y: BAA10Y / T10Y3M / DGS10 there; "
                  f"sector.*: {SECTOR_BOOK} data/history/<ETF>.json and SPY.json)")
    except Exception as e:                              # noqa: BLE001 - never fails the job
        print(f"::warning::transitions failed: {type(e).__name__}: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
