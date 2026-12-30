# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_market_wrap.py
#  z216 - the market wrap + discrepancy checks (pipeline/market_wrap.py): the NYSE week / month bases, moves over a
#  period (history closes, the trends card for the latest session, yields in bp, proxied cards skipped), the S&P 500's
#  path inside a period, the bot's P&L from its Eastern-wall-clock tape, the quant book by day, the monthly hard data,
#  the nowcast rebuilt from its drivers (real TRAPP2-1 numbers of 2026-11-18), QUANT's regime gate (its own test
#  cases), and build(): every check class on a fixture set. Offline, < 2 s.
#  Run: python tests/test_market_wrap.py   (or python -m pytest tests/test_market_wrap.py -q)
# ============================================================
import json
import os
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
os.environ["WRAP_OFFLINE"] = "1"
os.environ["TRENDS_OFFLINE"] = "1"
import market_wrap as mw  # noqa: E402

D = date.fromisoformat


def weekdays(start, end):
    out, d = [], D(start)
    while d <= D(end):
        if mw.trading_day(d):
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def hist(start, end, first, step=0.0):
    """Daily rows on NYSE sessions, close = first x (1 + step) ** i."""
    return [{"date": d, "close": round(first * (1 + step) ** i, 4), "volume": 1} for i, d in enumerate(weekdays(start, end))]


def card(sym, day, close, prev, final=True, **kw):
    return dict({"sym": sym, "date": day, "close": close, "prevClose": prev, "chg": round((close / prev - 1) * 100, 3),
                 "final": final}, **kw)


def monthly(start_year, months, f):
    out, y, m = [], start_year, 1
    for i in range(months):
        out.append({"date": f"{y:04d}-{m:02d}-01", "value": f(i)})
        m += 1
        if m > 12:
            m, y = 1, y + 1
    return {"observations": out}


# ------------------------------------------------------------------------------------------- the calendar ---
def test_calendar_bases():
    assert mw.week_base(D("2026-12-10")) == D("2026-12-04")
    assert mw.month_base(D("2026-12-10")) == D("2026-11-30")
    assert mw.week_base(D("2026-11-30")) == D("2026-11-27")          # the half day after Thanksgiving trades
    assert mw.week_base(D("2026-12-28")) == D("2026-12-24")          # Christmas Friday is a holiday
    assert mw.month_base(D("2027-01-04")) == D("2026-12-31")         # New Year's Day 2027 is a Friday holiday
    assert [d.isoformat() for d in mw.sessions_in(D("2026-11-20"), D("2026-11-30"))] == \
        ["2026-11-23", "2026-11-24", "2026-11-25", "2026-11-27", "2026-11-30"]
    et = mw.ET
    assert mw.last_closed_session(datetime(2026, 12, 11, 8, 20, tzinfo=et)) == D("2026-12-10")
    assert mw.last_closed_session(datetime(2026, 12, 11, 16, 5, tzinfo=et)) == D("2026-12-11")
    assert mw.last_closed_session(datetime(2026, 12, 13, 12, 0, tzinfo=et)) == D("2026-12-11")   # Sunday
    assert mw.in_session(datetime(2026, 12, 11, 10, 0, tzinfo=et)) and not mw.in_session(datetime(2026, 12, 25, 10, 0, tzinfo=et))


def test_symbols_match_trends():
    import trends as tr
    assert [s for s, _ in tr.INDICES] == [s for s, _ in mw.INDICES]
    assert [s for s, _ in tr.VOLS] == [s for s, _ in mw.VOLS]
    assert [s for s, _ in tr.SECTORS] == [s for s, _ in mw.SECTORS]
    assert [s for s, _ in tr.CROSS] == [s for s, _ in mw.CROSS]
    assert set(mw.GROUP) == set(mw.SYMS)


def test_workflow_lets_trends_read_every_card():
    """The z211 guard held the sectors and 5 cross-assets back; trends.yml's T21_HISTORY must list every symbol."""
    wf = (ROOT / ".github" / "workflows" / "trends.yml").read_text()
    line = next(l for l in wf.splitlines() if l.strip().startswith("T21_HISTORY:"))
    allowed = {x.strip().upper() for x in line.split(":", 1)[1].strip().strip("'\"").split(",")}
    assert set(s.upper() for s in mw.SYMS) <= allowed, set(mw.SYMS) - allowed
    import t21_mirror
    assert set(t21_mirror.HISTORY_ALLOW) <= allowed                  # nothing the guard allowed before is lost
    assert "market_wrap.py" in wf and "data/wrap" in wf and "t21_mirror_cache" in wf


# ---------------------------------------------------------------------------------------------- the market ---
def _src(fx):
    return mw.Sources(fixtures=fx)


def test_moves_daily_weekly_yields_and_proxies():
    S = D("2026-12-10")
    tl = {"date": "2026-12-10", "state": "final", "indices": {"^GSPC": card("^GSPC", "2026-12-10", 7046.57, 7258.07)},
          "vol": {"^VIX": card("^VIX", "2026-12-10", 26.23, 20.73)},
          "cross": {"^TNX": card("^TNX", "2026-12-10", 4.929, 4.937), "CL=F": None}, "sectors": {"XLK": None}}
    fx = {("TRAPP2-1", "data/history/^GSPC.json"): hist("2026-11-02", "2026-12-09", 7000, 0.001),
          ("TRAPP2-1", "data/history/^TNX.json"): [{"date": "2026-12-04", "close": 4.80}, {"date": "2026-12-09", "close": 4.937}],
          ("TRAPP2-1", "data/history/^VIX.json"): [{"date": "2026-12-04", "close": 18.0}],
          ("TRAPP2", "data/history/XLK.json"): [{"date": "2026-12-04", "close": 160.0}, {"date": "2026-12-10", "close": 152.0}]}
    mk = mw.Market(_src(fx), tl, S).load()
    d = mk.move("^GSPC", mw.prev_session(S), daily=True)
    assert d["chg"] == -2.914 and d["src"] == "trends"
    base = mw.week_base(S)
    w = mk.move("^GSPC", base)
    b = [r for r in fx[("TRAPP2-1", "data/history/^GSPC.json")] if r["date"] == "2026-12-04"][0]["close"]
    assert abs(w["chg"] - (7046.57 / b - 1) * 100) < 0.0006 and w["base"] == round(b, 4)
    t = mk.move("^TNX", base)
    assert t["chgBp"] == round((4.929 - 4.80) * 100, 1)
    v = mk.move("^VIX", base)
    assert v["points"] == round(26.23 - 18.0, 2)
    x = mk.move("XLK", base)                     # TRAPP2-1 has no XLK -> TRAPP2's same-symbol ETF
    assert abs(x["chg"] - (152 / 160 - 1) * 100) < 1e-9 and "TRAPP2" in x["src"]
    assert mk.move("CL=F", base)["chg"] is None and "no level" in mk.move("CL=F", base)["missing"]
    # an index card read from its ETF (z206 proxy) is never the index's level
    tl2 = dict(tl, proxy={"^GSPC": "SPY", "XLK": "XLK"},
               indices={"^GSPC": card("^GSPC", "2026-12-10", 683.0, 700.0)}, sectors={"XLK": card("XLK", "2026-12-10", 152.0, 155.0)})
    mk2 = mw.Market(_src({}), tl2, S).load()
    assert mk2.last("^GSPC")[0] is None and mk2.last("XLK")[0] == 152.0


def test_daily_file_fallback_skips_proxied_index():
    S = D("2026-12-10")
    fx = {("TRAPP2-ANALYTICS", "data/trends/daily/2026-12-04.json"): {
        "proxy": {"^GSPC": "SPY", "XLK": "XLK"}, "indices": {"^GSPC": card("^GSPC", "2026-12-04", 728.08, 739.2)},
        "sectors": {"XLK": card("XLK", "2026-12-04", 160.81, 161.0)}}}
    mk = mw.Market(_src(fx), {"date": "2026-12-10"}, S).load()
    assert mk.close_on("^GSPC", D("2026-12-04")) == (None, None)
    assert mk.close_on("XLK", D("2026-12-04")) == (160.81, "trends daily")


def test_path_stats_counts_drawdown_and_provisional_today():
    rows = [{"date": "2026-12-07", "chg": -1.0, "vix": 20, "pctUp": 30, "read": "sell-off"},
            {"date": "2026-12-08", "chg": 2.0, "vix": 19, "pctUp": 70, "read": "calm"},
            {"date": "2026-12-09", "chg": -3.0, "vix": 25, "pctUp": 10, "read": "sell-off"}]
    st = mw.path_stats(rows, D("2026-12-04"), D("2026-12-10"), 100.0, {"date": "2026-12-10", "chg": 0.5, "close": 98.9})
    assert (st["sessions"], st["up"], st["down"]) == (4, 2, 2)
    assert st["worst"] == {"date": "2026-12-09", "chg": -3.0} and st["vix"] == {"low": 19, "high": 25}
    lv = [100 * 0.99, 100 * 0.99 * 1.02, 100 * 0.99 * 1.02 * 0.97]
    assert abs(st["maxDrawdown"] - round((lv[2] / max(100, *lv[:2]) - 1) * 100, 2)) < 0.011
    assert st["reads"] == {"sell-off": 2, "calm": 1} and st["avgPctUp"] == round(110 / 3, 1)


# ----------------------------------------------------------------------------------------------- the books ---
def test_bot_period_from_the_tape():
    eq = [{"t": "2026-12-04T17:00:00+00:00", "value": 100000.0}, {"t": "2026-12-09T17:00:00+00:00", "value": 101000.0},
          {"t": "2026-12-10T09:30:00+00:00", "value": 100500.0}, {"t": "2026-12-10T17:00:00+00:00", "value": 99000.0}]
    bot = {"trades": [{"ticker": "A", "entryDate": "2026-12-08", "status": "open"},
                      {"ticker": "B", "entryDate": "2026-11-20", "exitDate": "2026-12-09", "status": "closed", "pnl": 120.0, "won": True},
                      {"ticker": "C", "entryDate": "2026-12-07", "exitDate": "2026-12-10", "status": "closed", "pnl": -80.0, "won": False},
                      {"ticker": "D", "entryDate": "2026-11-01", "exitDate": "2026-12-03", "status": "closed", "pnl": 999.0, "won": True}]}
    w = mw.bot_period(eq, bot, D("2026-12-04"), D("2026-12-10"), -3.0)
    assert w["pnl"] == -1000.0 and w["ret"] == -1.0 and w["vsSpx"] == 2.0 and w["src"] == "equity tape"
    assert (w["opened"], w["closed"], w["wins"], w["losses"], w["realized"]) == (2, 2, 1, 1, 40.0)
    assert w["best"]["ticker"] == "B" and w["worst"]["ticker"] == "C"
    assert w["asOf"].startswith("2026-12-10T17:00:00-05:00")         # Eastern wall clock, not UTC
    d = mw.bot_period(eq, bot, D("2026-12-09"), D("2026-12-10"), None)
    assert d["pnl"] == -2000.0 and "vsSpx" not in d


def test_quant_period():
    summ = {"byDay": [["2026-12-04", {"n": 3, "pnl": 10}], ["2026-12-08", {"n": 2, "pnl": -4.5}], ["2026-12-10", {"n": 1, "pnl": 1}]]}
    assert mw.quant_period(summ, D("2026-12-04"), D("2026-12-10")) == {"trades": 3, "pnl": -3.5}


# --------------------------------------------------------------------------------------------- the macro ---
def test_hard_data_reads_acceleration():
    up = monthly(2010, 200, lambda i: 100 * 1.02 ** (i / 12) * (1 + 0.00002 * i * i / 12))   # accelerating growth
    flat_cpi = monthly(2010, 200, lambda i: 100 * 1.02 ** (i / 12))
    h = mw.hard_data({"INDPRO": up, "PAYEMS": up, "RSAFS": up, "CPIAUCSL": flat_cpi})
    assert h["growthDir"] == "accelerating" and h["growth"] > 0
    assert [c["series"] for c in h["components"]] == ["INDPRO", "PAYEMS", "RSAFS"] and all(c["month"] for c in h["components"])
    down = monthly(2010, 200, lambda i: 100 * 1.02 ** (i / 12) * (1 - 0.00002 * i * i / 12))
    h2 = mw.hard_data({"INDPRO": down, "PAYEMS": down, "RSAFS": down, "CPIAUCSL": flat_cpi})
    assert h2["growthDir"] == "decelerating" and h2["quad"] in (3, 4)


def test_fill_gaps_like_the_official_quad():
    X = {"2025-08-01": 1.0, "2025-09-01": 2.0, "2025-11-01": 4.0, "2026-02-01": 9.0}
    f = mw.fill_gaps(X)
    assert f["2025-10-01"] == 3.0                    # one missing month: the neighbours' average
    assert "2025-12-01" not in f and "2026-01-01" not in f     # two in a row: left out


def test_official_cpi_roc_13_month_window():
    """FRED has no 2025-10 CPI: 'value 12 rows back' reaches 13 months back for 2025-11 .. 2026-10."""
    obs, v, y, m = [], 300.0, 2024, 1
    while (y, m) <= (2026, 12):
        if (y, m) != (2025, 10):
            obs.append({"date": f"{y:04d}-{m:02d}-01", "value": round(v, 4)})
        v *= 1.0025                                # +0.25 % a month, every month (the missing one included)
        m += 1
        if m > 12:
            m, y = 1, y + 1
    doc = {"observations": obs}
    r = mw.official_cpi_roc(doc, "2026-11-01")     # 12-month now vs 13-month three months ago -> biased down
    assert r["spans"] == {"2026-11": 12, "2026-08": 13}
    assert abs(r["corrected"]) < 0.01 and r["official"] < -0.2
    r2 = mw.official_cpi_roc(doc, "2026-06-01")    # both 13-month -> about right
    assert r2["spans"] == {"2026-06": 13, "2026-03": 13} and abs(r2["official"] - r2["corrected"]) < 0.02


def test_nowcast_rebuilds_from_its_drivers_real_2026_11_18():
    nc = {"quad": 4, "growthScore": -0.5971, "inflationScore": -0.4785,
          "drivers": [{"signal": "VIXCLS", "value": 0.819}, {"signal": "T10Y2Y", "value": -0.677},
                      {"signal": "DCOILWTICO", "value": -0.656}, {"signal": "DEXUSEU", "value": -0.65},
                      {"signal": "BAMLH0A0HYM2", "value": 0.646}, {"signal": "DGS2", "value": 0.284},
                      {"signal": "DGS10", "value": 0.057}]}
    p = mw.nowcast_parts(nc)
    assert abs(p["growth"]["score"] - nc["growthScore"]) < 0.002 and abs(p["inflation"]["score"] - nc["inflationScore"]) < 0.002
    assert p["growth"]["top"][0]["signal"] == "BAMLH0A0HYM2" and p["inflation"]["top"][0]["signal"] == "DCOILWTICO"
    assert mw.classify(nc["growthScore"], nc["inflationScore"], mw.NOWCAST_DEAD) == 4


def test_regime_gate_matches_quant():
    """TRAPP2-QUANT tests/test_lab.py RegimeGate.test_gate, on this copy."""
    d = D("2026-11-09")
    fresh = {"certainty": 0.71, "threshold": 0.65, "dialedIn": True, "asOf": "2026-11-06"}
    q = lambda a: {"agree": {"sameQuad": a}}                       # noqa: E731
    assert mw.regime_gate(q(True), fresh, d)["ok"]
    assert not mw.regime_gate(q(False), fresh, d)["ok"]
    g = mw.regime_gate(q(True), dict(fresh, dialedIn=False, certainty=0.335), d)
    assert not g["ok"] and g["why"] == "certainty 34% < 65% - not dialed in"
    assert "days old" in mw.regime_gate(q(True), dict(fresh, asOf="2026-10-20"), d)["why"]
    g = mw.regime_gate({"agree": {"sameQuad": None}}, {}, d)
    assert not g["ok"] and "no regime certainty file" in g["why"]


def test_quad_line_reads_like_the_quant_tab():
    q = {"official": {"quad": 2, "asOf": "2026-11-01"}, "nowcast": {"quad": 4, "asOf": "2026-12-10"},
         "agree": {"sameQuad": False, "note": "the market nowcast (Q4) and the official GDP/CPI quad (Q2) disagree on growth and inflation"}}
    assert mw.quad_line(q) == ("macro quad: Q2 Reflation official GDP/CPI · 2026-11-01 · Q4 Deflation market nowcast · 2026-12-10"
                               " ⚠ the market nowcast (Q4) and the official GDP/CPI quad (Q2) disagree on growth and inflation")


# ----------------------------------------------------------------------------------------------- build() ---
def fixture_set(now_note="session"):
    S = "2026-12-10"
    tl = {"asOf": "2026-12-10T23:45:21Z", "date": S, "state": "final",
          "indices": {"^GSPC": card("^GSPC", S, 7046.57, 7258.07, weeks={"weekToDate": -3.43})},
          "vol": {"^VIX": card("^VIX", S, 26.23, 20.73)},
          "sectors": {"XLK": None, "XLU": card("XLU", S, 44.0, 43.5)},
          "cross": {"^TNX": card("^TNX", S, 4.929, 4.937), "DX-Y.NYB": None},
          "internals": {"members": 504, "priced": 439, "weightPriced": 0.962, "up": 23, "down": 416, "pctUp": 5.2,
                        "ew": -2.892, "cw": -2.916},
          "read": {"state": "heavy sell-off", "label": "heavy sell-off", "on": 5, "of": 7},
          "notable": [{"sev": 3, "text": "The sell-off read: heavy sell-off"}, {"sev": 1, "text": "minor"}],
          "flows": {"label": "selling"}}
    spx_b = 7046.57 / (1 - 0.0343)
    fx = {("TRAPP2-ANALYTICS", "data/trends/latest.json"): tl,
          ("TRAPP2-ANALYTICS", "data/trends/history.json"): {"rows": [
              {"date": "2026-12-07", "chg": -0.95, "vix": 22.0, "pctUp": 30, "read": "sell-off"},
              {"date": "2026-12-08", "chg": 0.48, "vix": 21.8, "pctUp": 60, "read": "sell-off"},
              {"date": "2026-12-09", "chg": 0.01, "vix": 20.7, "pctUp": 48, "read": "sell-off"},
              {"date": S, "chg": -2.914, "vix": 26.23, "pctUp": 5.2, "read": "heavy sell-off"}]},
          ("TRAPP2-ANALYTICS", "data/trends/daily/2026-12-10.json"): {"sectors": {"XLK": None}, "cross": {"DX-Y.NYB": None}},
          ("TRAPP2-ANALYTICS", "data/trends/daily/2026-12-09.json"): {"sectors": {"XLK": None}, "cross": {"DX-Y.NYB": None}},
          ("TRAPP2-ANALYTICS", "data/trends/daily/2026-12-08.json"): {"sectors": {"XLK": None}, "cross": {"DX-Y.NYB": None}},
          ("TRAPP2-ANALYTICS", "data/trends/daily/2026-12-07.json"): {"sectors": {"XLK": {"close": 1}}, "cross": {"DX-Y.NYB": None}},
          ("TRAPP2-ANALYTICS", "data/health.json"): {"asOf": "2026-12-11T15:00:00Z", "summary": {"ok": 33, "notDue": 0},
                                                     "checks": [{"name": "Credit index", "repo": "TRAPP2-CREDIT", "path": "data/credit_index.json",
                                                                 "status": "stale", "ageMinutes": 4000, "maxMinutes": 1800}]},
          ("TRAPP2-ANALYTICS", "data/warning/signals.json"): {"asOf": "2026-12-11T07:20:39Z", "risk": 48.3, "level": "moderate",
                                                              "regime": "late cycle (debt-fuelled)", "headline": "MODERATE"},
          ("TRAPP2-1", "data/history/^GSPC.json"): [{"date": "2026-11-30", "close": 7300.0}, {"date": "2026-12-04", "close": round(spx_b, 4)},
                                                    {"date": "2026-12-09", "close": 7258.07}],
          ("TRAPP2-1", "data/macro/quad.json"): {
              "nowcast_generated_at": "2026-12-11T03:46:00+00:00",
              "official": {"quad": 2, "asOf": "2026-11-01", "gdpQuarter": "2026-07-01", "growthRoC": 0.0012, "inflationRoC": 0.0054},
              "nowcast": {"quad": 4, "asOf": S, "growthScore": -0.5971, "inflationScore": -0.4785,
                          "drivers": [{"signal": "VIXCLS", "value": 0.819}, {"signal": "T10Y2Y", "value": -0.677},
                                      {"signal": "DCOILWTICO", "value": -0.656}, {"signal": "DEXUSEU", "value": -0.65},
                                      {"signal": "BAMLH0A0HYM2", "value": 0.646}, {"signal": "DGS2", "value": 0.284},
                                      {"signal": "DGS10", "value": 0.057}],
                          "asOfInputs": {"DCOILWTICO": "2026-12-08", "DEXUSEU": "2026-11-20"}},
              "agree": {"sameQuad": False, "growth": False, "inflation": False, "note": "disagree on growth and inflation"}},
          ("TRAPP2-1", "data/regime_certainty.json"): {"asOf": S, "generatedAt": "2026-12-11T04:00:00+00:00", "certainty": 0.38,
                                                       "threshold": 0.65, "dialedIn": False, "mode": "regime-agnostic",
                                                       "quadNowcast": 4, "quadOfficial": 3, "why": ["x"]},
          ("TRAPP2-1", "data/quad_calls.json"): [{"date": "2026-12-03", "quad": 1}, {"date": "2026-12-08", "quad": 4},
                                                 {"date": "2026-12-09", "quad": 2}, {"date": S, "quad": 4}],
          ("TRAPP2-BOT", "data/bot_training_data.json"): {
              "generatedAt": "2026-12-11T13:05:00+00:00", "risk": {"at": "2026-12-11T13:04:00Z", "dialedIn": True, "drawdown": {"dd": 0.14}},
              "openPositions": [{"ticker": "A"}], "trades": [], "equityCurve": [{"date": S, "value": 103643.03}]},
          ("TRAPP2-BOT", "data/bot_equity_history.json"): [{"t": "2026-12-09T17:00:00+00:00", "value": 105000.0},
                                                           {"t": "2026-12-10T17:00:00+00:00", "value": 103590.09, "openCount": 39, "priced": 38}],
          ("TRAPP2-QUANT", "data/quant/summary.json"): {"asOf": "2026-12-10T21:02:05+00:00", "live": {"n": 14, "winRate": 0.2857, "tStat": -0.74},
                                                       "byDay": [["2026-12-10", {"n": 0, "pnl": 0}]]},
          ("TRAPP2-QUANT", "data/quant/gate.json"): {"strategies": {"a": {"pass": False}}, "rules": {"minTrades": 200}},
          ("TRAPP2-OPTIONS", "data/options/market.json"): {"asOf": "2026-12-10T21:35:45Z", "appSignal": {"indexIV": 0.2458, "volRegime": "stressed"},
                                                          "breadth": {"putCallOI": 1.186}, "history": [{"d": "2026-12-04", "idx": 0.211}, {"d": S, "idx": 0.2458}]}}
    return fx


def _ids(doc):
    return {c["id"]: c for c in doc["checks"]}


def test_build_checks_every_class():
    now = datetime(2026, 12, 11, 15, 30, tzinfo=timezone.utc)              # 1030 ET Friday, in the session
    doc = mw.build(_src(fixture_set()), now)
    c = _ids(doc)
    assert c["markets.missing"]["sev"] == "error" and "XLK" in c["markets.missing"]["title"] and "since Dec 8" in c["markets.missing"]["title"]
    assert "T21_HISTORY" in c["markets.missing"]["fix"]
    assert c["markets.internals"]["sev"] == "ok"
    assert c["markets.week"]["sev"] == "ok", c["markets.week"]                # history closes vs the trends card agree
    q = c["macro.quad"]
    assert q["sev"] == "divergence" and q["values"]["axes"] == ["growth", "inflation"] and "Not a data error" in q["detail"]
    assert "Q2 Reflation" in q["title"] and "Q4 Deflation" in q["title"]
    assert c["macro.certainty_basis"]["sev"] == "error"                      # written after the quad, scored Q3 not Q2
    assert c["macro.nowcast_inputs"]["sev"] == "stale" and "EUR/USD" in c["macro.nowcast_inputs"]["title"]
    assert c["macro.gate"]["title"].startswith("QUANT regime gate SHUT - certainty 38% < 65% - not dialed in")
    assert c["bot.dialed"]["sev"] == "error"                                 # the bot passed after the certainty and says YES
    assert c["bot.priced"]["sev"] == "watch" and {k: c["bot.priced"]["values"][k] for k in ("openCount", "priced")} == {"openCount": 39, "priced": 38}
    assert isinstance(c["bot.priced"]["values"]["unpriced"], list)                     # z229: the unpriced tickers by name
    assert c["health.data/credit_index.json"]["sev"] == "stale"
    assert c["markets.vix_iv"]["sev"] == "ok"
    assert c["quant.gate"]["sev"] == "watch"
    order = [mw.SEV_ORDER[x["sev"]] for x in doc["checks"]]
    assert order == sorted(order)
    assert doc["summary"]["error"] == sum(1 for x in doc["checks"] if x["sev"] == "error")
    # the periods
    p = doc["periods"]
    assert p["daily"]["label"] == "Thu Dec 10" and p["daily"]["read"]["label"] == "heavy sell-off"
    assert p["daily"]["notable"] == ["The sell-off read: heavy sell-off"]
    assert p["weekly"]["from"] == "2026-12-04" and p["weekly"]["sessions"] == 4 and not p["weekly"]["complete"]
    assert p["monthly"]["from"] == "2026-11-30" and p["monthly"]["label"] == "December 2026 (to date)"
    assert p["prevWeek"]["through"] == "2026-12-04" and p["prevMonth"]["through"] == "2026-11-30"
    w = mw.rows_by(p["weekly"]["markets"])["^GSPC"]
    assert abs(w["chg"] - (-3.43)) < 0.01
    assert p["daily"]["bot"]["pnl"] == round(103590.09 - 105000.0, 2)
    assert doc["macro"]["nowcastFlips"]["weekly"]["changes"] == 3          # Q1 (Dec 3) -> Q4 -> Q2 -> Q4
    assert any(b.startswith("Macro: data Q2 Reflation vs markets Q4 Deflation") for b in p["daily"]["bullets"])
    assert doc["snapshot"][0].startswith("macro quad: Q2 Reflation official GDP/CPI · 2026-11-01")
    s = json.dumps(doc, allow_nan=False)
    assert len(s) < 60000


def test_bot_loop_error_only_in_session():
    fx = fixture_set()
    fx[("TRAPP2-BOT", "data/bot_training_data.json")]["generatedAt"] = "2026-12-11T13:05:00+00:00"   # 0805 ET
    live = _ids(mw.build(_src(fx), datetime(2026, 12, 11, 16, 30, tzinfo=timezone.utc)))           # 1130 ET
    assert live["bot.loop"]["sev"] == "error" and "min ago" in live["bot.loop"]["title"]
    pre = _ids(mw.build(_src(fx), datetime(2026, 12, 11, 13, 30, tzinfo=timezone.utc)))            # 0830 ET
    assert pre["bot.loop"]["sev"] == "ok"


def test_quads_agreeing_and_certainty_lagging_the_quad():
    fx = fixture_set()
    q = fx[("TRAPP2-1", "data/macro/quad.json")]
    q["official"]["quad"], q["official"]["growthRoC"], q["official"]["inflationRoC"] = 4, -0.001, -0.002
    q["agree"] = {"sameQuad": True}
    cert = fx[("TRAPP2-1", "data/regime_certainty.json")]
    cert.update(quadOfficial=2, quadNowcast=4, generatedAt="2026-12-10T20:00:00+00:00")     # before the nowcast
    c = _ids(mw.build(_src(fx), datetime(2026, 12, 11, 15, 30, tzinfo=timezone.utc)))
    assert c["macro.quad"]["sev"] == "ok" and c["macro.certainty_basis"]["sev"] == "watch"
    assert "they agree with both" in c["macro.quad"]["detail"] or "they disagree with both" in c["macro.quad"]["detail"] \
        or "Latest monthly hard data" not in c["macro.quad"]["detail"]


def test_official_math_and_nowcast_math_errors():
    fx = fixture_set()
    q = fx[("TRAPP2-1", "data/macro/quad.json")]
    q["official"]["growthRoC"] = -0.002                           # says Q2 but growth fell -> Q3
    q["nowcast"]["drivers"] = [{"signal": "VIXCLS", "value": 0.819}]          # scores no longer rebuild
    c = _ids(mw.build(_src(fx), datetime(2026, 12, 11, 15, 30, tzinfo=timezone.utc)))
    assert c["macro.official_math"]["sev"] == "error" and c["macro.nowcast_math"]["sev"] == "watch"


def test_et_label_am_pm():
    assert mw.et_label("2026-12-10T20:36:27.246740+00:00") == "Dec 10, 3:36 PM ET"
    assert mw.et_label("2026-12-11T05:05:00Z") == "Dec 11, 12:05 AM ET"
    assert mw.et_label("2026-07-01T16:00:00Z") == "Jul 1, 12:00 PM ET"          # EDT


def test_write_if_changed_ignores_generated_at():
    doc = {"generatedAt": "a", "x": 1}
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "wrap" / "latest.json"
        assert mw.write_if_changed(p, doc)
        assert not mw.write_if_changed(p, dict(doc, generatedAt="b"))
        assert mw.write_if_changed(p, dict(doc, x=2))
        assert json.loads(p.read_text())["x"] == 2


def test_main_never_fails():
    """A broken input set must not fail the trends job."""
    class Boom(mw.Sources):
        def get(self, repo, path):
            raise RuntimeError("boom")
    orig = mw.Sources
    mw.Sources = Boom
    try:
        assert mw.main() == 0
    finally:
        mw.Sources = orig


def test_z218_cards_read_across_a_history_hole():
    fx = fixture_set()
    tl = fx[("TRAPP2-ANALYTICS", "data/trends/latest.json")]
    t0 = datetime(2026, 12, 11, 15, 30, tzinfo=timezone.utc)
    c = _ids(mw.build(_src(fx), t0))
    assert "markets.span" not in c and "markets.gaps" not in c                     # clean cards: nothing said
    g = tl["indices"]["^GSPC"]
    g.update(historyGap={"n": 3, "missing": ["2026-12-08", "2026-12-09", "2026-12-10"], "through": "2026-12-10"},
             priorFrom={"source": "tape", "date": "2026-12-10"})
    c = _ids(mw.build(_src(fx), t0))
    assert c["markets.gaps"]["sev"] == "stale" and "S&P 500: 3 through 2026-12-10" in c["markets.gaps"]["title"]
    tl["indices"]["^IXIC"] = dict(g, sym="^IXIC", chgSessions=5)
    c = _ids(mw.build(_src(fx), t0))
    assert c["markets.span"]["sev"] == "error" and "^IXIC (5 sessions)" in c["markets.span"]["title"]


def _audit():
    return {"build": "z220", "asOf": "2026-12-11T12:10:00Z",
            "counts": {"equities": 2195, "withSec": 431, "withYahoo": 2149, "ok": 1640, "none": 1, "pendingSec": 1300, "heldBack": 5100,
                       "listedDebt": 46, "fixed": 2, "items": 5},
            "items": [{"id": "fin:ZZZ:none", "type": "dataCheck", "area": "Financials", "kind": "missing", "sev": "error", "ticker": "ZZZ", "mcap": 1e9,
                       "label": "ZZZ: no financial statements at all", "detail": "x"},
                      {"id": "fin:TSM:missing:abc", "type": "dataCheck", "area": "Financials", "kind": "missing", "sev": "error", "ticker": "TSM",
                       "mcap": 1.2e12, "label": "TSM: 2 fields", "detail": "y",
                       "fields": [{"stmt": "balance", "period": "2025-12-31", "field": "totalCurrentLiabilities", "label": "current liabilities"},
                                  {"stmt": "income", "period": "2025-12-31", "field": "epsdiluted", "label": "diluted EPS"}]},
                      {"id": "fin:NVDA:stale:2026-10-25", "type": "dataCheck", "area": "Financials", "kind": "stale", "sev": "stale", "ticker": "NVDA",
                       "mcap": 4e12, "label": "NVDA stale", "detail": "z", "shown": "2026-07-31", "filedPeriod": "2026-10-25"},
                      {"id": "fin:AAPL:disagree:income:2026-09-27:netIncome", "type": "dataCheck", "area": "Financials", "kind": "disagree",
                       "sev": "watch", "ticker": "AAPL", "mcap": 3.5e12, "label": "AAPL differs", "detail": "w"},
                      {"id": "fin:BX:identity:2026-09-30", "type": "dataCheck", "area": "Financials", "kind": "identity", "sev": "error",
                       "ticker": "BX", "mcap": 1.5e11, "label": "BX doesn't add up", "detail": "v"}]}


def test_z220_financials_and_review_feed():
    now = datetime(2026, 12, 11, 15, 30, tzinfo=timezone.utc)
    fx = fixture_set()
    doc = mw.build(_src(fx), now)                                                   # no audit, no XTRAPP yet
    c = _ids(doc)
    assert c["fin.audit"]["sev"] == "error" and c["review.xtrapp"]["sev"] == "watch"
    feed = doc["_feed"]
    ids = [x["id"] for x in feed["items"]]
    assert "wrap:bot.dialed:2026-12-10" in ids and "wrap:health.data/credit_index.json:2026-12-10" in ids
    assert not any(i.startswith("wrap:macro.quad") for i in ids)                     # a divergence is information, not a review item
    assert "wrap:fin.audit:2026-12-10" not in ids                                     # Financials checks are summaries; their cards go
    assert c["bot.dialed"]["review"] == "wrap:bot.dialed:2026-12-10"
    # the audit + a decision made in Review
    fx[("TRAPP2-ANALYTICS", "data/fin/audit.json")] = _audit()
    fx[("XTRAPP", "data/xtrapp_data.json")] = {"updatedAt": "2026-12-11T15:00:00Z", "reviewResolved": {
        "wrap:bot.dialed:2026-12-10": "2026-12-11T15:10:00Z", "fin:BX:identity:2026-09-30": "2026-12-11T15:11:00Z"}}
    doc = mw.build(_src(fx), now)
    c, feed = _ids(doc), doc["_feed"]
    ids = [x["id"] for x in feed["items"]]
    assert "review.xtrapp" not in c and "fin.audit" not in c
    assert c["bot.dialed"]["reviewed"] == "2026-12-11T15:10:00Z" and "wrap:bot.dialed:2026-12-10" not in ids
    assert "fin:BX:identity:2026-09-30" not in ids and "fin.identity" not in c          # decided in Review: not raised again
    assert c["fin.none"]["sev"] == "error" and "ZZZ" in c["fin.none"]["title"]
    assert c["fin.missing"]["sev"] == "error" and "TSM" in c["fin.missing"]["title"] and "current liabilities (1)" in c["fin.missing"]["detail"]
    assert c["fin.stale"]["sev"] == "stale" and "NVDA shows 2026-07-31 (SEC 2026-10-25)" in c["fin.stale"]["detail"]
    assert c["fin.disagree"]["sev"] == "divergence" and c["fin.coverage"]["sev"] == "watch"
    assert "1640 of 2195 equities complete" in c["fin.coverage"]["title"] and "1 cards reviewed" in c["fin.coverage"]["detail"]
    fin_ids = [i for i in ids if i.startswith("fin:")]
    assert fin_ids[:2] == ["fin:TSM:missing:abc", "fin:ZZZ:none"] and fin_ids[2] == "fin:NVDA:stale:2026-10-25"   # errors first, biggest first
    assert all(x["source"] == "Financials audit" for x in feed["items"] if x["id"].startswith("fin:"))
    assert feed["counts"]["reviewed"] == 2 and doc["review"]["open"] == len(feed["items"])
    assert c["fin.missing"]["review"] == "fin" and "fin.missing.watch" not in c
    order = [mw.SEV_ORDER[x["sev"]] for x in doc["checks"]]
    assert order == sorted(order)
    # z385: both put back in Review in one press - they are in the feed again, and the check is open
    fx[("XTRAPP", "data/xtrapp_data.json")]["reviewHistory"] = [{"id": "undo:x", "a": "undo", "at": "2026-12-11T15:20:00Z", "items": [
        {"id": "wrap:bot.dialed:2026-12-10"}, {"id": "fin:BX:identity:2026-09-30"}]}]
    again = mw.build(_src(fx), now)
    ids = [x["id"] for x in again["_feed"]["items"]]
    assert "wrap:bot.dialed:2026-12-10" in ids and "fin:BX:identity:2026-09-30" in ids and again["_feed"]["counts"]["reviewed"] == 0
    assert "reviewed" not in _ids(again)["bot.dialed"]
    # an old audit is stale
    fx[("TRAPP2-ANALYTICS", "data/fin/audit.json")]["asOf"] = "2026-12-09T12:00:00Z"
    assert _ids(mw.build(_src(fx), now))["fin.age"]["sev"] == "stale"
    assert len(json.dumps({k: v for k, v in doc.items() if k != "_feed"}, allow_nan=False)) < 70000



def test_z229_unpriced_and_frozen_positions_named():
    fx = fixture_set()
    fx[("TRAPP2-BOT", "data/bot_training_data.json")]["trades"] = [
        {"ticker": "PBRG", "name": "Leverage Shares 2X Long PBR Daily ETF", "status": "open", "instrument": "shares", "entryDate": "2026-10-28",
         "entryPrice": 66.83, "lastPrice": 66.83, "unpricedSince": "2026-11-27"},
        {"ticker": "SSNLF", "name": "Samsung Electronics", "status": "open", "instrument": "shares", "entryDate": "2026-12-01",
         "entryPrice": 65.209999, "lastPrice": 65.209999, "lastReview": {"daysHeld": 13}},
        {"ticker": "LLY", "status": "open", "instrument": "shares", "entryPrice": 1409.81, "lastPrice": 1314.35, "lastReview": {"daysHeld": 33}},
        {"ticker": "TSM", "status": "open", "instrument": "shares", "entryPrice": 349.8, "lastPrice": 349.8, "lastReview": {"daysHeld": 0}}]
    c = _ids(mw.build(_src(fx), datetime(2026, 12, 11, 15, 30, tzinfo=timezone.utc)))
    assert "PBRG (Leverage Shares 2X Long PBR Daily ETF, opened 2026-10-28, no price since 2026-11-27)" in c["bot.priced"]["title"]
    assert c["bot.priced"]["values"]["unpriced"] == ["PBRG"]
    f = c["bot.frozen"]
    assert f["sev"] == "watch" and f["values"]["tickers"] == ["SSNLF"] and "SSNLF (65.21, 13 sessions)" in f["title"]   # not LLY, not a new TSM

def test_z233_missing_fields_error_vs_watch():
    now = datetime(2026, 12, 19, 13, 30, tzinfo=timezone.utc)
    fx = fixture_set()
    au = _audit()
    au["asOf"] = "2026-12-19T12:49:00Z"
    f = lambda field, label: {"stmt": "incomeQuarterly", "period": "2026-09-30", "field": field, "label": label}
    au["items"] += [
        {"id": "fin:LNVGY:missing:a", "type": "dataCheck", "area": "Financials", "kind": "missing", "sev": "error", "ticker": "LNVGY",
         "mcap": 3.2e10, "label": "LNVGY", "detail": "d", "fields": [f("netIncome", "net income"), f("costOfRevenue", "cost of revenue")]},
        {"id": "fin:ORCL:missing:b", "type": "dataCheck", "area": "Financials", "kind": "missing", "sev": "watch", "ticker": "ORCL",
         "mcap": 5e11, "label": "ORCL", "detail": "d", "fields": [f("costOfRevenue", "cost of revenue")]},
        {"id": "fin:RY:missing:c", "type": "dataCheck", "area": "Financials", "kind": "missing", "sev": "watch", "ticker": "RY",
         "mcap": 2e11, "label": "RY", "detail": "d", "fields": [f("netIncome", "net income")]}]
    fx[("TRAPP2-ANALYTICS", "data/fin/audit.json")] = au
    doc = mw.build(_src(fx), now)
    c = _ids(doc)
    m, w = c["fin.missing"], c["fin.missing.watch"]
    assert m["sev"] == "error" and m["title"].startswith("2 companies are missing a core figure") and "TSM, LNVGY" in m["title"]
    assert m["values"]["open"] == 2 and "net income (1)" in m["detail"] and "cost of revenue (1)" in m["detail"]
    assert w["sev"] == "watch" and w["title"].startswith("2 more companies have a secondary line or a foreign filer's quarter missing: ORCL, RY")
    assert w["values"] == {"open": 2, "fields": 2} and w["review"] == "fin" and m["review"] == "fin"
    assert "fin:ORCL:missing:b" in [x["id"] for x in doc["_feed"]["items"]]


def _ledger(asof="2026-12-19T13:00:00Z"):
    f = lambda check, sev, trade, tk, title: {"id": f"ledger:{check}:{trade}", "check": check, "sev": sev, "trade": trade, "ticker": tk,
                                               "date": "2026-12-02", "title": title, "detail": f"{check} detail", "fix": "Correct it."}
    return {"build": "z234", "asOf": asof, "ledger": 105787.63, "bankroll": 105787.63,
            "counts": {"trades": 152, "open": 38, "closed": 111, "void": 3, "corrected": 4, "errors": 2, "watch": 3,
                       "byCheck": {"stop-on-bad-quote": 2, "exit-stale-quote": 2, "exit-off-model": 1}},
            "findings": [f("stop-on-bad-quote", "error", "A-1-opt", "A", "A call 180: option-stop while the stock moved +0.6 % its way"),
                         f("stop-on-bad-quote", "error", "GME-1-opt", "GME", "GME call 26: option-stop while the stock moved +6.1 % its way"),
                         f("exit-off-model", "watch", "XOM-1-opt", "XOM", "XOM call 180 exited at +7.25 - the model says +4.80"),
                         f("exit-stale-quote", "watch", "XOM-1-opt", "XOM", "XOM call 180 exited on 11-02 at a quote from 10-30's chain"),
                         f("exit-stale-quote", "watch", "TSM-1-opt", "TSM", "TSM call 450 exited at a quote from 11-04's chain")],
            "corrections": [{"id": "C-2026-12-19-EOG", "ticker": "EOG", "kind": "reprice-exit", "ledgerChange": 2395.84},
                            {"id": "C-2026-12-19-SSNLF-1", "ticker": "SSNLF", "kind": "bust", "ledgerChange": 2.03},
                            {"id": "C-2026-12-19-SSNLF-2", "ticker": "SSNLF", "kind": "bust", "ledgerChange": 0.0},
                            {"id": "C-2026-12-19-PBRG", "ticker": "PBRG", "kind": "bust", "ledgerChange": 0.0}]}


def test_z234_bot_ledger_audit_in_the_report_and_review():
    now = datetime(2026, 12, 19, 14, 0, tzinfo=timezone.utc)
    fx = fixture_set()
    doc = mw.build(_src(fx), now)                                                   # no ledger audit yet
    c = _ids(doc)
    assert c["bot.ledger"]["sev"] == "watch" and "No bot ledger audit yet" in c["bot.ledger"]["title"]
    fx[("TRAPP2-BOT", "data/ledger_audit.json")] = _ledger()
    fx[("XTRAPP", "data/xtrapp_data.json")] = {"updatedAt": "2026-12-19T13:30:00Z",
                                                "reviewResolved": {"ledger:TSM-1-opt:exit-stale-quote": "2026-12-19T13:31:00Z"}}
    doc = mw.build(_src(fx), now)
    c, feed = _ids(doc), doc["_feed"]
    b = c["bot.ledger"]
    assert b["sev"] == "error" and b["title"].startswith("2 bot trades the ledger can't stand behind: A (stop-on-bad-quote), GME")
    assert "4 corrections applied (EOG, SSNLF, SSNLF, PBRG; the ledger +$2,397.87)" in b["detail"] and b["review"] == "ledger"
    assert b["values"] == {"open": 3, "errors": 2, "watch": 1, "corrected": 4}
    led = [x for x in feed["items"] if x.get("source") == "Bot ledger audit"]
    assert [x["id"] for x in led] == ["ledger:A-1-opt:stop-on-bad-quote", "ledger:GME-1-opt:stop-on-bad-quote",
                                      "ledger:XOM-1-opt:exit-off-model+exit-stale-quote"]          # one card per trade; TSM decided
    x = led[2]
    assert x["sev"] == "watch" and x["label"].endswith("(2 findings, all below)") and "exit-stale-quote: exit-stale-quote detail" in x["detail"]
    assert not any(i["id"].startswith("wrap:bot.ledger") for i in feed["items"])                 # the summary isn't a card itself
    assert "Bot ledger audit" in json.dumps(doc.get("inputs"))                                       # the inputs table names it
    # an old audit, and a clean one
    fx[("TRAPP2-BOT", "data/ledger_audit.json")] = dict(_ledger(asof="2026-12-10T13:00:00Z"), findings=[], counts={"trades": 152})
    c = _ids(mw.build(_src(fx), now))
    assert c["bot.ledger.age"]["sev"] == "stale" and c["bot.ledger"]["sev"] == "ok" and "holds up" in c["bot.ledger"]["title"]


def test_z239_privacy_guard_sr_top():
    """SR-TOP's done test as a check: the key-only files must not answer a request with no key."""
    now = datetime(2026, 12, 22, 14, 0, tzinfo=timezone.utc)
    fx = fixture_set()
    c = _ids(mw.build(_src(fx), now))                                       # fixtures: absent = 404 = private
    assert c["privacy.public"]["sev"] == "ok" and "isn't public" in c["privacy.public"]["title"]
    fx[("public", "XTRAPP", "data/xtrapp_data.json")] = 200                  # today: both files answer anyone
    fx[("public", "TRAPP2-PORT", "data/portfolio_data.json")] = 200
    doc = mw.build(_src(fx), now)
    c, feed = _ids(doc), doc["_feed"]
    x = c["privacy.public"]
    assert x["sev"] == "error" and x["area"] == "Privacy"
    assert x["title"] == "Key-only data answers anyone with the link: TRAPP2-PORT data/portfolio_data.json, XTRAPP data/xtrapp_data.json"
    assert "PRIVATE_READ_TOKEN" in x["fix"] and "make TRAPP2-PORT and XTRAPP private" in x["fix"]
    assert x["values"] == {"TRAPP2-PORT/data/portfolio_data.json": 200, "XTRAPP/data/xtrapp_data.json": 200}
    assert any("privacy.public" in i["id"] for i in feed["items"])          # an error is in Review until fixed
    assert doc["privacy"] == [{"repo": "TRAPP2-PORT", "path": "data/portfolio_data.json", "status": 200},
                              {"repo": "XTRAPP", "path": "data/xtrapp_data.json", "status": 200}]
    fx[("public", "TRAPP2-PORT", "data/portfolio_data.json")] = 404          # one locked, the other can't be reached
    fx[("public", "XTRAPP", "data/xtrapp_data.json")] = None
    assert _ids(mw.build(_src(fx), now))["privacy.public"]["sev"] == "watch"
    assert "TRAPP2-BOT" not in json.dumps([p for p in mw.private_read.PRIVATE_PATHS])  # Bets stays public (entry 22)



def test_z247_credit_sentence_in_context():
    """z247: the wrap adds credit_context.py's sentence to In context while an episode is on; without the inputs it is
    listed under skipped (kind credit) and nothing else changes."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import credit_context as cc
    import test_credit_context as tcc
    now = datetime(2026, 12, 11, 15, 30, tzinfo=timezone.utc)
    base = mw.build(_src(fixture_set()), now)
    sk = [x for x in base["context"].get("skipped", []) if x.get("kind") == "credit"]
    assert sk and not any(f.get("kind") == "credit" for f in base["context"]["facts"]), sk
    fx = fixture_set()
    fx[("TRAPP2-ANALYTICS", "data/derived/credit_context.json")] = cc.build(tcc._docs(tcc.shape))
    doc = mw.build(_src(fx), now)
    cf = [f for f in doc["context"]["facts"] if f.get("kind") == "credit"]
    assert len(cf) == 1 and cf[0]["text"].startswith("High-yield credit spreads") and "context, not a signal" in cf[0]["text"], cf
    assert [f["kind"] for f in doc["context"]["facts"] if f.get("kind") != "credit"] == [f["kind"] for f in base["context"]["facts"]]


def test_z250_no_negative_zero():
    """The 12-22 1020 ET wrap: '10-year 5.00% (-0 bp)' - a change that rounds to nothing reads 0, never -0."""
    assert mw.bp(-0.3) == "0 bp" and mw.bp(0.4) == "0 bp" and mw.bp(-0.6) == "-1 bp" and mw.bp(3) == "+3 bp" and mw.bp(None) == "n/a"
    assert mw.pct(-0.004) == "0.00%" and mw.pct(-0.006) == "-0.01%" and mw.pct(1.234) == "+1.23%" and mw.pct(-0.04, 1) == "0.0%"
    assert mw.signed(-0.0) == "0.00" and mw.signed(-0.049, 1) == "0.0" and mw.signed(2.5, 1) == "+2.5"

def test_z259_a_whole_book_missing_is_one_card():
    """#23 item 4: TRAPP2-3 dark - one error card 'Data Health: TRAPP2-3 - the whole book is missing - all 2 of its files', its
    two file rows folded into it (no health.data/master.json card), and the snapshot line names it."""
    now = datetime(2026, 12, 11, 15, 30, tzinfo=timezone.utc)
    fx = fixture_set()
    h = fx[("TRAPP2-ANALYTICS", "data/health.json")]
    h["booksDown"] = [{"repo": "TRAPP2-3", "files": 2, "since": "2026-12-11T14:49:00Z", "passes": 2, "why": "GitHub has disabled the repo",
                       "feedsBot": True}]
    h["checks"] = [{"name": "TRAPP2-3 - the whole book", "repo": "TRAPP2-3", "path": "*", "rule": "book", "status": "missing",
                    "files": 2, "passes": 2, "since": "2026-12-11T14:49:00Z", "why": "GitHub has disabled the repo", "feedsBot": True,
                    "note": "every file this loop reads from TRAPP2-3 answers 'not found' (2 of 2, and README.md)"},
                   {"name": "TRAPP2-3 quotes", "repo": "TRAPP2-3", "path": "data/master.json", "status": "missing", "book": "dark",
                    "http": 404, "feedsBot": True},
                   {"name": "TRAPP2-3 15-min tape", "repo": "TRAPP2-3", "path": "data/intraday/latest.json", "status": "missing",
                    "book": "dark", "http": 404}] + h["checks"]
    doc = mw.build(_src(fx), now)
    c = _ids(doc)
    b = c["health.book.TRAPP2-3"]
    assert b["sev"] == "error" and b["area"] == "Inputs", b
    assert b["title"] == "Data Health: TRAPP2-3 - the whole book is missing - all 2 of its files, 2 check(s) in a row", b["title"]
    assert b["detail"].startswith("every file this loop reads from TRAPP2-3") and b["values"]["why"] == "GitHub has disabled the repo"
    assert "health.data/master.json" not in c and "health.data/intraday/latest.json" not in c
    assert c["health.data/credit_index.json"]["sev"] == "stale"                   # the other rows unchanged
    snap = " ".join(doc["snapshot"])
    assert "WHOLE BOOK MISSING: TRAPP2-3 (2 files, 2 check(s))" in snap, snap
    assert doc["build"] >= "z259", doc["build"]


def test_z265_same_person_questions_in_review():
    """12-22: DGX listed its CEO twice ('J. E. Davis' / 'James E. Davis') - the question goes to Review, answered once."""
    q = {"id": "person:DGX:davis+davis-james", "ticker": "DGX", "why": "an initial", "both": ["CEO", "President"],
         "a": {"key": "davis", "name": "J. E. Davis", "roles": [{"title": "CEO", "status": "reported", "source": "Form 4", "asOf": "2026-11-20"}]},
         "b": {"key": "davis-james", "name": "James E. Davis", "roles": [{"title": "CEO", "status": "reported", "source": "10-Q", "asOf": "2026-08-14"}]}}
    q2 = dict(q, id="person:DGX:catherine-doherty+cathy-doherty", both=[], why="a nickname",
              a={"key": "catherine-doherty", "name": "Catherine T. Doherty", "roles": []}, b={"key": "cathy-doherty", "name": "Cathy Doherty", "roles": []})
    cards = mw.people_cards({"items": [q2, q, {"id": "wrap:x"}]})
    assert [c["id"] for c in cards] == [q["id"], q2["id"]]                                         # the two-CEO question first
    c = cards[0]
    assert c["kind"] == "person" and c["source"] == "SEC filings" and c["sev"] == "divergence" and c["type"] == "dataCheck"
    assert c["label"] == "DGX: one person or two? 'J. E. Davis' and 'James E. Davis'", c["label"]
    assert "'J. E. Davis' - CEO (Form 4, as of 2026-11-20)" in c["detail"] and "both as the current CEO, President" in c["detail"]
    assert cards[1]["sev"] == "watch" and "no role on file" in cards[1]["detail"]
    now = datetime(2026, 12, 23, 15, 30, tzinfo=timezone.utc)
    S = D("2026-12-23")
    feed = mw.review_feed([], {}, S, {q2["id"]: "2026-12-23T12:00:00Z", q2["id"] + "#different": "2026-12-23T12:00:00Z"}, now, people=cards)
    assert [x["id"] for x in feed["items"]] == [q["id"]] and feed["counts"]["reviewed"] == 1        # answered: not sent again
    fx = fixture_set()
    fx[("TRAPP2-ANALYTICS", "data/sec/same_person/open.json")] = {"items": [q]}
    doc = mw.build(_src(fx), datetime(2026, 12, 11, 15, 30, tzinfo=timezone.utc))
    assert q["id"] in [x["id"] for x in doc["_feed"]["items"]] and doc["build"] >= "z265"


def test_z268_symbol_registry_cards_in_review():
    """12-23: 74 lines in the books' tickers.txt were priced by no book (BK became BNY, ROKU was bought, LAZR is an ETF
    now) - one Review card per book, every line with why and the line to write."""
    line = lambda n, sym, st, sug, **k: dict({"line": n, "listed": sym, "symbol": sym, "status": st, "why": f"{sym} why", "suggest": sug,
                                              "source": "https://example.test", "checked": "2026-12-23"}, **k)
    reg = {"schema": "valuatio-symbols/v1", "asOf": "2026-12-23T23:10:00Z", "partial": [],
           "counts": {"flagged": 4, "byStatus": {"renamed": 1, "acquired": 1, "reassigned": 1, "unknown": 1}, "symbols": 70},
           "lists": {"TRAPP2-2": {"flagged": 2, "lines": [line(161, "BK", "renamed", "change the line to BNY"),
                                                          line(220, "ROKU", "acquired", "remove the line", checked=None, source=None)]},
                     "TRAPP2-3": {"flagged": 2, "lines": [line(139, "LAZR", "reassigned", "keep LAZR only if you mean the ETF"),
                                                          line(58, "CGBS", "unknown", "check the symbol", checked=None, source=None)]},
                     "TRAPP2-4": {"flagged": 0, "lines": []}, "TRAPP2-1": {"error": "tickers.txt not read this run"}}}
    cards = mw.symbol_cards(reg)
    assert [c["book"] for c in cards] == ["TRAPP2-2", "TRAPP2-3"]
    a, b = cards
    assert a["kind"] == "symbols" and a["source"] == "Symbol registry" and a["area"] == "Lists" and a["sev"] == "watch"
    assert a["label"] == "TRAPP2-2's tickers.txt: 2 lines to change - 1 renamed, 1 acquired", a["label"]
    assert "1 come from general knowledge and say 'not checked'" in a["detail"] and "nothing here changes it" in a["detail"]
    assert b["sev"] == "divergence" and "1 now another company, 1 no record" in b["label"] and "general knowledge" not in b["detail"]
    assert a["lines"][1] == {"line": 220, "listed": "ROKU", "symbol": "ROKU", "status": "acquired", "why": "ROKU why", "suggest": "remove the line"}
    assert a["id"].startswith("symbols:TRAPP2-2:") and mw.symbol_cards(reg)[0]["id"] == a["id"], "the same lines - the same id"
    reg2 = json.loads(json.dumps(reg))
    reg2["lists"]["TRAPP2-2"]["lines"][0]["suggest"] = "change the line to BNY (BNY is already in TRAPP2-4 - or remove the line)"
    assert mw.symbol_cards(reg2)[0]["id"] != a["id"], "a changed line raises a new card"
    assert mw.symbol_cards({"schema": "other"}) == [] and mw.symbol_cards(None) == []
    # z373: the card says whether a line can be taken out without losing that company's prices, and a list that is safe is not hidden by the cap
    assert mw.LINES_WAIT in a["detail"] and mw.LINES_SAFE not in a["detail"] and "keeps" not in a
    reg3 = json.loads(json.dumps(reg))
    reg3["lists"]["TRAPP2-2"]["keeps"] = True
    reg3["lists"]["TRAPP2-1"] = {"keeps": True, "lines": [line(7, "SPX", "form", "change the line to ^GSPC")]}
    lap, safe, wait = mw.symbol_cards(reg3)
    assert mw.LINES_LAPTOP in lap["detail"] and mw.LINES_SAFE in safe["detail"] and mw.LINES_WAIT in wait["detail"] and safe["id"] == a["id"]
    many = [{"id": f"person:{i}", "sev": "divergence", "kind": "person"} for i in range(mw.REVIEW_MAX)]
    seen = [x["id"] for x in mw.review_feed([], {}, D("2026-12-23"), {}, datetime(2026, 12, 23, 23, 30, tzinfo=timezone.utc), people=many, symbols=[lap, safe, wait])["items"]]
    assert seen[:2] == [lap["id"], safe["id"]] and wait["id"] not in seen and len(seen) == mw.REVIEW_MAX
    ck = mw.symbol_checks(reg)[0]
    assert ck["id"] == "lists.symbols" and ck["sev"] == "divergence" and ck["title"] == "4 tickers.txt lines to change (TRAPP2-2 2, TRAPP2-3 2)"
    assert mw.symbol_checks(None)[0]["title"].startswith("No symbol registry yet")
    assert mw.symbol_checks(dict(reg, counts={"flagged": 0, "symbols": 70}))[0]["sev"] == "ok"
    now = datetime(2026, 12, 23, 23, 30, tzinfo=timezone.utc)
    feed = mw.review_feed([], {}, D("2026-12-23"), {b["id"]: "2026-12-23T23:20:00Z"}, now, symbols=cards)
    assert [x["id"] for x in feed["items"]] == [a["id"]] and feed["counts"]["reviewed"] == 1
    fx = fixture_set()
    fx[("TRAPP2-ANALYTICS", "data/symbols/registry.json")] = reg
    doc = mw.build(_src(fx), datetime(2026, 12, 11, 15, 30, tzinfo=timezone.utc))
    assert a["id"] in [x["id"] for x in doc["_feed"]["items"]] and doc["build"] >= "z268"
    assert "lists.symbols" in _ids(doc)


def test_z375_companies_that_ended_are_in_the_recap():
    fx = fixture_set()
    reg = {"schema": "valuatio-symbols/v1", "asOf": "2026-12-11T23:10:00Z", "partial": [], "counts": {"flagged": 0, "symbols": 1}, "lists": {}, "held": ["HELD"],
           "symbols": {"OGN": {"size": 3.7e9, "events": [{"type": "acquired", "date": "2026-12-10", "name": "Organon & Co.", "by": "Sun Pharmaceutical Industries", "deal": {"cash": 14.0}}]}},
           "pending": [{"symbol": "HELD", "name": "Held Corp", "by": "Buyer Inc.", "cash": 40.0, "announced": "2026-12-10", "text": "Buyer Inc. agreed to buy Held Corp for $40 in cash a share"}], "leads": []}
    base = mw.build(_src(fx), datetime(2026, 12, 11, 21, 30, tzinfo=timezone.utc))
    fx[("TRAPP2-ANALYTICS", "data/symbols/registry.json")] = reg
    doc = mw.build(_src(fx), datetime(2026, 12, 11, 21, 30, tzinfo=timezone.utc))
    day = doc["periods"]["daily"]
    assert day["through"] == "2026-12-10", day["through"]
    got = [b for b in day["bullets"] if b.startswith(("Companies:", "Deals announced:"))]
    assert got == ["Companies: Organon (OGN) was bought by Sun Pharmaceutical Industries for $14.00 in cash a share on Dec 10",
                   "Deals announced: Buyer is buying Held (HELD) for $40.00 in cash a share"], got
    assert [b for b in day["bullets"] if b not in got] == base["periods"]["daily"]["bullets"], "no other line changes"
    assert "company:HELD:deal:2026-12-10" in [x["id"] for x in doc["_feed"]["items"]]
    assert "companies" not in base["periods"]["daily"]


# ------------------------------------------------------------------------------------------------ z317: the year ---
def _year_fx(last="2026-12-24", drop=(), derived=True):
    fx = {}
    for k, s in enumerate(mw.SYMS):
        if s in drop:
            continue
        fx[("TRAPP2-1", f"data/history/{s}.json")] = hist("2024-12-02", last, 100.0 + k, 0.0003 * (1 if k % 3 else -1))
    if derived:
        d = {x[0]: {"d": last, "px": 50.0, "r": {"ytd": 4.0 + i, "py": -1.0 - i}} for i, x in enumerate(mw.YEAR_EXTRA)}
        d["^N225"]["d"] = "2026-12-25" if last < "2027" else last                 # Tokyo trades on Christmas Day
        d["^GDAXI"]["d"] = "2026-12-23" if last < "2027" else last
        fx[("TRAPP2-ANALYTICS", "data/derived/market.json")] = {"tickers": d}
    return fx


def _year(S, fx, state="final"):
    mk = mw.Market(_src(fx), {"date": S}, D(S)).load()
    return mw.yearly(D(S), mk, _src(fx).get("TRAPP2-ANALYTICS", "data/derived/market.json"), state), mk


def test_z317_year_bases_and_the_final_close():
    assert mw.year_base(D("2026-12-24")) == D("2025-12-31") and mw.year_final(D("2026-12-24")) == D("2026-12-31")
    assert mw.year_base(D("2027-01-04")) == D("2026-12-31")                         # Jan 1, 2027 is a Friday holiday
    assert mw.year_final(D("2027-01-04")) == D("2027-12-31")                        # Jan 1, 2028 is a Saturday: Dec 31 trades
    assert mw.year_base(D("2023-01-03")) == D("2022-12-30")
    assert len(mw.year_sessions(D("2024-12-31"), D("2025-12-31"))) == 250          # Jan 9, 2025: closed for President Carter's funeral


def test_z317_the_year_to_date_on_a_closed_day():
    """Saturday Dec 26: the last session is Thursday the 24th (Christmas is a holiday)."""
    y, _ = _year("2026-12-24", _year_fx())
    r = mw.rows_by(y["markets"])
    spx = hist("2024-12-02", "2026-12-24", 100.0, -0.0003)
    c = {x["date"]: x["close"] for x in spx}
    want = (c["2026-12-24"] / c["2025-12-31"] - 1) * 100
    assert abs(r["^GSPC"]["chg"] - want) < 0.001 and "vs" not in r["^GSPC"]
    assert y["label"] == "2026 (to date)" and not y["complete"] and y["from"] == "2025-12-31" and y["through"] == "2026-12-24"
    assert y["finalClose"] == "2026-12-31" and y["sessionsLeft"] == 4                # Dec 28, 29, 30, 31
    assert abs(r["XLK"]["vs"] - round(r["XLK"]["chg"] - r["^GSPC"]["chg"], 2)) < 1e-9
    assert "vs" not in r["^VIX"] and "vs" not in r["^TNX"] and r["^TNX"]["chgBp"] is not None
    assert isinstance(r["^TNX"]["chgBp"], int) and any(f"({mw.bp(r['^TNX']['chgBp'])})" in b for b in y["bullets"]), y["bullets"]
    assert all(x.get("asOf") and x["country"] for x in y["markets"]) and r["^N225"]["asOf"] == "2026-12-25" and r["^GDAXI"]["asOf"] == "2026-12-23"
    assert {x["group"] for x in y["markets"]} == {"index", "sector", "vol", "rates", "bond", "fx", "commodity", "crypto", "world"}
    assert (r["^GSPC"]["country"], r["^N225"]["country"], r["GC=F"]["country"]) == ("US", "JP", "World")
    p = y["path"]
    assert p["sessions"] == p["expected"] == y["sessions"] == p["up"] + p["down"]
    assert "dividends" in y["note"] and y["headline"].startswith("2026 (to date): the S&P 500 ")


def test_z317_path_from_daily_closes():
    c = {"2025-12-31": 100, "2026-01-02": 110, "2026-01-05": 99, "2026-01-06": 108.9}
    p = mw.year_path(c, D("2025-12-31"), D("2026-01-07"), 120.0)
    assert (p["sessions"], p["up"], p["down"]) == (4, 3, 1) and p["worst"] == {"date": "2026-01-05", "chg": -10.0}
    assert p["maxDrawdown"] == {"pct": -10.0, "from": "2026-01-02", "to": "2026-01-05"} and p["high"] == {"date": "2026-01-07", "level": 120.0}
    assert mw.year_path({}, D("2025-12-31"), D("2026-01-07")) is None


def test_z317_the_years_last_close_and_the_new_year():
    y, _ = _year("2026-12-31", _year_fx("2026-12-31"), state="provisional")          # Dec 31, 2 PM: not final yet
    assert not y["complete"] and y["label"] == "2026 (to date)" and y["sessionsLeft"] == 0
    y, _ = _year("2026-12-31", _year_fx("2026-12-31"))
    assert y["complete"] and y["label"] == "2026" and y["headline"].startswith("2026: the S&P 500")
    # Monday Jan 4: the new year starts from the Dec 31 close, 2026 moves to 'last year' with its final numbers
    fx = _year_fx("2027-01-04")
    n, mk = _year("2027-01-04", fx)
    assert n["label"] == "2027 (to date)" and n["from"] == "2026-12-31" and n["sessions"] == 1
    last = mw.yearly(mw.year_base(D("2027-01-04")), mk, fx[("TRAPP2-ANALYTICS", "data/derived/market.json")])
    assert last["complete"] and last["label"] == "2026" and last["through"] == "2026-12-31"
    a, b = mw.rows_by(last["markets"]), mw.rows_by(y["markets"])
    assert all(abs(a[s]["chg"] - b[s]["chg"]) < 1e-9 for s in mw.SYMS)
    assert a["^FTSE"]["chg"] == -7.0 and a["^FTSE"]["asOf"] == "2026-12-31"          # market.json's full-year return
    # New Year's weekend: market.json's coins are already in 2027, the wrap still shows 2026
    fx = _year_fx("2026-12-31")
    fx[("TRAPP2-ANALYTICS", "data/derived/market.json")]["tickers"]["ETH-USD"]["d"] = "2027-01-02"
    e = mw.rows_by(_year("2026-12-31", fx)[0]["markets"])["ETH-USD"]
    assert e["chg"] == -4.0


def test_z317_a_missing_source_reads_as_missing():
    y, _ = _year("2026-12-24", _year_fx(drop=("XLE", "GC=F"), derived=False))
    r = mw.rows_by(y["markets"])
    assert r["XLE"]["chg"] is None and r["XLE"]["missing"] and "vs" not in r["XLE"] and r["XLE"]["asOf"] is None
    assert r["^FTSE"]["chg"] is None and "no 2026 return" in r["^FTSE"]["missing"]
    assert r["XLK"]["chg"] is not None and not any(b.startswith("World") for b in y["bullets"])
    y, _ = _year("2026-12-24", _year_fx(drop=("^GSPC",)))                            # no S&P 500: no 'vs' anywhere, said plainly
    assert "n/a" in y["headline"] and y["path"] is None and not any("vs" in x for x in y["markets"])


def test_z317_the_wrap_carries_both_years():
    fx = fixture_set()
    fx.update(_year_fx("2026-12-10"))
    doc = mw.build(mw.Sources(fixtures=fx), now=datetime(2026, 12, 11, 0, 30, tzinfo=timezone.utc))
    p = doc["periods"]
    assert p["yearly"]["year"] == 2026 and p["prevYear"]["year"] == 2025 and p["prevYear"]["complete"]
    assert set(p) == {"daily", "weekly", "monthly", "prevWeek", "prevMonth", "yearly", "prevYear"}
    keep, mw.yearly = mw.yearly, lambda *a: 1 / 0                                    # a broken year never stops the wrap
    try:
        assert "yearly" not in mw.build(mw.Sources(fixtures=fx), now=datetime(2026, 12, 11, 0, 30, tzinfo=timezone.utc))["periods"]
    finally:
        mw.yearly = keep


def test_z273_a_pass_the_fallback_carried_is_a_watch_card():
    """#23 adapters: Data Health's 'TRAPP2-2 quote sources' row is fresh (ok) but flagged watch - Alpaca served none of the
    US names it could and Yahoo carried the pass. One watch card per book; a stale row is not also a watch card."""
    now = datetime(2026, 12, 11, 15, 30, tzinfo=timezone.utc)
    fx = fixture_set()
    h = fx[("TRAPP2-ANALYTICS", "data/health.json")]
    h["checks"] = [{"name": "TRAPP2-2 quote sources", "repo": "TRAPP2-2", "path": "data/intraday/feeds.json", "status": "ok",
                    "rule": "intraday", "watch": True,
                    "watchWhy": "quotes: alpaca served none of the 412 names it could - yahoo carried the pass (RuntimeError: HTTP 503)",
                    "note": "quotes: alpaca 0 · yahoo 458"},
                   {"name": "TRAPP2-3 quote sources", "repo": "TRAPP2-3", "path": "data/intraday/feeds.json", "status": "stale",
                    "rule": "intraday", "watch": True, "watchWhy": "old"}] + h["checks"]
    doc = mw.build(_src(fx), now)
    c = _ids(doc)
    w = c["health.feeds.TRAPP2-2"]
    assert w["sev"] == "watch" and w["area"] == "Inputs", w
    assert w["title"] == "Data Health: TRAPP2-2 quote sources - the fallback carried the last pass", w["title"]
    assert "HTTP 503" in w["detail"] and "feeds.json" in w["fix"]
    assert "health.feeds.TRAPP2-3" not in c
    assert doc["build"] >= "z273", doc["build"]


def test_z276_is_this_holder_management_in_review():
    """#20 part 2: TSLA's Elon R. Musk (13G, 18.1 % of the shares) can't be matched to an officer / director on file - Review asks;
    the biggest stake first; an answered one isn't sent again."""
    q = {"id": "holder:TSLA:elon-musk", "ticker": "TSLA", "name": "Elon R. Musk", "key": "elon-musk", "pct": 18.147,
         "date": "2026-06-16", "kind": "13G", "acc": "0001104659-26-000001"}
    q2 = dict(q, id="holder:DELL:dell-michael", ticker="DELL", name="Michael S. Dell", pct=42.608, kind="13D", date="2025-12-31")
    cards = mw.holder_cards({"items": [q, q2, {"id": "person:x"}, {"id": "holder:NONAME:x"}]})
    assert [c["id"] for c in cards] == [q2["id"], q["id"]], cards
    c = cards[1]
    assert c["kind"] == "holder" and c["source"] == "SEC filings" and c["area"] == "Leadership" and c["sev"] == "watch"
    assert c["label"] == "Does Elon R. Musk have a role at TSLA, and what is it? (13G 2026-06-16, 18.1% of the shares)", c["label"]
    assert "With a role now" in c["detail"] and "No role, or only a former one: never counted" in c["detail"]
    now = datetime(2026, 12, 23, 15, 30, tzinfo=timezone.utc)
    feed = mw.review_feed([], {}, D("2026-12-23"), {q["id"]: "2026-12-23T19:30:00Z", q["id"] + "#yes": "2026-12-23T19:30:00Z"},
                          now, holders=cards)
    assert [x["id"] for x in feed["items"]] == [q2["id"]] and feed["counts"]["reviewed"] == 1, feed["counts"]
    fx = fixture_set()
    fx[("TRAPP2-ANALYTICS", "data/sec/holders/open.json")] = {"items": [q]}
    doc = mw.build(_src(fx), datetime(2026, 12, 11, 15, 30, tzinfo=timezone.utc))
    assert q["id"] in [x["id"] for x in doc["_feed"]["items"]] and doc["build"] >= "z276"


def test_z370_the_holder_card_reads_the_filing_and_never_over_100():
    """TV's card said 15,099.6 % of the shares: the filing's own 22.3 % reaches the card with what helps to answer; a % over
    100 from an older file reads 'stake not known'."""
    q = {"id": "holder:TV:azcarraga-emilio-fernando-jean", "ticker": "TV", "name": "Emilio Fernando Azcarraga Jean", "key": "azcarraga-emilio-fernando-jean",
         "pct": 22.3, "date": "2026-06-03", "kind": "13D", "acc": "0001999371-26-012228", "basis": "filing", "filed": 22.3, "shares": 79015058897,
         "count": 523291118, "cls": "Series A Shares", "counted": 0.0, "cik": 912892,
         "officers": [["A B", "CEO", "Form 4", "2026-11-23"]], "others": [["Eduardo Tricio Haro", 9.4, "13D", "2026-06-03"]]}
    old = {k: v for k, v in dict(q, id="holder:TV:old", pct=15099.638).items() if k in ("id", "ticker", "name", "key", "pct", "date", "kind", "acc")}
    c, o = mw.holder_cards({"items": [old, q]})
    assert c["label"] == "Does Emilio Fernando Azcarraga Jean have a role at TV, and what is it? (13D 2026-06-03, 22.3%, by the filing)", c["label"]
    assert c["kind"] == "holder" and c["form"] == "13D" and c["pct"] == 22.3 and "Yes or No is enough when the role isn't known" in c["detail"]
    assert {k: c[k] for k in mw.HOLDER_KEEP if k in c} == {k: q[k] for k in mw.HOLDER_KEEP if k in q}, c
    assert o["pct"] is None and o["label"].endswith("(13D 2026-06-03, stake not known)") and "15099" not in json.dumps(o), o


def test_z397_the_question_asks_for_the_role():
    """Collin 12-30: 'I would rather this ask if he has a role in the company and what is it? ... "Management" seems to not include a chairman
    or exec role.' The card asks that; its id, its order and what an answer does are as before."""
    q = {"id": "holder:USBC:gregory-kidd-robert", "ticker": "USBC", "name": "Robert Gregory Kidd", "key": "gregory-kidd-robert", "pct": 92.18, "date": "2025-09-19", "kind": "13D"}
    c, = mw.holder_cards({"items": [q]})
    assert c["id"] == q["id"] and c["label"] == "Does Robert Gregory Kidd have a role at USBC, and what is it? (13D 2025-09-19, 92.2% of the shares)", c["label"]
    assert "management?" not in json.dumps(c) and "chairman, director or any officer" in c["detail"] and "management" not in c["detail"].replace("management score", ""), c["detail"]
    feed = mw.review_feed([], {}, D("2026-12-30"), {q["id"]: "2026-12-30T19:30:00Z", q["id"] + "#yes": "2026-12-30T19:30:00Z"}, datetime(2026, 12, 30, 21, 30, tzinfo=timezone.utc), holders=[c])
    assert not feed["items"] and feed["counts"]["reviewed"] == 1, "answered under the old question: not asked again"


# z370: the runner is the last thing in the file - the z273 and z276 tests stood below it and never ran in the workflow
def test_z392_errors_first_and_no_card_dropped():
    """12-30: 394 leadership questions filled Review's 400 places, so none of the 47 Financials errors was there while the
    report said 'in Review'. Now the errors lead and every other card is in the second file."""
    now, S = datetime(2026, 12, 30, 21, 30, tzinfo=timezone.utc), D("2026-12-30")
    ppl = [{"id": f"person:P{i}:a+b", "kind": "person", "sev": "divergence" if i < 60 else "watch", "ticker": f"P{i}"} for i in range(150)]
    hold = [{"id": f"holder:H{i}:x", "kind": "holder", "sev": "watch", "ticker": f"H{i}", "name": "A Person"} for i in range(365)]
    news = [{"id": f"newticker:N{i}", "kind": "newticker", "sev": "watch", "ticker": f"N{i}"} for i in range(100)]
    fin = lambda i, sev, kind="missing": {"id": f"fin:F{i}:{kind}:x", "area": "Financials", "kind": kind, "sev": sev, "ticker": f"F{i}", "mcap": 1e9 - i}   # noqa: E731
    items = [fin(i, "watch", "disagree") for i in range(500)] + [fin(900 + i, "error") for i in range(47)] + [fin(990, "stale", "stale")]
    led = [{"id": "ledger:a:b", "kind": "ledger", "sev": "watch", "ticker": "PFE"}]
    held = {"fin": [{"t": "RY"}]}
    feed = mw.review_feed([mw.chk("health.x", "error", "Inputs", "X is missing")], {"items": items}, S, {}, now, ledger=led, people=ppl, holders=hold, news=news, held=held)
    first, rest = feed["items"], feed["_rest"]["items"]
    assert first[0]["id"] == "wrap:health.x:2026-12-30" and [x["sev"] for x in first[:49]] == ["error"] * 48 + ["stale"] and first[49]["id"] == "ledger:a:b"
    assert [x["kind"] for x in first[50:50 + mw.FIN_FIRST]] == ["disagree"] * mw.FIN_FIRST and first[50 + mw.FIN_FIRST]["kind"] == "person"
    assert len(first) == mw.REVIEW_MAX + 100 and [x["kind"] for x in first[-100:]] == ["newticker"] * 100
    ids = [x["id"] for x in first + rest]
    every = 1 + len(items) + len(led) + len(ppl) + len(hold) + len(news)
    assert len(ids) == len(set(ids)) == every == feed["counts"]["total"] == feed["counts"]["open"] + feed["counts"]["rest"], (len(ids), every, feed["counts"])
    assert sum(feed["counts"]["byKind"].values()) == every and feed["_rest"]["held"] == held and feed["counts"]["byKind"]["holder"] == 365
    # what is answered leaves both files
    gone = {rest[0]["id"]: "2026-12-30T21:00:00Z", first[1]["id"]: "2026-12-30T21:00:00Z"}
    again = mw.review_feed([], {"items": items}, S, gone, now, people=ppl, holders=hold)
    assert not set(gone) & {x["id"] for x in again["items"] + again["_rest"]["items"]}


def test_z392_every_company_is_named_and_a_card_says_what_it_needs():
    xs = [{"ticker": f"T{i}"} for i in range(40)] + [{"ticker": "T0"}]
    assert mw._tickers(xs) == ", ".join(f"T{i}" for i in range(40))
    au = _audit()
    au["items"] += [{"id": f"fin:Q{i}:missing:x", "area": "Financials", "kind": "missing", "sev": "error", "ticker": f"Q{i}", "mcap": 1,
                     "fields": [{"stmt": "income", "period": "2025-12-31", "field": "revenue", "label": "revenue"}]} for i in range(30)]
    au["counts"]["items"] = len(au["items"]) + 7
    c = {x["id"]: x for x in mw.fin_checks(au, au["items"], {}, datetime(2026, 12, 11, 15, 30, tzinfo=timezone.utc))}
    assert all(f"Q{i}" in c["fin.missing"]["title"].split(": ")[1].split(", ") for i in range(30)) and "more" not in c["fin.missing"]["title"]
    assert "7 are only counted" in c["fin.missing"]["detail"]
    files = {"data/sec/ROST.json": {"periodic": {"form": "10-Q", "period": "2026-10-31", "filed": "2026-12-07", "url": "https://www.sec.gov/Archives/x.htm", "facts": {}}},
             "data/fin/ROST.json": {"incomeQuarterly": [{"date": "2026-08-01", "netIncome": 851299000}, {"date": "2026-05-02", "netIncome": 1}, {"date": "2026-10-31", "revenue": 5}]},
             "data/fin/BAM.json": {"balanceQuarterly": [{"date": "2026-09-30", "totalAssets": 27409, "totalLiabilities": 12680, "_src": {"totalAssets": "Assets"}}]},
             "data/sec/BAM.json": {"periodic": {"form": "10-Q", "period": "2026-06-30", "url": "https://www.sec.gov/old.htm"}}}
    names = mw.company_names({"nodes": {"ROST": {"name": "Ross Stores, Inc."}, "BAM": {}, "SKHY": {"name": "SK hynix Inc."}}})
    a, b, n, h = mw.enrich([
        {"id": "a", "area": "Financials", "kind": "missing", "ticker": "ROST", "fields": [{"stmt": "incomeQuarterly", "period": "2026-10-31", "field": "netIncome"},
                                                                                         {"stmt": "incomeQuarterly", "period": "2026-10-31", "field": "revenue"}]},
        {"id": "b", "area": "Financials", "kind": "identity", "ticker": "BAM", "period": "2026-09-30"},
        {"id": "n", "kind": "newticker", "ticker": "SKHY", "name": "SK hynix Inc."}, {"id": "h", "kind": "holder", "ticker": "ROST", "name": "A Person"}],
        lambda p: files.get(p), names)
    assert a["co"] == "Ross Stores, Inc." and a["filing"]["url"].endswith("x.htm") and "facts" not in a["filing"]
    assert a["fields"][0]["last"] == ["2026-08-01", 851299000] and "last" not in a["fields"][1], a["fields"]      # never its own period, never one it hasn't
    assert "filing" not in b and b["parts"] == [["Total assets", 27409, "Assets"], ["Total liabilities", 12680, "SEC filing"]] and "co" not in b
    assert "co" not in n and h["co"] == "Ross Stores, Inc." and h["name"] == "A Person"
    broken = mw.enrich([{"id": "x", "area": "Financials", "kind": "missing", "ticker": "ROST", "fields": [None]}], lambda p: files.get(p), names)
    assert broken[0]["id"] == "x"                                                      # a card without the extras is still a card


def test_z392_what_is_held_back_says_why():
    au = {"counts": {"items": 5}, "items": [{}, {}], "tickers": {
        "RY": {"m": ["netIncome"], "w": "sec", "s": "gaps"}, "HOV": {"m": ["cashAndCashEquivalents"], "w": "books", "s": "gaps"},
        "NEW": {"m": ["revenue"], "p": 1, "s": "gaps"}, "ALT": {"m": [], "na": ["costOfRevenue"], "s": "ok"}, "SAJ": {"s": "debt"}, "OK": {"m": [], "s": "ok"}}}
    doc = {"items": {f"S{i}": {"state": "ask", "stories": [1], "n": 10 - i, "named": 1, "name": f"Co {i}"} for i in range(5)} | {"NO": {"state": "no", "stories": [1], "n": 99}}}
    h = mw.held_back(au, doc, {"RY": "Royal Bank of Canada"}, shown_news=3)
    assert [(x["t"], x["n"], x["fields"]) for x in h["fin"]] == [("HOV", "HOV", ["cash & equivalents"]), ("NEW", "NEW", ["revenue"]), ("RY", "Royal Bank of Canada", ["net income"])]
    assert "isn't due yet" in h["fin"][2]["why"] and "Yahoo doesn't yet" in h["fin"][0]["why"] and "next SEC run builds them" in h["fin"][1]["why"]
    assert h["notPresented"] == [{"t": "ALT", "n": "ALT", "fields": ["cost of revenue"]}] and h["listedDebt"] == [["SAJ", "SAJ"]] and h["auditCut"] == 3
    assert [x[0] for x in h["news"]] == ["S3", "S4"], h["news"]
    au["held"] = [{"ticker": "RY", "name": "Royal Bank", "wait": "sec", "fields": [{"stmt": "incomeQuarterly", "period": "2026-10-31", "field": "netIncome", "label": "net income"}]}]
    assert mw.held_back(au, None, {})["fin"] == [{"t": "RY", "n": "Royal Bank", "why": mw.WAIT_WHY["sec"], "fields": ["net income, quarter ending 2026-10-31"]}]
    assert mw.held_back(None, None, {}) == {"fin": [], "notPresented": [], "listedDebt": [], "news": []}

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
