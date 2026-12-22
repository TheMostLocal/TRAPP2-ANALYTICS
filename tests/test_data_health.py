#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_data_health.py
#
#  z212 - the freshness rules of pipeline/data_health.py (stdlib only, no network):  python tests/test_data_health.py
#  The credit index's Tue-Sat rule against the real Nov-Dec 2026 commit times, the note on a stale credit row, and the
#  "daily" rule left as it was.
#  z241: the "Supabase integrity" row - the self-check's reply read as ok / missing / unknown (urlopen faked).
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



class Integrity(unittest.TestCase):
    """z241: supabase_integrity_check() against faked replies of public.integrity_selfcheck()."""

    NOW = datetime(2026, 12, 22, 12, 30, tzinfo=timezone.utc)

    def run_with(self, reply=None, error=None):
        import io
        import urllib.error
        seen = {}

        class Resp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def fake(req, timeout=None):
            seen["url"], seen["method"], seen["auth"] = req.full_url, req.get_method(), req.get_header("Authorization")
            if error is not None:
                raise error
            return Resp(json.dumps(reply).encode())
        saved_open = dh.urllib.request.urlopen
        saved_env = {k: os.environ.get(k) for k in ("SUPABASE_URL", "SUPABASE_SERVICE_ROLE")}
        os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_ROLE"] = "https://abc.supabase.co/rest/v1", "svc"
        dh.urllib.request.urlopen = fake
        try:
            return dh.supabase_integrity_check(self.NOW), seen
        finally:
            dh.urllib.request.urlopen = saved_open
            for k, v in saved_env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    def test_clean(self):
        row, seen = self.run_with({"ok": True, "problems": [], "kept": 3, "keptLast": "2026-12-22T12:00:00Z", "build": "z241"})
        self.assertEqual((row["status"], row["kept"], row["path"]), ("ok", 3, "rpc/integrity_selfcheck"))
        self.assertIn("3 row(s) kept", row["note"])
        self.assertEqual((seen["url"], seen["method"], seen["auth"]),
                         ("https://abc.supabase.co/rest/v1/rpc/integrity_selfcheck", "POST", "Bearer svc"))

    def test_a_protection_gone_is_missing_and_says_what(self):
        probs = [f"anon may INSERT t{i}" for i in range(8)]
        row, _ = self.run_with({"ok": False, "problems": probs, "kept": 0})
        self.assertEqual(row["status"], "missing")
        self.assertTrue(row["note"].startswith("protection missing: anon may INSERT t0; "))
        self.assertIn("(+2 more)", row["note"])
        self.assertIn("supabase/keep_forever.sql", row["note"])

    def test_not_applied_yet_is_unknown(self):
        import io
        import urllib.error
        err = urllib.error.HTTPError("u", 404, "Not Found", {}, io.BytesIO(b'{"code":"PGRST202"}'))
        row, _ = self.run_with(error=err)
        self.assertEqual(row["status"], "unknown")
        self.assertIn("isn't in the database yet", row["note"])

    def test_network_error_is_unknown(self):
        row, _ = self.run_with(error=OSError("timed out"))
        self.assertEqual((row["status"], row["note"]), ("unknown", "self-check unreachable: timed out"))

    def test_no_secrets_no_row(self):
        saved = {k: os.environ.pop(k, None) for k in ("SUPABASE_URL", "SUPABASE_SERVICE_ROLE", "SUPABASE_SERVICE_KEY")}
        try:
            self.assertIsNone(dh.supabase_integrity_check(self.NOW))
        finally:
            for k, v in saved.items():
                if v is not None:
                    os.environ[k] = v


if __name__ == "__main__":
    unittest.main(verbosity=1)
