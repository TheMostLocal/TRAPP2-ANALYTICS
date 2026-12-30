# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   pipeline/context_evidence.py
#  z232 - THE BOT'S TRADES BY MARKET CONTEXT (STATUS §6e Data tab v8, §1c; Collin 12-19 0819 ET "Coninue on a WIP").
#  §6e v8: "once >= 40 trades carry regimeContext.curve, the evidence table: win rate and average return by last-month
#  move type and by inversion, with the n per bucket and the same promotion bar as other context (§1c) - no scoring
#  until it clears." 50 closed trades carry it (12-19). §1c's promotion rule for the bond trend is the same question,
#  so every context the runner records on a trade gets the same table:
#    curve.move    the curve's last-month move (bull / bear, flattener / steepener / twist)  regimeContext.curve.move1m
#    curve.shape   2s10s: inverted (< 0) · flat (0-50 bp) · normal (>= 50 bp)                regimeContext.curve.s2s10
#    bond.trend    TLT's 20 / 50-day trend (up / down / mixed)                                regimeContext.bondTrend
#    bond.corr     the 60-day stock / bond correlation: bonds hedge (< -0.1) · near zero · co-moving (> +0.1)
#    credit.hy     high-yield spread: < 300 · 300-399 · >= 400 bp                             regimeContext.credit.hyOas
#    mode          the bot's mode at entry (risk-on / risk-off / choppy …)                    regimeContext.botMode
#    regime        the regime label at entry                                                  regimeContext.regime
#    quad          the nowcast quad at entry (Q1 Goldilocks … Q4 Deflation)                   regimeContext.quad
#  Method (the house rules, §7): closed SHARE trades only (an option's return is on its premium - not comparable; they
#  are counted, not mixed in); outcome = the trade's realised return (returnPct, + = profit, shorts included) and won;
#  each bucket vs the rest of the same context, CLUSTERED BY ENTRY SESSION (trades opened the same day share one
#  context: the test runs on session means), Welch's t, a 90 % interval for the difference, Benjamini-Hochberg across
#  every bucket tested (q 10 %); a bucket needs 5+ sessions on both sides to be tested. Verdicts: worse / better (q <=
#  0.10 and n >= 20 trades - the promotion bar: "measurably worse" may become a small, capped risk overlay, Collin's
#  call, not before) · no difference · too few. Nothing here changes a trade: context only.
#  -> data/derived/context_evidence.json (the Data tab's Curve view and its Evidence table). Never fails the job.
#  Env: CONTEXT_JOURNAL = a local journal file instead of TRAPP2-BOT's.
# ============================================================
import json
import math
import os
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "derived" / "context_evidence.json"
JOURNAL_URL = "https://raw.githubusercontent.com/TheMostLocal/TRAPP2-BOT/main/data/bot_training_data.json"
BUILD, VERSION = "z232", 1
Q_BAR, N_BAR, MIN_SESSIONS = 0.10, 20, 5
QUADS = {1: "Q1 Goldilocks (growth up, inflation down)", 2: "Q2 Reflation (both up)", 3: "Q3 Stagflation (growth down, inflation up)",
         4: "Q4 Deflation (both down)"}


def log(*a):
    print("[context-evidence]", *a, flush=True)


def _num(v):
    try:
        f = float(v)
        return f if f == f and abs(f) != float("inf") else None
    except (TypeError, ValueError):
        return None


def _get(rc, *path):
    v = rc
    for p in path:
        v = v.get(p) if isinstance(v, dict) else None
    return v


# ---------------------------------------------------------------- the contexts (key, label, what it reads, bucket)
def _shape(rc):
    s = _num(_get(rc, "curve", "s2s10"))
    if s is None:
        return None
    return "inverted (2s10s < 0)" if s < 0 else "flat (0-50 bp)" if s < 50 else "normal (50 bp +)"


def _corr(rc):
    c = _num(_get(rc, "bondTrend", "stockBondCorr60"))
    if c is None:
        return None
    return "bonds hedge (corr < -0.1)" if c < -0.1 else "co-moving (corr > +0.1)" if c > 0.1 else "near zero (-0.1 to +0.1)"


def _hy(rc):
    h = _num(_get(rc, "credit", "hyOas"))
    if h is None:
        return None
    return "tight (< 300 bp)" if h < 300 else "middle (300-399 bp)" if h < 400 else "wide (400 bp +)"


def _quad(rc):
    q = _num(rc.get("quad")) if isinstance(rc, dict) else None
    return QUADS.get(int(q)) if q is not None and int(q) in QUADS else None


def _label(*path):
    def f(rc):
        v = _get(rc, *path)
        return str(v) if isinstance(v, str) and v.strip() else None
    return f


CONTEXTS = [
    ("curve.move", "The curve's move over the month before entry", "regimeContext.curve.move1m.label", _label("curve", "move1m", "label")),
    ("curve.shape", "The curve's shape at entry (2s10s)", "regimeContext.curve.s2s10", _shape),
    ("bond.trend", "TLT trend at entry (20 / 50-day)", "regimeContext.bondTrend.trend", _label("bondTrend", "trend")),
    ("bond.corr", "Stock / bond correlation at entry (60-day)", "regimeContext.bondTrend.stockBondCorr60", _corr),
    ("credit.hy", "High-yield spread at entry", "regimeContext.credit.hyOas", _hy),
    ("mode", "The bot's mode at entry", "regimeContext.botMode", _label("botMode")),
    ("regime", "The regime label at entry", "regimeContext.regime", _label("regime")),
    ("quad", "The nowcast quad at entry", "regimeContext.quad", _quad),
]


# ---------------------------------------------------------------- statistics (stdlib only)
def _betacf(a, b, x):
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    d = 1.0 / (d if abs(d) > 1e-30 else 1e-30)
    h = d
    for m in range(1, 300):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > 1e-30 else 1e-30)
        c = 1.0 + aa / c if abs(c) > 1e-30 else 1e30
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > 1e-30 else 1e-30)
        c = 1.0 + aa / c if abs(c) > 1e-30 else 1e30
        de = d * c
        h *= de
        if abs(de - 1.0) < 3e-12:
            break
    return h


def _ibeta(a, b, x):
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    lb = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1 - x)
    if x < (a + 1) / (a + b + 2):
        return math.exp(lb) * _betacf(a, b, x) / a
    return 1.0 - math.exp(lb) * _betacf(b, a, 1 - x) / b


def t_sf2(t, df):
    """Two-sided p of Student's t."""
    if df <= 0 or t != t:
        return None
    return _ibeta(df / 2.0, 0.5, df / (df + t * t))


def t_quant(p, df):
    """The t value with P(T <= t) = p (bisection on the two-sided tail)."""
    lo, hi = 0.0, 100.0
    target = 2 * (1 - p)
    for _ in range(200):
        mid = (lo + hi) / 2
        if t_sf2(mid, df) > target:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def mean(xs):
    return sum(xs) / len(xs) if xs else None


def var(xs):
    m = mean(xs)
    return sum((x - m) ** 2 for x in xs) / (len(xs) - 1) if len(xs) > 1 else None


def welch(a, b):
    """(difference of means a - b, 90 % interval, two-sided p) on two samples of session means."""
    if len(a) < 2 or len(b) < 2:
        return None
    va, vb = var(a), var(b)
    se2 = va / len(a) + vb / len(b)
    d = mean(a) - mean(b)
    if se2 <= 0:
        return (d, [d, d], 0.0 if d else 1.0)
    se = math.sqrt(se2)
    df = se2 ** 2 / ((va / len(a)) ** 2 / (len(a) - 1) + (vb / len(b)) ** 2 / (len(b) - 1)) if (va or vb) else len(a) + len(b) - 2
    t = d / se
    p = t_sf2(abs(t), df)
    h = t_quant(0.95, df) * se
    return (d, [d - h, d + h], p)


def bh(ps):
    """Benjamini-Hochberg q-values for a list of p (None stays None)."""
    idx = sorted((p, i) for i, p in enumerate(ps) if p is not None)
    m, q = len(idx), [None] * len(ps)
    prev = 1.0
    for rank in range(m, 0, -1):
        p, i = idx[rank - 1]
        prev = min(prev, p * m / rank)
        q[i] = prev
    return q


def median(xs):
    s = sorted(xs)
    n = len(s)
    return None if not n else s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2


# ---------------------------------------------------------------- the table
def trades_of(journal):
    out, opts = [], 0
    for t in (journal or {}).get("trades") or []:
        if not isinstance(t, dict) or t.get("status") != "closed" or not isinstance(t.get("regimeContext"), dict):
            continue
        r = _num(t.get("returnPct"))
        if r is None:
            continue
        if t.get("instrument") == "option":
            opts += 1
            continue
        out.append({"ticker": t.get("ticker"), "session": str(t.get("entryDate") or "")[:10], "ret": r,
                    "won": bool(t.get("won")) if t.get("won") is not None else r > 0, "rc": t["regimeContext"]})
    return out, opts


def sessions(rows):
    by = {}
    for r in rows:
        by.setdefault(r["session"], []).append(r["ret"])
    return [mean(v) for v in by.values()]


def build(journal, now=None):
    rows, opts = trades_of(journal)
    dims, flat = [], []
    for key, label, path, fn in CONTEXTS:
        have = [dict(r, b=fn(r["rc"])) for r in rows]
        have = [r for r in have if r["b"]]
        buckets = []
        for b in sorted({r["b"] for r in have}):
            ins = [r for r in have if r["b"] == b]
            rest = [r for r in have if r["b"] != b]
            si, sr = sessions(ins), sessions(rest)
            rets = [r["ret"] for r in ins]
            row = {"value": b, "n": len(ins), "sessions": len(si), "wins": sum(r["won"] for r in ins),
                   "winRate": round(sum(r["won"] for r in ins) / len(ins), 4), "meanRet": round(mean(rets), 3),
                   "medianRet": round(median(rets), 3), "restN": len(rest), "restSessions": len(sr),
                   "restMeanRet": round(mean([r["ret"] for r in rest]), 3) if rest else None,
                   "tickers": sorted({r["ticker"] for r in ins})[:12]}
            if len(si) >= MIN_SESSIONS and len(sr) >= MIN_SESSIONS:
                w = welch(si, sr)
                if w:
                    row.update(delta=round(w[0], 3), ci90=[round(w[1][0], 3), round(w[1][1], 3)], p=round(w[2], 4))
            buckets.append(row)
            flat.append(row)
        dims.append({"key": key, "label": label, "reads": path, "trades": len(have), "buckets": buckets})
    qs = bh([r.get("p") for r in flat])
    promoted = []
    for r, q in zip(flat, qs):
        if q is None:
            r["verdict"] = "too few"                         # fewer than 5 sessions on one side
            continue
        r["q"] = round(q, 4)
        if q <= Q_BAR and r["n"] >= N_BAR:
            r["verdict"] = "worse" if r["delta"] < 0 else "better"
        elif q <= Q_BAR:
            r["verdict"] = ("leans worse" if r["delta"] < 0 else "leans better") + f" (under {N_BAR} trades)"
        else:
            r["verdict"] = "no difference yet"
    for d in dims:
        for r in d["buckets"]:
            if r["verdict"] == "worse":
                promoted.append({"context": d["key"], "value": r["value"], "n": r["n"], "delta": r["delta"], "q": r["q"]})
    tested = sum(1 for r in flat if r.get("p") is not None)
    return {"asOf": (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ"), "build": BUILD, "version": VERSION,
            "source": "TRAPP2-BOT data/bot_training_data.json (closed trades, regimeContext at entry)",
            "counts": {"shareTrades": len(rows), "optionTrades": opts, "bucketsTested": tested, "buckets": len(flat),
                       "sessions": len({r["session"] for r in rows})},
            "rules": {"outcome": "the trade's realised return (returnPct, + = profit; shorts included) and won",
                      "unit": "session means (trades opened the same day share one context)",
                      "test": "Welch's t, bucket vs the rest of the same context; 90 % interval of the difference",
                      "fdr": f"Benjamini-Hochberg across every tested bucket, q <= {Q_BAR:.2f}",
                      "minSessions": MIN_SESSIONS, "promotionBar": f"worse with q <= {Q_BAR:.2f} and n >= {N_BAR} trades",
                      "options": "counted, not mixed in - an option's return is on its premium"},
            "promoted": promoted,
            "note": ("Context only - nothing here changes a trade. A bucket that clears the bar as 'worse' may become a small, capped "
                     "risk overlay (§1c) on Collin's word, not before."),
            "contexts": dims}


def load_journal():
    p = os.environ.get("CONTEXT_JOURNAL")
    if p:
        return json.loads(Path(p).read_text())
    with urllib.request.urlopen(urllib.request.Request(JOURNAL_URL, headers={"User-Agent": "valuatio-analytics"}), timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


def main():
    try:
        doc = build(load_journal())
    except Exception as e:                                  # noqa: BLE001 - never fails the job
        log(f"skipped: {type(e).__name__}: {e}")
        return 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(doc, separators=(",", ":"), ensure_ascii=False))
    c = doc["counts"]
    log(f"{c['shareTrades']} share trades ({c['sessions']} sessions; {c['optionTrades']} option trades counted, not mixed in) · "
        f"{c['bucketsTested']} of {c['buckets']} buckets tested · promoted {len(doc['promoted'])} -> {OUT.relative_to(ROOT)}")
    for d in doc["contexts"]:
        log(f"  {d['key']}: " + " · ".join(f"{b['value']} n={b['n']} win {b['winRate']:.0%} mean {b['meanRet']:+.2f}% [{b['verdict']}]" for b in d["buckets"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
