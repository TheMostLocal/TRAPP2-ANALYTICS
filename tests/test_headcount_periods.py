#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_headcount_periods.py
#
#  z331 (Opus) - the biggest cuts and hires carry their own period: the latest count's date and the date of the count
#  about a year before it (Collin 12-29 0841 ET: 'not specifying the timeline').  python tests/test_headcount_periods.py
# ============================================================
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
import fetch_headcount as fh      # noqa: E402


class Periods(unittest.TestCase):
    def test_rows_name_their_two_dates(self):
        t = date.today()
        a, b = (t - timedelta(days=400)).isoformat(), (t - timedelta(days=35)).isoformat()
        docs = {}
        for i, (tk, before, now) in enumerate([("AAA", 10000, 8000), ("BBB", 5000, 6000), ("CCC", 2000, 2000)]):
            pts = [{"date": a, "employees": before}, {"date": b, "employees": now}]
            docs[tk] = {"points": pts, "metrics": {"latest": pts[-1], "yoyPct": round((now / before - 1) * 100, 2)}}
        s = fh.breadth(docs, {"AAA": {"sector": "Tech"}, "BBB": {"sector": "Tech"}, "CCC": {"sector": "Tech"}})
        cut = s["cutting"][0]
        self.assertEqual((cut["ticker"], cut["before"], cut["employees"], cut["asOf"], cut["from"]), ("AAA", 10000, 8000, b, a))
        self.assertEqual(s["growing"][0]["ticker"], "BBB")
        self.assertEqual(s["growing"][0]["from"], a)


if __name__ == "__main__":
    unittest.main()
