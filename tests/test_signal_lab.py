# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_signal_lab.py
#  z217 - the quant signal library (pipeline/signal_lab.py): scopes, the indicators against plain arithmetic (the
#  sigma BEFORE today, Wilder's RSI(2), streaks, the prior 52-week extreme and its age, crosses), each signal firing
#  where it should and only after its horizon has passed, the event study (blocks of h sessions, costs, train / test),
#  Benjamini-Hochberg, the verdict rules, and run() end to end on a synthetic set of books (library, today's events,
#  the ledger graded on a later run, the archive). Offline, a few seconds.
#  Run: python tests/test_signal_lab.py   (or python -m pytest tests/test_signal_lab.py -q)
#  z217.1: the never-fails test captures its output (its ::warning:: line was an annotation on every run).
# ============================================================
import json
import math
import os
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
import signal_lab as sl  # noqa: E402


def sessions(start, n):
    out, d = [], date.fromisoformat(start)
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def walk(n, seed, vol=0.01, drift=0.0003, start=100.0):
    rng = np.random.default_rng(seed)
    r = rng.normal(drift, vol, n)
    return start * np.exp(np.cumsum(r))


# ------------------------------------------------------------------------------------------ the pieces ---
def test_scopes():
    m_etf = {"isetf": "true"}
    assert sl.scope_of("GC=F", {}) == "gold" and sl.scope_of("IAU", m_etf) == "gold"
    assert sl.scope_of("BTC-USD", {}) == "crypto" and sl.scope_of("IBIT", m_etf) == "crypto"
    assert sl.scope_of("^VIX", {}) == "vol" and sl.scope_of("UVXY", m_etf) == "vol"
    assert sl.scope_of("SPY", m_etf) == "index" and sl.scope_of("^N225", {}) == "index" and sl.scope_of("ES=F", {}) == "index"
    assert sl.scope_of("ZN=F", {}) == "rates" and sl.scope_of("CL=F", {}) == "commodity" and sl.scope_of("EURUSD=X", {}) == "fx"
    assert sl.scope_of("XLK", m_etf) == "etf" and sl.scope_of("MSFT", {"isetf": "false"}) == "equity"


def test_prior_std_is_the_sigma_before_today():
    rng = np.random.default_rng(1)
    r = np.concatenate([[np.nan], rng.normal(0, 0.01, 300)])
    s = sl.prior_std(r, 60)
    for t in (61, 120, 300):
        assert abs(s[t] - np.std(r[t - 60:t], ddof=1)) < 1e-12
    assert np.isnan(s[60])


def test_rsi2_streak_extremes_mean():
    c = np.array([10, 11, 12, 11, 10, 9, 10, 11.0])
    rs = sl.rsi2(c)
    d = np.diff(c)
    ag, al = max(d[0], 0) / 2 + max(d[1], 0) / 2, 0.0
    for i in range(2, len(d)):
        ag, al = (ag + max(d[i], 0)) / 2, (al + max(-d[i], 0)) / 2
        assert abs(rs[i + 1] - (100 if al == 0 else 100 - 100 / (1 + ag / al))) < 1e-9
    assert list(sl.down_streak(np.array([0.1, -1, -1, 0.2, -1, -1, -1]))) == [0, 1, 2, 0, 1, 2, 3]
    c = np.arange(1, 301, dtype=float)
    c[100] = 500                                       # an old high, 199 sessions before t = 299
    hi, hia, lo, loa = sl.prior_extreme_age(c, 252)
    assert hi[299] == 500 and hia[299] == 199 and lo[299] == 48 and loa[299] == 252
    assert abs(sl.rolling_mean(np.arange(10.0), 3)[5] - 4.0) < 1e-12 and np.isnan(sl.rolling_mean(np.arange(10.0), 3)[1])


def test_sigma_puke_fires_once_per_horizon():
    c = walk(400, 2)
    c[300:] = c[300:] * math.exp(-0.06)                # a 6 % gap down at t = 300 (sigma ~1 %)
    c[302:] = c[302:] * math.exp(-0.05)                # and again 2 sessions later: inside the 5-session cooldown
    ev, x = sl.asset_events(c, np.full(400, 1e6))
    assert 300 in ev["sigma_puke"] and 302 not in ev["sigma_puke"]
    assert x["z"][300] <= -4


def test_rsi2_washout_needs_the_uptrend_and_crosses():
    n = 600
    up = 100 * np.exp(np.linspace(0, 0.8, n))          # a clean uptrend
    up[400:403] = up[400:403] * np.array([0.97, 0.95, 0.93])
    ev, _ = sl.asset_events(up, np.full(n, 1e6))
    assert any(400 <= i <= 402 for i in ev["rsi2_washout"])
    down = 100 * np.exp(np.linspace(0.8, 0, n))        # the same dip in a downtrend: no washout buy
    down[400:403] = down[400:403] * np.array([0.97, 0.95, 0.93])
    ev2, _ = sl.asset_events(down, np.full(n, 1e6))
    assert not any(400 <= i <= 402 for i in ev2["rsi2_washout"])
    v = np.concatenate([np.linspace(100, 60, 300), np.linspace(60, 140, 300)])     # down then up: a golden cross
    ev3, x3 = sl.asset_events(v, np.full(600, 1e6))
    gc = ev3["golden_cross"]
    assert len(gc) == 1 and x3["sma50"][gc[0]] > x3["sma200"][gc[0]] and x3["sma50"][gc[0] - 1] <= x3["sma200"][gc[0] - 1]


def test_bh_and_one_sided_p():
    q = sl.bh_q([0.01, 0.04, 0.03, 0.5])
    assert [round(x, 4) for x in q] == [0.04, 0.0533, 0.0533, 0.5]
    assert abs(sl.one_sided_p(1.96, 10 ** 6) - 0.025) < 1e-3 and sl.one_sided_p(None, 5) == 1.0
    assert sl.one_sided_p(2.0, 20) > sl.one_sided_p(2.0, 2000)          # a small sample is less sure


def test_block_stats_and_verdicts():
    cal = np.array(sessions("2006-01-02", 6000))
    st = sl.Study(cal)
    rng = np.random.default_rng(3)
    # a signal with a real +40 bp 5-day edge in every year, on 400 events; one with none
    for sid, edge in (("rsi2_washout", 0.004), ("five_down", 0.0)):
        idx = sorted(rng.choice(np.arange(100, 5900), 400, replace=False))
        c = np.empty(6000)
        c[0] = 100
        steps = rng.normal(0, 0.002, 6000)
        for i in idx:
            steps[i + 1:i + 6] += edge / 5
        c = 100 * np.exp(np.cumsum(steps))
        st.add(sid, "equity", cal, c, idx, {h: 0.0 for h in sl.HORIZONS})
    res = sl.judge(st)
    good, flat = res[("rsi2_washout", "equity")], res[("five_down", "equity")]
    assert good["verdict"] == "supported", good
    assert good["test"]["mean"] > 25 and good["test"]["t"] > 2 and good["train"]["mean"] > 25
    assert flat["verdict"] in ("inconclusive", "rejected")
    a = st.arrays(("rsi2_washout", "equity"))
    s = sl.block_stats(a, ~a[1], 5, 0.001)
    assert s["blocks"] <= s["events"] and abs(s["mean"] - (good["test"]["mean"] - 0)) < 15   # the cost moves it 10 bp
    few = sl.Study(cal)
    few.add("sigma_puke", "gold", cal, 100 * np.exp(np.cumsum(rng.normal(0, 0.01, 6000))), [3000, 5000], {})
    assert sl.judge(few)[("sigma_puke", "gold")]["verdict"] == "too few"


# ------------------------------------------------------------------------------------------- run() ---
def write_books(root, n=900, end_extra=0, seed=7):
    dates = sessions("2023-01-02", n + end_extra)
    books = Path(root)
    hist = books / "TRAPP2" / "data" / "history"
    hist.mkdir(parents=True, exist_ok=True)
    meta = []
    rng = np.random.default_rng(seed)
    series = {"SPY": walk(n + end_extra, 1, 0.008), "MSFT": walk(n + end_extra, 2), "IAU": walk(n + end_extra, 3, 0.009),
              "^VIX": 20 * np.exp(rng.normal(0, 0.05, n + end_extra).cumsum() * 0.1)}
    for i in range(40):
        series[f"S{i:02d}"] = walk(n + end_extra, 100 + i, 0.015)
    series["MSFT"][n - 1:] = series["MSFT"][n - 1:] * math.exp(-0.08)          # a puke on the latest session (index n-1)
    for t, c in series.items():
        rows = [{"date": d, "close": round(float(x), 4), "volume": 5e6} for d, x in zip(dates, c)]
        (hist / f"{t}.json").write_text(json.dumps(rows[:n] if end_extra else rows))
        meta.append({"ticker": t, "name": t + " Inc", "isetf": "true" if t in ("SPY", "IAU") else "false", "currency": "USD"})
    (books / "TRAPP2" / "data" / "master.json").write_text(json.dumps(meta))
    return dates, series


def test_run_end_to_end_and_the_ledger():
    with tempfile.TemporaryDirectory() as d:
        books, out = Path(d) / "books", Path(d) / "out"
        dates, series = write_books(books, n=900, end_extra=10)
        lib, act, led = sl.run(books, out_dir=out, write=True)
        assert act["session"] == dates[899]
        today = [e for e in act["events"] if e["d"] == act["session"]]
        assert any(e["t"] == "MSFT" and e["s"] == "sigma_puke" and e["side"] == "buy" for e in today)
        e = next(e for e in today if e["t"] == "MSFT" and e["s"] == "sigma_puke")
        assert e["v"]["z"] <= -4 and e["until"] is None and e["verdict"] in ("too few", "inconclusive", "supported", "rejected", "untested")
        assert {s["id"] for s in lib["signals"]} == {s[0] for s in sl.SIGNALS}
        for f in ("library.json", "active.json", "ledger.json", f"events/{dates[899]}.json", "events/index.json"):
            json.loads((out / f).read_text())                                  # valid, no NaN
        # the archive: the last 90 sessions, the latest not backfilled, the older ones backfilled; index lists them
        idx = json.loads((out / "events" / "index.json").read_text())
        assert idx["sessions"] == dates[810:900], (idx["sessions"][:2], idx["sessions"][-2:])
        a_last = json.loads((out / "events" / f"{dates[899]}.json").read_text())
        a_old = json.loads((out / "events" / f"{dates[850]}.json").read_text())
        assert a_last["backfilled"] is False and a_old["backfilled"] is True and a_old["verdictsAsOf"] == dates[899]
        assert all(e["d"] == dates[850] and "verdict" in e and "name" not in e for e in a_old["events"])
        assert any(e["t"] == "MSFT" and e["s"] == "sigma_puke" for e in a_last["events"])
        assert len(act["events"]) == sum(1 for e in act["events"] if e["d"] in dates[894:900])      # active: 6 sessions only
        p = next(p for p in led["predictions"] if p["t"] == "MSFT" and p["s"] == "sigma_puke")
        assert p["graded"] is None
        # ten sessions later the same books carry the rest of the history: the prediction is graded
        write_books(books, n=910, seed=7)
        lib2, act2, led2 = sl.run(books, out_dir=out, write=True)
        p2 = next(x for x in led2["predictions"] if x["id"] == p["id"])
        assert p2["graded"] and p2["graded"]["on"] == dates[904]
        c = series["MSFT"]
        assert abs(p2["graded"]["ret"] - round(math.log(c[904] / c[899]) * 1e4, 1)) < 0.2
        s = next(s for s in lib2["signals"] if s["id"] == "sigma_puke")
        assert s["live"]["graded"] >= 1
        # written once: the old latest stays as it was written (not re-marked backfilled); the new days are added
        again = json.loads((out / "events" / f"{dates[899]}.json").read_text())
        assert again["backfilled"] is False and again["verdictsAsOf"] == dates[899]
        idx2 = json.loads((out / "events" / "index.json").read_text())
        assert idx2["sessions"][-1] == dates[909] and idx2["sessions"][0] == dates[810]


def test_main_never_fails():
    # z217.1: captured - printed as-is, its "::warning::" line became a yellow annotation on every Actions run
    import contextlib
    import io
    out, err = io.StringIO(), io.StringIO()
    with tempfile.TemporaryDirectory() as d:
        os.environ["SIGNAL_BOOKS_DIR"] = d                # no books at all
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                assert sl.main() == 0
        finally:
            os.environ.pop("SIGNAL_BOOKS_DIR", None)
    assert "signal lab not run: RuntimeError: no SPY history" in err.getvalue()      # log() writes to stderr
    assert "Traceback" in err.getvalue()


if __name__ == "__main__":                       # plain-python runner (the workflow has no pytest)
    ok = fail = 0
    for name, fn in sorted((k, v) for k, v in dict(globals()).items() if k.startswith("test_") and callable(v)):
        try:
            fn()
            ok += 1
            print(f"PASS {name}")
        except Exception as ex:                  # noqa: BLE001
            import traceback
            fail += 1
            print(f"FAIL {name}: {type(ex).__name__} {ex}")
            traceback.print_exc(limit=3)
    print(f"\n{ok} passed, {fail} failed")
    sys.exit(1 if fail else 0)
