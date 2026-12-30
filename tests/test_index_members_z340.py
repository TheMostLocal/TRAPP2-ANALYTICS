#!/usr/bin/env python3
"""TRAPP2-ANALYTICS / tests/test_index_members_z340.py - z340: fetch_index_members.py takes the S&P MidCap 400 (MDY) and
SmallCap 600 (SLY) from State Street like SPY / DIA; a short read keeps the previous list. Offline (stand-in fetchers).
    python3 tests/test_index_members_z340.py"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import fetch_index_members as fim                                                # noqa: E402

FAILS = []


def check(cond, label):
    print(("  ok   " if cond else "  FAIL ") + label)
    if not cond:
        FAILS.append(label)


def main():
    sizes = {"SPY": 503, "DIA": 30, "MDY": 400, "SLY": 120, "SPSM": 90}          # SLY (and SPSM, asked next) come back short this run
    calls = []

    def ssga(etf):
        calls.append(etf)
        return [{"ticker": f"{etf}{i}", "name": f"Co {i}", "sector": "Industrials" if i % 2 else None, "weight": 0.001} for i in range(sizes[etf])]
    fim.from_ssga = ssga
    fim.from_wiki = lambda etf: [] if etf != "SPY" else [{"ticker": "SPY1", "sector": "Technology"}]
    with tempfile.TemporaryDirectory() as d:
        fim.OUT, fim.FUNDS = Path(d), Path(d) / "funds"
        prev = {"indices": {"SLY": {"name": "S&P SmallCap 600", "members": [{"ticker": "OLD1"}] * 600}}}
        (Path(d) / "universe.json").write_text(json.dumps(prev))
        fim.main([])
        u = json.loads((Path(d) / "universe.json").read_text())
        ix = u["indices"]
    check(set(calls) >= {"SPY", "DIA", "MDY", "SLY"}, f"State Street asked for MDY and SLY too ({calls})")
    check(ix["MDY"]["name"] == "S&P MidCap 400" and len(ix["MDY"]["members"]) == 400 and ix["MDY"]["source"] == "State Street daily holdings", "MDY: 400 members")
    check(len(ix["SLY"]["members"]) == 600 and ix["SLY"]["members"][0]["ticker"] == "OLD1", "SLY read short (120 < 500): the previous list is kept")
    check("QQQ" not in ix, "QQQ: Wikipedia gave nothing - no list made up")
    check("SPSM" in calls and "SPMD" not in calls, "SLY short: State Street's other S&P 600 fund is asked; MDY was read, so SPMD isn't")
    z348()
    print("ALL PASS" if not FAILS else f"{len(FAILS)} FAILED")
    return 1 if FAILS else 0


def z348():
    """The Nasdaq-100 from its fund's SEC filing, and when the members are read again."""
    row = lambda t, n, c, w, cat="EC": [t, n, c, w, 1, 1, "NS", cat, "US", None, "CORP", "USD"]      # noqa: E731
    rows = [row(f"T{i}", f"Tee {i} Inc.", f"C{i:08d}", 0.9) for i in range(95)]
    rows += [row(None, "Alphabet Inc.", "02079K305", 3.06), row(None, "Alphabet Inc.", "02079K107", 2.86), row(None, "Honeywell Aerospace Inc.", "43849R105", 0.2),
             row(None, "Nobody Corp.", "ZZZZZZZZZ", 0.1), row(None, "Cash fund", "1", 0.5, "STIV")]
    spy = [{"ticker": f"SPY{i}", "name": f"Co {i}", "sector": "Industrials", "weight": 0.001} for i in range(502)] + [
        {"ticker": "HONA", "name": "HONEYWELL AEROSPACE INC", "sector": "Industrials", "weight": 0.001}]
    fim.from_ssga = lambda etf: spy if etf == "SPY" else [{"ticker": f"{etf}{i}", "name": "x", "sector": None, "weight": .001} for i in range({"DIA": 30}.get(etf, 610))]
    fim.from_wiki = lambda etf: []
    with tempfile.TemporaryDirectory() as d:
        fim.OUT, fim.FUNDS = Path(d), Path(d) / "funds"
        fim.FUNDS.mkdir()
        (fim.FUNDS / "QQQ.json").write_text(json.dumps({"ticker": "QQQ", "name": "Invesco QQQ Trust, Series 1", "period": "2026-09-30", "filed": "2026-11-30", "rows": rows}))
        fim.main([])
        u = json.loads((Path(d) / "universe.json").read_text())
    q = u["indices"]["QQQ"]
    by = {m["ticker"]: m for m in q["members"]}
    check(len(by) == 98 and {"GOOGL", "GOOG", "HONA"} <= set(by) and q["asOf"] == "2026-09-30" and "SEC N-PORT, filed 2026-11-30" in q["source"], f"QQQ from the filing ({len(by)}, {q['source']})")
    check(by["GOOGL"]["weight"] == 0.0306 and by["HONA"]["sector"] == "Industrials", "weights as filed; the S&P 500 list's sector")
    from datetime import datetime, timezone
    mon9, tue9, mon21 = (datetime(2026, 12, 28, 14, tzinfo=timezone.utc), datetime(2026, 12, 29, 14, tzinfo=timezone.utc), datetime(2026, 12, 29, 2, tzinfo=timezone.utc))
    check(fim.due(u, mon9) and fim.due(u, tue9) is None and fim.due(u, mon21) is None, "Monday 0900 ET: read again; Tuesday, and Monday 2100 ET: kept")
    gone = {"indices": {k: v for k, v in u["indices"].items() if k != "MDY"}}
    check("MDY" in (fim.due(gone, tue9) or ""), "an index without a list is read on any run, not next Monday")


if __name__ == "__main__":
    sys.exit(main())
