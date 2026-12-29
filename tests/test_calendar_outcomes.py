#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_calendar_outcomes.py
#
#  z332 (Opus) - the calendar's Fed decisions say what they did (FRED's target range), and the earnings calendar keeps
#  each report's EPS / revenue estimate vs reported with growth on a year before.  python tests/test_calendar_outcomes.py
# ============================================================
import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
import macro_calendar as mc            # noqa: E402
import build_earnings_season as bes    # noqa: E402

CSV_UP = "observation_date,DFEDTARU\n2026-10-27,4.25\n2026-10-28,4.25\n2026-10-29,4.00\n2026-12-08,4.00\n2026-12-09,4.00\n2026-12-10,4.00\n2026-12-11,.\n"
CSV_LO = "observation_date,DFEDTARL\n2026-10-27,4.00\n2026-10-28,4.00\n2026-10-29,3.75\n2026-12-08,3.75\n2026-12-09,3.75\n2026-12-10,3.75\n"


class FedOutcomes(unittest.TestCase):
    def test_cut_hold_and_none(self):
        up, lo = mc.parse_fred_csv(CSV_UP), mc.parse_fred_csv(CSV_LO)
        self.assertEqual(up["2026-10-29"], 4.0)
        self.assertNotIn("2026-12-11", up)                       # '.' = no value
        ms = [{"date": "2026-10-28"}, {"date": "2026-12-09"}, {"date": "2026-10-01", "decision": False}, {"date": "2027-01-27"}]
        mc.decision_outcomes(ms, up, lo, date(2026, 12, 29))
        self.assertEqual(ms[0]["outcome"], {"move": "cut", "bp": -25, "lower": 3.75, "upper": 4.0})
        self.assertEqual(ms[1]["outcome"], {"move": "hold", "bp": 0, "lower": 3.75, "upper": 4.0})
        self.assertNotIn("outcome", ms[2])                         # a strategy meeting, no decision
        self.assertNotIn("outcome", ms[3])                         # still to come


class EarningsQuarter(unittest.TestCase):
    def test_reported_and_next_growth(self):
        hist = [{"date": "2025-10-30", "epsActual": 1.85, "epsEstimate": 1.77, "revenueActual": 102.0e9},
                {"date": "2026-01-29", "epsActual": 2.84, "revenueActual": 143.8e9},
                {"date": "2026-10-29", "epsActual": 2.10, "epsEstimate": 2.03, "revenueActual": 114.5e9, "revenueEstimate": 115.7e9}]
        q = bes.quarter_row(hist, hist[-1])
        self.assertEqual((q["d"], q["a"], q["e"], q["r"], q["re"]), ("2026-10-29", 2.10, 2.03, 114.5e9, 115.7e9))
        self.assertEqual((q["eg"], q["rg"]), (13.5, 12.3))         # 2.10 / 1.85, 114.5 / 102.0
        self.assertIsNone(bes._growth(1.0, -0.5))                  # from a loss: no growth rate
        self.assertEqual(bes._year_ago(hist, "2027-01-28")["date"], "2026-01-29")


if __name__ == "__main__":
    unittest.main()
