#!/usr/bin/env python3
"""
scan_patterns.py - run every technical template / chart pattern over every ticker
in the four books, judge each identification by what happened next, and keep a
permanent record.

Reads  books/<BOOK>/data/master.json + books/<BOOK>/data/history/*.json
       (checked out by analytics.yml; override with PATTERNS_BOOKS=dir1,dir2,...)
Writes data/patterns/
  current.json       today's state per ticker: Minervini checklist (score + values)
                     and, per pattern template, the latest candidate with every
                     rule's pass/fail - for MANUAL review, whether or not it passes
  signals.json       identifications/confirmations in the last 10 bars, each with
                     its template's statistical track record
  stats.json         per template: backtest record (all history before the live
                     start) and live record (since), success rates + 95% CI,
                     average returns, edge vs the unconditional baseline
  records/<T>.json   every identification for one ticker (pivots, neckline, entry,
                     target, stop, outcome) + that ticker's per-template stats.
                     Only rewritten when the record changes.
  ledger_live.json   APPEND-ONLY live ledger: identifications made after the live
                     start are never re-derived or deleted; their status only moves
                     forward (identified -> confirmed -> success/failure/...), each
                     transition dated. This is the record that can't be retrofitted.

Backtest identifications are re-derived every run from the same rules (no
lookahead - see patterns_engine), so improving a rule re-scores history
honestly; the live ledger keeps what was actually called at the time.
"""
try:                                   # z211: TRAPP2-1 (disabled on GitHub since 11-24) from the local runner's mirror
    import t21_mirror as _t21          # - every urlopen of a TRAPP2-1 raw URL in this process tries it first (t21_mirror.py)
    _t21.install()
except Exception:                      # the module not committed yet: GitHub only, as before
    _t21 = None
import json
import math
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import patterns_engine as pe  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "patterns"
REC = OUT / "records"
BOOKS = [p for p in (os.environ.get("PATTERNS_BOOKS") or "").split(",") if p] or \
        ["books/TRAPP2", "books/TRAPP2-1", "books/TRAPP2-2", "books/TRAPP2-3", "books/TRAPP2-4",
         "books/TRAPP2-5", "books/TRAPP2-6"]   # z178: + TRAPP2-4 · z377: + TRAPP2-5, TRAPP2-6
MIN_BARS = 300
SIGNAL_WINDOW = 10          # bars: a detection this recent is an active signal
RECORD_CRITERIA_BARS = 504  # keep full rule detail on records from the last ~2 years
PATTERN_KEYS = pe.PATTERN_KEYS


def log(*a):
    print("[patterns]", *a, flush=True)


def read_json(p, default=None):
    try:
        return json.loads(Path(p).read_text())
    except Exception:
        return default


def finite(o):
    if isinstance(o, float):
        return o if math.isfinite(o) else None
    if isinstance(o, dict):
        return {k: finite(v) for k, v in o.items()}
    if isinstance(o, list):
        return [finite(v) for v in o]
    return o


def write_json(p, obj, compact=True):
    p.parent.mkdir(parents=True, exist_ok=True)
    txt = json.dumps(finite(obj), separators=(",", ":") if compact else None,
                     indent=None if compact else 1, allow_nan=False)
    p.write_text(txt)


def load_universe():
    uni = {}
    for b in BOOKS:
        rows = read_json(Path(b) / "data" / "master.json", []) or []
        book = Path(b).name
        for r in rows:
            t = (r.get("ticker") or "").upper()
            if t and t not in uni:
                uni[t] = {"book": book, "dir": b, "assetClass": r.get("asset_class"), "name": r.get("name")}
    return uni


def load_series(info, t):
    """-> (dates, closes, volumes|None). Volumes are None when the series has
    no real volume (FX, most indices) - volume rules then simply can't pass."""
    data = read_json(Path(info["dir"]) / "data" / "history" / f"{t}.json")
    if not isinstance(data, list):
        return None, None, None
    d, c, vol = [], [], []
    for bar in data:
        v = bar.get("close")
        try:
            v = float(v)
        except (TypeError, ValueError):
            continue
        if v > 0 and math.isfinite(v) and bar.get("date"):
            d.append(str(bar["date"])[:10])
            c.append(v)
            try:
                x = float(bar.get("volume") or 0)
            except (TypeError, ValueError):
                x = 0.0
            vol.append(x if math.isfinite(x) and x > 0 else 0.0)
    if len(c) < MIN_BARS:
        return None, None, None
    has_vol = sum(1 for x in vol[-260:] if x > 0) >= 200
    return d, c, (vol if has_vol else None)


def rs_percentiles(series, equities, calendar):
    """Cross-sectional RS percentile (0-99) on every 5th calendar date, forward-
    filled per ticker. Equities only (that's what RS ranks)."""
    sample = calendar[::5]
    pos = {}
    for t in equities:
        d, _ = series[t]
        pos[t] = {x: i for i, x in enumerate(d)}
    by_date = {}
    for dt in sample:
        vals = []
        for t in equities:
            i = pos[t].get(dt)
            if i is None:
                continue
            r = pe.rs_raw(series[t][1], i)
            if r is not None:
                vals.append((r, t))
        if len(vals) >= 20:
            vals.sort()
            m = len(vals) - 1
            by_date[dt] = {t: round(k / m * 99, 1) for k, (_, t) in enumerate(vals)}
    out = {}
    for t in equities:
        d, _ = series[t]
        arr, last = [None] * len(d), None
        for i, dt in enumerate(d):
            row = by_date.get(dt)
            if row is not None and t in row:
                last = row[t]
            arr[i] = last
        out[t] = arr
    return out


def baseline_fwd20(series, tickers):
    """Unconditional mean 20-bar forward return (every 5th bar) - the bar a
    pattern's post-signal return has to beat to have an edge."""
    s = n = 0
    for t in tickers:
        c = series[t][1]
        for i in range(0, len(c) - pe.FWD_BARS, 5):
            s += c[i + pe.FWD_BARS] / c[i] - 1
            n += 1
    return round(s / n * 100, 3) if n else None


def matched_fwd20(series, equities, clip=0.5):
    """z184 - what the TYPICAL STOCK did over each 20-bar window: date -> equal-weight mean 20-bar forward return (%)
    across the universe's equities from that date (each name's return clipped to +/-50% so one squeeze can't move the
    yardstick). A call's date-matched edge = its 20-bar return minus this, over the same 20 bars."""
    acc = {}
    for t in equities:
        d, c = series[t]
        for i in range(len(c) - pe.FWD_BARS):
            r = max(-clip, min(clip, c[i + pe.FWD_BARS] / c[i] - 1))
            a = acc.get(d[i])
            if a is None:
                acc[d[i]] = [r, 1]
            else:
                a[0] += r
                a[1] += 1
    return {dt: a[0] / a[1] * 100 for dt, a in acc.items() if a[1] >= 20}


CLIP_PCT = 50.0          # z184: the cap on one call's 20-bar move when judging a template (see stamp_matched)
JUMP = 2.5               # z185: a one-day close ratio beyond x2.5 (or under /2.5) is a data question, not a move
REVERT = 1.25            # z185: ... and back within 25% of the prior close inside 3 bars = a bad print


def clean_series(d, c, v=None):
    """z185 - FLAG, DON'T FABRICATE. Yahoo's 20-year files carry bad prints (CLP=X 663.8 -> 5.0 -> 663.8, ^VIX9D)
    and unexplained level shifts (unadjusted reverse splits, spin-offs, a bankrupt name's quotes). Both re-appear on
    every re-fetch, so they are handled here, where the statistics are made:
      * a BAD PRINT - a one-day jump beyond x2.5 that comes back within 25% of the prior close inside 3 bars - is
        dropped from the series (no price that day beats a wrong one);
      * any other one-day jump beyond x2.5 is a BREAK: kept (it may be real - AIG 2008), but no call whose
        formation or 20-bar outcome spans it counts in a template's record.
    -> (d, c, v, spikes [[date, ratio]], breaks [[date, ratio, index]]) - indices refer to the cleaned series."""
    lj, lr = math.log(JUMP), math.log(REVERT)
    drop, spikes = set(), []
    i, n = 1, len(c)
    while i < n:
        if abs(math.log(c[i] / c[i - 1])) > lj:
            k = next((k for k in (1, 2, 3) if i + k < n and abs(math.log(c[i + k] / c[i - 1])) < lr), None)
            if k:
                for j in range(i, i + k):
                    drop.add(j)
                spikes.append([d[i], round(c[i] / c[i - 1], 4)])
                i += k
                continue
        i += 1
    if drop:
        keep = [j for j in range(n) if j not in drop]
        d, c = [d[j] for j in keep], [c[j] for j in keep]
        v = [v[j] for j in keep] if v else v
    breaks = [[d[i], round(c[i] / c[i - 1], 4), i] for i in range(1, len(c)) if abs(math.log(c[i] / c[i - 1])) > lj]
    return d, c, v, spikes, breaks


def mark_breaks(x, breaks):
    """z185: a call whose formation (first pivot, or the year behind a Minervini signal) through the end of its
    20-bar outcome spans a data break is excluded from the statistics (kept in the ticker's record, flagged)."""
    if not breaks:
        return
    k = x.get("confirmIdx") if x.get("confirmIdx") is not None else x.get("identIdx")
    if k is None:
        return
    piv = x.get("pivots") or []
    a = min([p["i"] for p in piv] + [k - (252 if x.get("template") == "minervini" else 60)])
    b = k + max(pe.FWD_BARS, 63 if x.get("template") == "minervini" else pe.FWD_BARS)
    if any(a < bi <= b for _, _, bi in breaks):
        x["dataBreak"] = True


def stamp_matched(x, d, dirn, ew, is_equity):
    """z184: abn20Pct (the call's 20-bar return minus the typical stock's over the same bars, direction-adjusted;
    non-equities - FX, futures, indices - are measured against standing aside) and blk (the calendar month the
    20-bar window starts in - the cluster for the interval). The window starts at confirmation (patterns) or at the
    signal bar (Minervini), exactly where fwd20Pct starts."""
    f = x.get("fwd20Pct")
    k = x.get("confirmIdx") if x.get("confirmIdx") is not None else x.get("identIdx")
    if f is None or k is None or not (0 <= k < len(d)):
        return
    start = d[k]
    bench = ew.get(start) if is_equity else 0.0
    if bench is None:
        return
    # each call's own 20-bar move is capped at +/-50% (the yardstick's names are too): on the 11-11 run a few dozen
    # moves of +100% to +12,000% - squeezes and unadjusted splits - were deciding the flags' "edge" on their own
    x["abn20Pct"] = round(max(-CLIP_PCT, min(CLIP_PCT, f)) - dirn * bench, 3)
    x["abn20RawPct"] = round(f - dirn * bench, 3)
    x["blk"] = start[:7]


def _r(x, nd=4):
    return round(x, nd) if isinstance(x, (int, float)) and math.isfinite(x) else None


def market_regimes(spy_d, spy_c, vix=None):
    """Per SPY date: trend regime from SPY vs its 200-day SMA (up = above and the
    SMA rising over 22 bars, down = below and falling, else mixed) and volatility
    regime from ^VIX (calm < 20 <= stressed). No lookahead: each date uses only
    data up to that date. -> {date: (trend, vol)}"""
    s200 = pe.sma_series(spy_c, 200)
    vix_at = dict(zip(*vix)) if vix else {}
    out, last_vix = {}, None
    for i, dt in enumerate(spy_d):
        if dt in vix_at:
            last_vix = vix_at[dt]
        tr = None
        if s200[i] is not None and i >= 22 and s200[i - 22] is not None:
            up, rising = spy_c[i] > s200[i], s200[i] > s200[i - 22]
            tr = "up" if (up and rising) else "down" if (not up and not rising) else "mixed"
        vo = None if last_vix is None else ("calm" if last_vix < 20 else "stressed")
        out[dt] = (tr, vo)
    return out


def regime_at(regimes, keys, dt):
    """Regime on `dt`, or on the last SPY date before it (foreign calendars)."""
    import bisect
    if dt in regimes:
        return regimes[dt]
    i = bisect.bisect_right(keys, dt) - 1
    return regimes[keys[i]] if i >= 0 else (None, None)


def regime_baselines(series, tickers, regimes, keys):
    """Unconditional 20-bar forward return per trend regime (every 5th bar) -
    each regime's own yardstick, so a pattern's edge is measured inside the
    market it happened in."""
    acc = {}
    for t in tickers:
        d, c = series[t]
        for i in range(0, len(c) - pe.FWD_BARS, 5):
            tr = regime_at(regimes, keys, d[i])[0]
            if tr:
                a = acc.setdefault(tr, [0.0, 0])
                a[0] += c[i + pe.FWD_BARS] / c[i] - 1
                a[1] += 1
    return {k: round(v[0] / v[1] * 100, 3) for k, v in acc.items() if v[1]}


MIN_REGIME_N = 50


def load_quad_history():
    """z109 - official macro quad by month (TRAPP2-1 data/macro/quad_history_full.json),
    shifted by its publication lag: a date is labelled with the quad that was KNOWN
    then (the official quad knownLagMonths earlier), never the one revealed later.
    -> (month 'YYYY-MM' -> quad known in that month, lag) or ({}, 0)."""
    docs = (read_json(Path(b) / "data" / "macro" / "quad_history_full.json", None) for b in BOOKS)
    for doc in list(docs) + [_quad_history_http()]:
        if isinstance(doc, dict) and doc.get("rows"):
            lag = int(doc.get("knownLagMonths") or 3)
            known = {}
            for r in doc["rows"]:
                y, m = int(r["date"][:4]), int(r["date"][5:7])
                m2 = m + lag
                y2, m2 = y + (m2 - 1) // 12, (m2 - 1) % 12 + 1
                known[f"{y2:04d}-{m2:02d}"] = r["quad"]
            return known, lag
    return {}, 0


def _quad_history_http():
    """z211: TRAPP2-1 can't be checked out while GitHub reviews it - the same file over HTTP (the local runner's mirror,
    through t21_mirror; GitHub if the repository is back). None when neither has it."""
    import urllib.request
    owner = os.environ.get("VALUATIO_OWNER") or "TheMostLocal"
    try:
        req = urllib.request.Request(f"https://raw.githubusercontent.com/{owner}/TRAPP2-1/main/data/macro/quad_history_full.json",
                                     headers={"User-Agent": "valuatio-patterns"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:
        return None   # judged identifications needed before a regime split is reported as usable


def dated(det, d):
    """One identification -> compact dated record. Every recorded pattern passed
    ALL of its rules (that's what made it an identification), so the per-rule
    detail isn't repeated here - `current.json` carries it for the live candidate.
    Keys: tp template · id identDate · st status · cd confirmDate · xd exitDate ·
    en entry · tg target · sp stop · rt returnPct (direction-adjusted, at exit) ·
    f20 20-bar forward % after the signal · mfe/mae best/worst excursion % ·
    pv pivots [[date, price, H|L]] · nk neckline [[date, price], [date, price]] ·
    sc/of Minervini score · ex Minervini 63-day excess vs SPY % ·
    vr breakout-bar volume / 50-bar average (z103)."""
    di = lambda i: d[i] if i is not None and 0 <= i < len(d) else None
    out = {"tp": det["template"], "id": di(det.get("identIdx")), "st": det.get("status")}
    for src, dst in (("confirmIdx", "cd"), ("exitIdx", "xd")):
        if det.get(src) is not None:
            out[dst] = di(det[src])
    for src, dst, nd in (("entry", "en", 6), ("target", "tg", 6), ("stop", "sp", 6), ("returnPct", "rt", 2),
                         ("fwd20Pct", "f20", 2), ("abn20Pct", "ab", 2), ("mfePct", "mfe", 2), ("maePct", "mae", 2),
                         ("excessPct", "ex", 2), ("score", "sc", 0), ("of", "of", 0),
                         ("breakoutVolRatio", "vr", 2)):          # z103: breakout volume / 50-bar avg
        v = det.get(src)
        if v is not None:
            out[dst] = _r(v, nd) if nd else v
    if det.get("dataBreak"):
        out["db"] = 1                                   # z185: spans a data break - not in the statistics
    if det.get("pivots"):
        out["pv"] = [[di(p["i"]), _r(p["price"], 6), p["type"]] for p in det["pivots"]]
    if det.get("neckline"):
        out["nk"] = [[di(int(x)), _r(y, 6)] for x, y in det["neckline"]]
    return out


def _bits(crit):
    return "".join("1" if x["pass"] else "0" for x in crit)


def main():
    started = datetime.now(timezone.utc)
    uni = load_universe()
    log(f"universe {len(uni)} tickers across {len(BOOKS)} books")
    series, volumes = {}, {}
    quality, n_spk, breaks_by = {}, 0, {}
    for t, info in uni.items():
        d, c, vol = load_series(info, t)
        if c:
            d, c, vol, spk, brk = clean_series(d, c, vol)      # z185: bad prints out, breaks flagged
            if spk or brk:
                quality[t] = {"book": info["book"], "badPrints": spk, "breaks": [b[:2] for b in brk]}
                n_spk += len(spk)
                breaks_by[t] = brk
            series[t] = (d, c)
            volumes[t] = vol
    if "SPY" not in series:
        log("::error::no SPY history - cannot judge templates vs the market")
        return 1
    log(f"{len(series)} tickers with >= {MIN_BARS} bars · history quality: {n_spk} bad prints dropped, "
        f"{sum(len(q['breaks']) for q in quality.values())} breaks flagged, in {len(quality)} tickers (data/patterns/quality.json)")
    spy_d, spy_c = series["SPY"]
    spy_at = dict(zip(spy_d, spy_c))
    as_of = spy_d[-1]
    equities = [t for t in series if str(uni[t].get("assetClass") or "").lower() == "equity"]
    rs = rs_percentiles(series, equities, spy_d)
    base = baseline_fwd20(series, list(series))
    log(f"RS ranked {len(equities)} equities · baseline 20-bar forward return {base}%")
    vix = series.get("^VIX")
    regimes = market_regimes(spy_d, spy_c, vix)
    rkeys = sorted(regimes)
    regime_now = regimes[spy_d[-1]]
    quad_known, quad_lag = load_quad_history()
    quad_now = quad_known.get(spy_d[-1][:7])
    log(f"macro quad history: {len(quad_known)} months (label = quad known {quad_lag} months later); known now: Q{quad_now}"
        if quad_known else "macro quad history: none (TRAPP2-1 data/macro/quad_history_full.json not found) — no quad split")
    rbase = regime_baselines(series, list(series), regimes, rkeys)
    ew20 = matched_fwd20(series, equities)              # z184: the typical stock, date by date
    eqset = set(equities)
    log(f"date-matched yardstick: {len(ew20)} dates (equal-weight 20-bar forward return of {len(equities)} equities)")
    log(f"market regime now: trend {regime_now[0]} · volatility {regime_now[1]} · "
        f"20-bar baselines by trend regime {rbase}")

    ledger = read_json(OUT / "ledger_live.json", None) or {}
    meta = ledger.get("meta") or {}
    live_start = meta.get("liveStart") or as_of        # first run starts the live record
    entries = ledger.get("entries") or {}

    current, signals, all_dets = {}, [], {k: {"backtest": [], "live": []} for k in pe.TEMPLATES}
    for t, (d, c) in series.items():
        info = uni[t]
        piv = pe.zigzag(c)
        vol = volumes.get(t)
        ctx = pe._ctx(c, vol)
        dets = pe.detect_patterns(c, piv, v=vol, ctx=ctx)
        rs_t = rs.get(t)
        ev = pe.minervini_series(c, rs_t)
        spy_idx = lambda k, d=d: spy_at.get(d[k]) if 0 <= k < len(d) else None
        dets += pe.minervini_signals(c, ev, spy_idx)
        brk_t = breaks_by.get(t) or []
        for x in dets:                                  # z184: date-matched 20-bar edge + its month cluster
            stamp_matched(x, d, -1 if pe.TEMPLATES[x["template"]]["direction"] == "bearish" else 1, ew20, t in eqset)
            mark_breaks(x, brk_t)                       # z185: calls spanning a data break don't count
        recs = [dated(x, d) for x in dets]
        for x, r in zip(dets, recs):
            tr, vo = regime_at(regimes, rkeys, r["id"]) if r["id"] else (None, None)
            x["regimeTrend"], x["regimeVol"] = tr, vo
            x["quadKnown"] = quad_known.get((r["id"] or "")[:7]) if quad_known else None
            r["rg"] = f"{tr or '?'}/{vo or '?'}"
            bucket = "live" if (r["id"] or "") >= live_start else "backtest"
            all_dets[r["tp"]][bucket].append(x)          # stats run on the full-precision dict
            if bucket == "live":
                key = f"{t}|{r['tp']}|{r['id']}"
                old = entries.get(key)
                if old is None:
                    entries[key] = dict(r, ticker=t, firstSeen=as_of, history=[[as_of, r["st"]]])
                elif old.get("st") != r["st"] and old.get("st") in ("open", "confirmed"):
                    # status only moves forward; resolved entries are frozen
                    keep = {k: old[k] for k in ("firstSeen", "history") if k in old}
                    entries[key] = dict(r, ticker=t, **keep)
                    entries[key]["history"] = (old.get("history") or []) + [[as_of, r["st"]]]
            n_since = len(d) - 1 - x["identIdx"]
            conf_since = (len(d) - 1 - x["confirmIdx"]) if x.get("confirmIdx") is not None else 10 ** 9
            if (n_since <= SIGNAL_WINDOW or conf_since <= SIGNAL_WINDOW) and x.get("pivotScale") != "fine":   # z110: research-only
                signals.append(dict(ticker=t, template=r["tp"], direction=x["direction"],
                                    identDate=r["id"], confirmDate=r.get("cd"), status=r["st"],
                                    entry=r.get("en"), target=r.get("tg"), stop=r.get("sp"),
                                    volConfirmed=x.get("volConfirmed"), volRatio=x.get("breakoutVolRatio")))
        # --- today's manual-review state ---
        # Compact: rule NAMES live once in current.json["ruleNames"]; per ticker
        # only pass-bits ("1101...") and the measured values travel.
        cur = {"b": info["book"], "ac": info.get("assetClass"), "px": _r(c[-1], 6), "dt": d[-1]}
        if ev[-1]:
            e = ev[-1]
            cur["mv"] = {"s": e["score"], "of": e["of"], "p": _bits(e["criteria"]), "v": e["values"]}
        cands = {}
        for k in PATTERN_KEYS:
            cand = pe.latest_candidate(c, piv, k, v=vol, ctx=ctx)
            if cand:
                ii = cand.get("identIdx")
                cands[k] = {"pv": [[d[p["i"]], _r(p["price"], 6), p["type"]] for p in cand["pivots"]],
                            "nk": [[d[int(x)], _r(y, 6)] for x, y in cand["neckline"]],
                            "p": _bits(cand["criteria"]), "val": [x["value"] for x in cand["criteria"]],
                            "ok": cand["valid"], "id": d[ii] if ii is not None and ii < len(d) else None}
        cur["cand"] = cands
        current[t] = cur
        # --- per-ticker record (only rewritten when it changes) ---
        per = {k: pe.summarize([x for x in dets if x["template"] == k]) for k in pe.TEMPLATES
               if any(x["template"] == k for x in dets)}
        doc = {"ticker": t, "book": info["book"], "engine": pe.ENGINE_VERSION, "liveStart": live_start,
               "detections": recs, "stats": per}
        p = REC / f"{t.replace('/', '_')}.json"
        old = read_json(p)
        if old != json.loads(json.dumps(finite(doc))):
            write_json(p, doc)

    stats = {}
    for k, b in all_dets.items():
        dirn = -1 if pe.TEMPLATES[k]["direction"] == "bearish" else 1
        bl = (dirn * base) if base is not None else None
        by_regime = {"trend": {}, "vol": {}, "joint": {}}
        # z110: fine-pivot VCP / cup calls are RESEARCH-ONLY. In the backtest they
        # hit their (smaller) targets more often but don't beat the typical stock
        # over 20 bars, so they stay out of the template's main record (what the
        # UI and the bot trust) and are reported separately in byPivotScale.
        bt_all = b["backtest"]
        bt = [x for x in bt_all if x.get("pivotScale") != "fine"]
        live_main = [x for x in b["live"] if x.get("pivotScale") != "fine"]
        for tr in ("up", "mixed", "down"):
            sub = [x for x in bt if x.get("regimeTrend") == tr]
            if sub:
                rb = rbase.get(tr)
                sm = pe.summarize(sub, dirn * rb if rb is not None else None)
                sm["usable"] = sm["judged"] >= MIN_REGIME_N
                by_regime["trend"][tr] = sm
            for vo in ("calm", "stressed"):
                sub2 = [x for x in sub if x.get("regimeVol") == vo]
                if sub2:
                    rb = rbase.get(tr)
                    sm = pe.summarize(sub2, dirn * rb if rb is not None else None)
                    sm["usable"] = sm["judged"] >= MIN_REGIME_N
                    by_regime["joint"][f"{tr}/{vo}"] = sm
        for vo in ("calm", "stressed"):
            sub = [x for x in bt if x.get("regimeVol") == vo]
            if sub:
                sm = pe.summarize(sub, bl)
                sm["usable"] = sm["judged"] >= MIN_REGIME_N
                by_regime["vol"][vo] = sm
        # z103: does breakout volume matter? confirmed patterns split by the
        # confirmation bar's volume vs its 50-bar average (>= pe.VOL_CONFIRM).
        by_volume = {}
        for label, want in (("confirmed", True), ("unconfirmed", False)):
            sub = [x for x in bt if x.get("volConfirmed") is want]
            if sub:
                sm = pe.summarize(sub, bl)
                sm["usable"] = sm["judged"] >= MIN_REGIME_N
                by_volume[label] = sm
        if quad_known:
            by_regime["quad"] = {}
            for q in (1, 2, 3, 4):
                sub = [x for x in bt if x.get("quadKnown") == q]
                if sub:
                    sm = pe.summarize(sub, bl)
                    sm["usable"] = sm["judged"] >= MIN_REGIME_N
                    by_regime["quad"][str(q)] = sm
        # z110: VCP / cup & handle calls by pivot scale (base vs the finer second pass)
        by_scale = {}
        for sc in ("base", "fine"):
            sub = [x for x in bt_all if x.get("pivotScale") == sc]
            if sub and any(x.get("pivotScale") == "fine" for x in bt_all):
                sm = pe.summarize(sub, bl)
                sm["usable"] = sm["judged"] >= MIN_REGIME_N
                by_scale[sc] = sm
        main_rec = pe.summarize(bt, bl) if bt else {"n": 0}
        # z184: a split (trend regime, volatility, breakout volume, quad, pivot scale) can refine an EARNED template's
        # edge but not create one: with ~100 splits tested at 95%, a few would "pass" by luck. Under a template that
        # hasn't earned its edge, every split stays UNPROVEN (trust 0), whatever its own interval says.
        if main_rec.get("edgeVerdict") != "earned":
            for grp in list(by_regime.values()) + [by_volume, by_scale]:
                for sm in grp.values():
                    if isinstance(sm, dict) and sm.get("edgeVerdict") in ("earned", "harmful"):
                        sm.update(edgeVerdict="unproven", trustEdgePct=0.0, verdictNote="the template itself has not earned an edge")
        stats[k] = {**pe.TEMPLATES[k],
                    "backtest": main_rec,
                    "live": pe.summarize(live_main, bl) if live_main else {"n": 0},
                    "byRegime": by_regime, "byVolume": by_volume, "volConfirmAt": pe.VOL_CONFIRM,
                    **({"byPivotScale": by_scale} if by_scale else {})}
    # attach each template's record to its active signals
    for s in signals:
        bt = stats[s["template"]]["backtest"]
        s["track"] = {"successRate": bt.get("successRate"), "ci95": bt.get("successCI95"), "n": bt.get("judged"),
                      "edgeVsBaselinePct": bt.get("edgeVsBaselinePct"),
                      # z184: the date-matched edge, its month-clustered interval and the verdict trust follows
                      "edgeAbnPct": bt.get("edgeAbnPct"), "edgeAbnCI95": bt.get("edgeAbnCI95"),
                      "edgeVerdict": bt.get("edgeVerdict"), "trustEdgePct": bt.get("trustEdgePct")}
        rg = (stats[s["template"]].get("byRegime") or {}).get("trend", {}).get(regime_now[0] or "")
        if rg and rg.get("usable"):
            s["trackNow"] = {"regime": regime_now[0], "successRate": rg.get("successRate"),
                             "n": rg.get("judged"), "edgeVsBaselinePct": rg.get("edgeVsBaselinePct"),
                             "edgeAbnPct": rg.get("edgeAbnPct"), "edgeAbnCI95": rg.get("edgeAbnCI95"),
                             "edgeVerdict": rg.get("edgeVerdict"), "trustEdgePct": rg.get("trustEdgePct")}
    signals.sort(key=lambda s: (s.get("confirmDate") or s["identDate"] or ""), reverse=True)

    meta.update({"liveStart": live_start, "engine": pe.ENGINE_VERSION, "updated": as_of})
    write_json(OUT / "ledger_live.json", {"meta": meta, "entries": entries}, compact=False)
    write_json(OUT / "current.json", {"asOf": as_of, "engine": pe.ENGINE_VERSION, "templates": pe.TEMPLATES,
                                      "rules": {"confirmBars": pe.CONFIRM_BARS, "outcomeBars": pe.OUTCOME_BARS,
                                                "minerviniFwd": pe.MINERVINI_FWD},
                                      "ruleNames": pe.rule_names(), "tickers": current})
    write_json(OUT / "stats.json", {"asOf": as_of, "engine": pe.ENGINE_VERSION, "liveStart": live_start,
                                    "baselineFwd20Pct": base, "baselineByTrendRegime": rbase,
                                    "regimeNow": {"trend": regime_now[0], "vol": regime_now[1], "quadKnown": quad_now, "quadLagMonths": quad_lag},
                                    "minRegimeN": MIN_REGIME_N,
                                    "historyQuality": {"badPrintsDropped": n_spk, "tickers": len(quality),
                                                       "breaks": sum(len(q["breaks"]) for q in quality.values())},
                                    "edgeMethod": ("z184 date-matched: each call's 20-bar return (capped at +/-50%) minus the equal-weight typical "
                                                   "stock's over the same 20 bars (non-equities vs standing aside); 95% interval clustered by calendar "
                                                   "month (CR1, Student t); EARNED = whole interval above 0, HARMFUL = below, else "
                                                   f"UNPROVEN (trust neutral); fewer than {pe.MIN_EDGE_MONTHS} months = unproven"),
                                    "templates": stats}, compact=False)
    write_json(OUT / "signals.json", {"asOf": as_of, "window": SIGNAL_WINDOW, "signals": signals}, compact=False)
    write_json(OUT / "quality.json", {"asOf": as_of, "rule": f"bad print = a one-day jump beyond x{JUMP} back within "
                                      f"{int((REVERT - 1) * 100)}% of the prior close inside 3 bars (dropped); break = any other "
                                      f"one-day jump beyond x{JUMP} (kept; calls spanning it are left out of the statistics)",
                                      "tickers": quality}, compact=False)
    secs = (datetime.now(timezone.utc) - started).total_seconds()
    n_bt = sum(len(b["backtest"]) for b in all_dets.values())
    n_lv = sum(len(b["live"]) for b in all_dets.values())
    log(f"done in {secs:.0f}s · {n_bt} backtest + {n_lv} live identifications · {len(signals)} active signals · "
        f"live ledger {len(entries)} entries since {live_start}")
    for k, st in stats.items():
        b = st["backtest"]
        if b.get("n"):
            tr = st.get("byRegime", {}).get("trend", {})
            by = " · ".join(f"{r} {tr[r].get('successRate')}%/{tr[r].get('edgeVsBaselinePct')}"
                            for r in ("up", "mixed", "down") if r in tr)
            log(f"  {k:14s} n={b['n']:5d} judged={b['judged']:5d} success={b.get('successRate')}% "
                f"CI{b.get('successCI95')} avgRet={b.get('avgReturnPct')}% edge={b.get('edgeVsBaselinePct')} | "
                f"date-matched {b.get('edgeAbnPct')} CI{b.get('edgeAbnCI95')} {str(b.get('edgeVerdict')).upper()} "
                f"({b.get('months')} months, ~{b.get('nEff')} independent) | by trend: {by}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
