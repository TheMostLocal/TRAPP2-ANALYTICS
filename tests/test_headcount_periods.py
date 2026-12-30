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

    def test_revenue_of_the_counts_own_period(self):
        """z359 (SR-225): the books' statements and the filings as they stood on 2026-12-30, in billions."""
        rows = lambda *p: [{"date": a, "revenue": b} for a, b in p]      # noqa: E731
        at = date.fromisoformat
        aapl = {"incomeQuarterly": rows(("2026-09-30", 114.477), ("2026-06-30", 109.417), ("2026-03-31", 111.184), ("2025-12-31", 143.756), ("2025-09-30", 102.466)),
                "income": rows(("2026-09-30", 478.834), ("2025-09-30", 416.161), ("2024-09-30", 391.035))}
        self.assertEqual(fh.ttm_revenue(aapl, at("2026-09-26")), 478.834)                                  # the year ends four days after the count
        self.assertAlmostEqual(fh.ttm_revenue({"incomeQuarterly": aapl["incomeQuarterly"]}, at("2026-09-26")), 478.834, 3)      # its four quarters
        self.assertEqual(fh.ttm_revenue(aapl, at("2025-09-27")), 416.161)
        # a count between two reports: the four quarters before it, as before
        self.assertAlmostEqual(fh.ttm_revenue(aapl, at("2026-08-20")), 102.466 + 143.756 + 111.184 + 109.417, 3)
        # Disney: the book has no September quarter yet, the 10-K does; without it, the four quarters to June
        dis = {"incomeQuarterly": rows(("2026-09-30", None), ("2026-06-30", 25.248), ("2026-03-31", 25.168), ("2025-12-31", 25.981), ("2025-09-30", 22.464)),
               "income": rows(("2026-09-30", None), ("2025-09-30", 94.425))}
        rec = {"end": "2026-10-03", "t": {"rev": 102.344}, "use": {"rev": "sec"}, "y": {"rev": [102.344, 0.0, "agree"]}}
        self.assertEqual(fh.ttm_revenue(dis, at("2026-09-30"), fh.filed_revenue(rec)), 102.344)
        self.assertAlmostEqual(fh.ttm_revenue(dis, at("2026-09-30")), 98.861, 3)
        self.assertIsNone(fh.ttm_revenue({}, at("2026-09-30")))
        self.assertIsNone(fh.ttm_revenue(None, at("2026-09-30")))

    def test_the_filings_revenue_only_when_it_is_the_same_thing(self):
        rec = {"end": "2026-09-30", "t": {"rev": 1.56}, "use": {"rev": "sec"}, "y": {"rev": [1.56, 0.0, "agree"]}}
        self.assertEqual(fh.filed_revenue(rec), ("2026-09-30", 1.56))
        self.assertIsNone(fh.filed_revenue(dict(rec, use={"rev": None}, y={"rev": [2.27, -0.31, "check"]})))      # NJR: another line than Yahoo's
        self.assertIsNone(fh.filed_revenue(rec, "CNY"))                                                         # a yuan series takes no dollar figure
        self.assertIsNone(fh.filed_revenue(dict(rec, q=["stale"])))
        self.assertIsNone(fh.filed_revenue(None))

    def test_the_rows_metrics_use_it(self):
        fin = {"currency": "USD", "income": [{"date": "2026-09-30", "revenue": 478.834e9}, {"date": "2025-09-30", "revenue": 416.161e9}]}
        m = fh.metrics([{"date": "2025-09-27", "employees": 166000}, {"date": "2026-09-26", "employees": 167000}], fin, {})
        a, b = m["revenuePerEmployee"]
        self.assertEqual((a["revenue"], b["revenue"]), (416161000000, 478834000000))
        self.assertAlmostEqual((b["rpe"] / a["rpe"] - 1) * 100, 14.4, 1)

    def left(self, *pts):
        """Counts as (year, people, source) -> the ones left out of the series."""
        rows = [{"date": f"{y}-12-31", "employees": n, "source": s} for y, n, s in pts]
        return [(int(p["date"][:4]), p["employees"]) for p in fh.misreads(rows)]

    def test_a_misread_count_leaves_the_series(self):
        """z348 (SR-167, SR-125): real series from data/headcount."""
        T, W, Q = "tenk", "wikidata", "profile"
        self.assertEqual(self.left((2016, 56800, T), (2017, 8200, T), (2018, 74000, T), (2019, 73500, T), (2026, 75000, Q)), [(2017, 8200)])                 # DE
        self.assertEqual(self.left((2015, 95400, W), (2016, 98400, W), (2018, 104000, W), (2019, 43600, T), (2025, 118000, Q)), [(2019, 43600)])            # CAT
        self.assertEqual(self.left((2018, 23219, W), (2019, 26614, W), (2021, 10000, T), (2023, 44027, W), (2025, 44681, Q)), [(2021, 10000)])              # ASML
        self.assertEqual(self.left((2019, 77500, W), (2020, 25800, T), (2021, 79500, T), (2022, 83300, T), (2026, 82400, T)), [(2020, 25800)])              # CSCO
        self.assertEqual(self.left((2020, 930, T), (2021, 1000, T), (2022, 1250, T), (2024, 62000, T), (2026, 37950, Q)), [(2020, 930), (2021, 1000), (2022, 1250)])      # EL
        self.assertEqual(self.left((2018, 4000000, T), (2019, 4000000, T), (2020, 4000000, T), (2024, 31000, T), (2025, 28773, T)), [(2018, 4000000), (2019, 4000000), (2020, 4000000)])   # GLOB

    def test_wikidata_of_another_company(self):
        T, W = "tenk", "wikidata"
        air = [(2016, 133782, W), (2017, 4600, T), (2018, 5000, T), (2019, 5650, T), (2019, 134931, W), (2020, 131349, W), (2021, 4700, T)]
        self.assertEqual({n for _, n in self.left(*[(y, n, s) for y, n, s in air])}, {133782, 134931, 131349})                                            # AAR, not Airbus

    def test_a_merger_or_a_sale_stays(self):
        T, W = "tenk", "wikidata"
        self.assertEqual(self.left((2017, 17500, T), (2018, 18200, T), (2019, 50000, T), (2020, 48000, T), (2021, 47000, T)), [])                           # LHX
        self.assertEqual(self.left((2020, 2400, T), (2021, 2500, T), (2022, 2300, T), (2023, 15300, T), (2024, 13700, T), (2025, 12100, T)), [])            # ECHO
        self.assertEqual(self.left((2019, 3560, T), (2020, 3447, T), (2021, 3521, T), (2022, 637, T), (2023, 596, T), (2024, 992, T)), [])                  # DIN
        self.assertEqual(self.left((2019, 1000, T), (2020, 3000, T)), [])                                                                                   # two points: nothing to compare

    def test_points_and_what_was_left_out(self):
        obs = [{"date": "2016-10-31", "employees": 56800, "source": "tenk"}, {"date": "2017-10-29", "employees": 8200, "source": "tenk"},
               {"date": "2018-10-28", "employees": 74000, "source": "tenk"}, {"date": "2019-11-03", "employees": 73500, "source": "tenk"}]
        self.assertEqual([p["employees"] for p in fh.points_from(obs)], [56800, 74000, 73500])


if __name__ == "__main__":
    unittest.main()
