#!/usr/bin/env python3
"""z411 - a fix he made in Review, as the news job applies it: the main ticker of "All correct" is the one the story had, a general
story stays general and keeps its other tickers. The same cases as TRAPP2-Frontend tests/run.js "Z411 the main ticker". No network."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
import fetch_news as fn  # noqa: E402

CASES = [                                                    # (what it is, the fix, main, every ticker)
    ("general news confirmed before z411", {"verdict": "confirmed", "tickers": ["IBM", "MSFT"], "originalTicker": None}, "", ["IBM", "MSFT"]),
    ("a matched story confirmed", {"verdict": "confirmed", "tickers": ["AAPL", "META"], "originalTicker": "AAPL"}, "AAPL", ["AAPL", "META"]),
    ("the main ticker is not the first in its list", {"verdict": "confirmed", "tickers": ["META", "ORCL"], "originalTicker": "ORCL"}, "ORCL", ["ORCL", "META"]),
    ("the card's own main ticker wins", {"verdict": "confirmed", "tickers": ["TSM", "NVDA"], "originalTicker": None, "main": "TSM"}, "TSM", ["TSM", "NVDA"]),
    ("a fix", {"verdict": "fixed", "tickers": ["tsm", "nvda"], "originalTicker": "INTC"}, "TSM", ["TSM", "NVDA"]),
    ("general news with the sector funds he added", {"verdict": "noticker", "tickers": ["XLK", "XLV", "XLI"], "originalTicker": None}, "", ["XLK", "XLV", "XLI"]),
    ("general news, nothing filled in", {"verdict": "noticker", "tickers": []}, "", []),
    ("an old record without originalTicker", {"verdict": "confirmed", "tickers": ["KO"]}, "KO", ["KO"]),
]


def test_rule():
    for what, f, main, every in CASES:
        assert fn.fix_tickers(f) == (main, every), (what, fn.fix_tickers(f))


def test_applied():
    fixes = {f"https://x/{i}": f for i, (_, f, _, _) in enumerate(CASES)}
    fixes["https://x/bad"] = {"verdict": "bad", "tickers": []}
    fixes["https://x/0"]["impact"] = "low"

    class R:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return json.dumps({"articleFixes": fixes}).encode()
    old, oldreq = fn.urllib.request.urlopen, fn.private_read.request
    fn.urllib.request.urlopen, fn.private_read.request = (lambda *a, **k: R()), (lambda u, **k: u)
    try:
        items = [{"url": u, "ticker": "ZZZ", "tickers": ["ZZZ"], "headline": "h", "_tickerConfident": False} for u in fixes] + [{"url": "https://x/other", "ticker": "", "tickers": ["A"], "headline": "h"}]
        out, st = fn.apply_xtrapp_fixes(items)
    finally:
        fn.urllib.request.urlopen, fn.private_read.request = old, oldreq
    by = {a["url"]: a for a in out}
    assert "https://x/bad" not in by and st["dropped"] == 1 and by["https://x/other"] == {"url": "https://x/other", "ticker": "", "tickers": ["A"], "headline": "h"}
    for i, (what, _, main, every) in enumerate(CASES):
        a = by[f"https://x/{i}"]
        assert (a["ticker"], a["tickers"], bool(a.get("_noTicker")), a["_tickerConfident"]) == (main, every, not main, bool(main)), (what, a)
    assert by["https://x/0"]["impact"] == "low" and st["retagged"] == 5 and st["untagged"] == 3, st


if __name__ == "__main__":
    n = 0
    for k, f in sorted(globals().items()):
        if k.startswith("test_") and callable(f):
            f(); n += 1; print("ok", k)
    print(f"{n} passed")
