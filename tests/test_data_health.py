#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_data_health.py
#
#  z212 - the freshness rules of pipeline/data_health.py (stdlib only, no network):  python tests/test_data_health.py
#  The credit index's Tue-Sat rule against the real Nov-Dec 2026 commit times, the note on a stale credit row, and the
#  "daily" rule left as it was.
# ============================================================
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
os.environ["T21_MIRROR"] = "off"                                   # the import installs nothing
import data_health as dh                                           # noqa: E402

ET = ZoneInfo("America/New_York")


def et(y, mo, d, h, mi=0):
    return datetime(y, mo, d, h, mi, tzinfo=ET)


class Rules(unittest.TestCase):
    def test_credit_uses_its_own_rule(self):
        rows = [c for c in dh.CHECKS if c[1] == "TRAPP2-CREDIT"]
        self.assertEqual([(c[2], c[4]) for c in rows], [("data/credit_index.json", "tue-sat")])

    def test_tue_sat_limits(self):
        week = {et(2026, 12, d, 12).strftime("%a"): dh.limit_minutes("tue-sat", et(2026, 12, d, 12)) // 60
                for d in range(6, 13)}                                     # Sun 12-06 … Sat 12-12
        self.assertEqual(week, {"Sun": 80, "Mon": 80, "Tue": 80, "Wed": 40, "Thu": 40, "Fri": 40, "Sat": 40})

    def test_daily_unchanged(self):
        self.assertEqual([dh.limit_minutes("daily", et(2026, 12, d, 12)) // 60 for d in range(6, 13)],
                         [78, 78, 30, 30, 30, 30, 78])

    def test_real_commit_history_reads_right(self):
        # TRAPP2-CREDIT's data commits (ET), Nov-Dec 2026, from its git log
        commits = [et(2026, 11, 24, 17, 57), et(2026, 11, 25, 17, 11), et(2026, 11, 26, 17, 7), et(2026, 11, 27, 16, 47),
                   et(2026, 11, 28, 15, 42), et(2026, 12, 2, 6, 19), et(2026, 12, 3, 10, 27), et(2026, 12, 4, 16, 18),
                   et(2026, 12, 5, 16, 3)]

        def status(now):
            last = max(c for c in commits if c <= now)
            return "ok" if (now - last).total_seconds() / 60 <= dh.limit_minutes("tue-sat", now) else "stale"
        self.assertEqual(status(et(2026, 12, 8, 15, 19)), "ok")          # the 12-08 1519 ET card: 71 h after Saturday
        self.assertEqual(status(et(2026, 12, 4, 16, 0)), "ok")           # Thu 10:27 -> Fri 16:18 (30 h, was borderline)
        self.assertEqual(status(et(2026, 12, 1, 23, 50)), "stale")       # Tuesday 12-01's run never landed: flagged that night
        self.assertEqual(status(et(2026, 12, 2, 5, 0)), "stale")         # … and until Wednesday's 06:19 commit
        self.assertEqual(status(et(2026, 12, 2, 6, 30)), "ok")
        for now in (et(2026, 11, 29, 20), et(2026, 11, 30, 20), et(2026, 12, 6, 20), et(2026, 12, 7, 20)):   # Sun / Mon
            self.assertEqual(status(now), "ok", now)


class Card(unittest.TestCase):
    """main() end to end with every file faked: the credit row's status and note at a given moment."""

    def run_at(self, now_utc, credit_asof):
        class Fixed(datetime):
            @classmethod
            def now(cls, tz=None):
                return now_utc.astimezone(tz) if tz else now_utc.replace(tzinfo=None)
        fresh = (now_utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        def fetch(repo, path):
            if repo == "TRAPP2-CREDIT":
                return {"asOf": credit_asof}
            return {"updatedAt": fresh, "rows": [{"fetched_at": fresh}], "points": [{"t": fresh}]}
        saved = (dh.datetime, dh.fetch, dh.runner_times, dh.supabase_live_check, dh.OUT)
        out = Path(tempfile.mkdtemp()) / "health.json"
        dh.datetime, dh.fetch, dh.runner_times, dh.supabase_live_check, dh.OUT = Fixed, fetch, lambda: {}, lambda *a: None, out
        try:
            dh.main()
        finally:
            dh.datetime, dh.fetch, dh.runner_times, dh.supabase_live_check, dh.OUT = saved
        doc = json.loads(out.read_text())
        return next(c for c in doc["checks"] if c["repo"] == "TRAPP2-CREDIT")

    def test_tuesday_afternoon_is_not_behind(self):
        r = self.run_at(datetime(2026, 12, 8, 20, 19, 27, tzinfo=timezone.utc), "2026-12-05T21:02:47Z")
        self.assertEqual((r["status"], r["maxMinutes"], r.get("note")), ("ok", 4800, None))

    def test_wednesday_morning_without_tuesdays_run_is_behind_and_says_why(self):
        r = self.run_at(datetime(2026, 12, 9, 15, 0, tzinfo=timezone.utc), "2026-12-05T21:02:47Z")
        self.assertEqual((r["status"], r["maxMinutes"]), ("stale", 2400))
        self.assertTrue(r["note"].startswith("GitHub starts this 0730 ET job hours late"))
        self.assertIn("TRAPP2-CREDIT → Actions → Credit (bonds + CDS)", r["note"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
