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
    sizes = {"SPY": 503, "DIA": 30, "MDY": 400, "SLY": 120}          # SLY comes back short this run
    calls = []

    def ssga(etf):
        calls.append(etf)
        return [{"ticker": f"{etf}{i}", "name": f"Co {i}", "sector": "Industrials" if i % 2 else None, "weight": 0.001} for i in range(sizes[etf])]
    fim.from_ssga = ssga
    fim.from_wiki = lambda etf: [] if etf != "SPY" else [{"ticker": "SPY1", "sector": "Technology"}]
    with tempfile.TemporaryDirectory() as d:
        fim.OUT = Path(d)
        prev = {"indices": {"SLY": {"name": "S&P SmallCap 600", "members": [{"ticker": "OLD1"}] * 600}}}
        (Path(d) / "universe.json").write_text(json.dumps(prev))
        fim.main()
        u = json.loads((Path(d) / "universe.json").read_text())
        ix = u["indices"]
    check(set(calls) >= {"SPY", "DIA", "MDY", "SLY"}, f"State Street asked for MDY and SLY too ({calls})")
    check(ix["MDY"]["name"] == "S&P MidCap 400" and len(ix["MDY"]["members"]) == 400 and ix["MDY"]["source"] == "State Street daily holdings", "MDY: 400 members")
    check(len(ix["SLY"]["members"]) == 600 and ix["SLY"]["members"][0]["ticker"] == "OLD1", "SLY read short (120 < 500): the previous list is kept")
    check("QQQ" not in ix, "QQQ: Wikipedia gave nothing - no list made up")
    print("ALL PASS" if not FAILS else f"{len(FAILS)} FAILED")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
