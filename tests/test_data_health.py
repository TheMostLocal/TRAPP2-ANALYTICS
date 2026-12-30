#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_data_health.py
#
#  z212 - the freshness rules of pipeline/data_health.py (stdlib only, no network):  python tests/test_data_health.py
#  The credit index's Tue-Sat rule against the real Nov-Dec 2026 commit times, the note on a stale credit row, and the
#  "daily" rule left as it was.
#  z241: the "Supabase integrity" row - the self-check's reply read as ok / missing / unknown (urlopen faked).
#  z259: a whole book missing - dark_books() (the probe, GONE vs the network, every GitHub repo at once, since / passes)
#  and main() end to end: the whole-book row first, the book's file rows tagged, booksDown, the ::error:: line.
# ============================================================
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

# z345: a legacy JWT-shaped service key (it keeps Authorization: Bearer); a new sb_secret_ key goes on apikey only
SVC = "eyJhbGciOiJIUzI1NiJ9.eyJyb2xlIjoic2VydmljZV9yb2xlIn0.c2ln"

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
            seen["apikey"] = req.get_header("Apikey")
            if error is not None:
                raise error
            return Resp(json.dumps(reply).encode())
        saved_open = dh.urllib.request.urlopen
        saved_env = {k: os.environ.get(k) for k in ("SUPABASE_URL", "SUPABASE_SERVICE_ROLE")}
        os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_ROLE"] = "https://abc.supabase.co/rest/v1", getattr(self, "KEY", SVC)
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
                         ("https://abc.supabase.co/rest/v1/rpc/integrity_selfcheck", "POST", "Bearer " + SVC))
        self.assertEqual(seen["apikey"], SVC)

    def test_new_secret_key_goes_on_apikey_only(self):     # z345 (STATUS ⏰ 168 (a)): not a JWT, so no Bearer
        self.KEY = "sb_secret_abc123XYZ"
        try:
            row, seen = self.run_with({"ok": True, "problems": [], "kept": 3, "keptLast": "2026-12-22T12:00:00Z", "build": "z241"})
        finally:
            del self.KEY
        self.assertEqual((row["status"], seen["auth"], seen["apikey"]), ("ok", None, "sb_secret_abc123XYZ"))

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


class Books(unittest.TestCase):
    """z259 (#23 item 4): a book unreadable as a whole."""

    NOW = datetime(2026, 12, 22, 21, 49, tzinfo=timezone.utc)

    @staticmethod
    def rows(dark=(), http=404, also=()):
        """One row per check: the dark repos' rows missing with `http`, the rest ok; `also`: (repo, path) missing too."""
        out = []
        for name, repo, path, kind, rule, bot in dh.CHECKS:
            r = {"name": name, "repo": repo, "path": path, "feedsBot": bot, "rule": rule, "maxMinutes": 60}
            if repo in dark or (repo, path) in also:
                r.update(status="missing", note=f"HTTP Error {http}: x")
                if http:
                    r["http"] = http
            else:
                r["status"] = "ok"
            out.append(r)
        return out

    def dark(self, out, prev=None, probe=None):
        calls = []

        def pr(repo, path):
            calls.append((repo, path))
            return probe(repo, path) if probe else False
        down, gh = dh.dark_books(out, prev, self.NOW, probe=pr, why=lambda repo: f"why {repo}")
        return down, gh, calls

    def test_a_book_with_its_probe_gone_is_dark(self):
        down, gh, calls = self.dark(self.rows(dark=("TRAPP2-3",)))
        self.assertFalse(gh)
        self.assertEqual(calls, [("TRAPP2-3", "README.md")])
        self.assertEqual(down, [{"repo": "TRAPP2-3", "files": 2, "since": "2026-12-22T21:49:00Z", "passes": 1,
                                 "why": "why TRAPP2-3", "feedsBot": True}])

    def test_the_probe_reads_so_only_the_files_are_gone(self):
        down, gh, _ = self.dark(self.rows(dark=("TRAPP2-3",)), probe=lambda r, p: True)
        self.assertEqual((down, gh), ([], False))

    def test_the_probe_unknown_is_not_dark_yet(self):
        down, _, _ = self.dark(self.rows(dark=("TRAPP2-3",)), probe=lambda r, p: None)
        self.assertEqual(down, [])

    def test_the_network_is_not_a_dark_book(self):
        for http in (500, 502, None):                     # a 5xx, or a timeout (no HTTP code)
            down, gh, calls = self.dark(self.rows(dark=("TRAPP2-3",), http=http))
            self.assertEqual((down, gh, calls), ([], False, []), http)

    def test_one_file_of_three_or_more_is_not_the_book(self):
        down, _, calls = self.dark(self.rows(also=(("TRAPP2-ANALYTICS", "data/news/latest.json"),)))
        self.assertEqual((down, calls), ([], []))

    def test_eleven_files_need_no_probe(self):
        down, _, calls = self.dark(self.rows(dark=("TRAPP2-ANALYTICS",)))
        n = len([c for c in dh.CHECKS if c[1] == "TRAPP2-ANALYTICS"])            # 11 until z286 added the management score file
        self.assertEqual(([b["repo"] for b in down], [b["files"] for b in down], calls), (["TRAPP2-ANALYTICS"], [n], []))
        self.assertGreaterEqual(n, 11)

    def test_since_and_passes_carry_over(self):
        prev = {"booksDown": [{"repo": "TRAPP2-3", "since": "2026-12-22T21:19:00Z", "passes": 1}]}
        down, _, _ = self.dark(self.rows(dark=("TRAPP2-3", "TRAPP2-CREDIT")), prev)
        self.assertEqual({b["repo"]: (b["since"], b["passes"]) for b in down},
                         {"TRAPP2-3": ("2026-12-22T21:19:00Z", 2), "TRAPP2-CREDIT": ("2026-12-22T21:49:00Z", 1)})

    def test_every_github_repo_at_once_is_github_not_a_book(self):
        gh_repos = [r for r in {c[1] for c in dh.CHECKS} if r != "TRAPP2-1"]
        for dark in (gh_repos, gh_repos + ["TRAPP2-1"]):  # TRAPP2-1 from its mirror can still read then
            down, gh, calls = self.dark(self.rows(dark=tuple(dark)))
            self.assertEqual((down, gh, calls), ([], True, []))

    def test_book_rows_lead_and_tag(self):
        out = self.rows(dark=("TRAPP2-3",))
        down, gh, _ = self.dark(out)
        dh.book_rows(out, down, gh)
        lead = out[0]
        self.assertEqual((lead["name"], lead["repo"], lead["path"], lead["rule"], lead["status"], lead["files"], lead["passes"]),
                         ("TRAPP2-3 - the whole book", "TRAPP2-3", "*", "book", "missing", 2, 1))
        self.assertIn("answers 'not found' (2 of 2, and README.md) since 12-22 16:49 ET, 1 check(s) in a row - why TRAPP2-3.",
                      lead["note"])
        self.assertIn("GitHub → TheMostLocal/TRAPP2-3: is it there, public, and on main?", lead["note"])
        self.assertIn("after the second check in a row", lead["note"])
        files = [r for r in out[1:] if r["repo"] == "TRAPP2-3"]
        self.assertEqual([r["book"] for r in files], ["dark", "dark"])
        self.assertTrue(all(r["note"].endswith("· part of TRAPP2-3's whole-book row") for r in files))
        self.assertTrue(all("book" not in r for r in out[1:] if r["repo"] != "TRAPP2-3"))

    def test_main_end_to_end(self):
        import io
        import urllib.error

        class Fixed(datetime):
            @classmethod
            def now(cls, tz=None):
                return Books.NOW.astimezone(tz) if tz else Books.NOW.replace(tzinfo=None)
        fresh = self.NOW.strftime("%Y-%m-%dT%H:%M:%SZ")

        def fetch(repo, path):
            if repo == "TRAPP2-2":
                raise urllib.error.HTTPError("u", 404, "Not Found", {}, io.BytesIO(b""))
            return {"updatedAt": fresh, "rows": [{"fetched_at": fresh}], "points": [{"t": fresh}]}
        out_path = Path(tempfile.mkdtemp()) / "health.json"
        out_path.write_text(json.dumps({"booksDown": [{"repo": "TRAPP2-2", "since": "2026-12-22T21:19:00Z", "passes": 1}]}))
        saved = (dh.datetime, dh.fetch, dh.runner_times, dh.supabase_live_check, dh.OUT, dh.readable, dh.repo_state)
        dh.datetime, dh.fetch, dh.runner_times, dh.supabase_live_check, dh.OUT = Fixed, fetch, lambda: {}, lambda *a: None, out_path
        dh.readable, dh.repo_state = (lambda repo, path: False), (lambda repo: "GitHub has disabled the repo")
        buf = io.StringIO()
        try:
            from contextlib import redirect_stdout
            with redirect_stdout(buf):
                dh.main()
        finally:
            dh.datetime, dh.fetch, dh.runner_times, dh.supabase_live_check, dh.OUT, dh.readable, dh.repo_state = saved
        doc = json.loads(out_path.read_text())
        self.assertEqual(doc["booksDown"], [{"repo": "TRAPP2-2", "files": 2, "since": "2026-12-22T21:19:00Z", "passes": 2,
                                             "why": "GitHub has disabled the repo", "feedsBot": True}])
        self.assertEqual((doc["githubDown"], doc["alertPasses"]), (False, 2))
        self.assertEqual((doc["checks"][0]["name"], doc["checks"][0]["status"]), ("TRAPP2-2 - the whole book", "missing"))
        self.assertIn("The owner's alert: the issue 'Data health: TRAPP2-2 is unreadable' in TRAPP2-ANALYTICS",
                      doc["checks"][0]["note"])
        self.assertEqual(doc["summary"]["missing"], 3)                         # the whole-book row + its two files
        self.assertIn("TRAPP2-2 - the whole book", doc["botInputsDown"])
        self.assertEqual([c["http"] for c in doc["checks"] if c["repo"] == "TRAPP2-2" and c["rule"] != "book"
                          and not c.get("provenance")], [404, 404])
        feeds = [c for c in doc["checks"] if c["repo"] == "TRAPP2-2" and c.get("provenance")]   # z273: its feeds row
        self.assertEqual([(c["status"], c["book"]) for c in feeds], [("notDue", "dark")])
        self.assertIn("::error title=Data health - TRAPP2-2 unreadable::every file this loop reads from TRAPP2-2 is missing (2) "
                      "since 12-22 16:19 ET, check 2 in a row - GitHub has disabled the repo", buf.getvalue())



class TestFeedRows(unittest.TestCase):
    """z273 (#23 adapters): which source priced each book's last pass, and the fallback flagged."""
    NOW = datetime(2026, 12, 23, 15, 0, tzinfo=timezone.utc)                # 1000 ET, regular session

    def rec(self, at="2026-12-23T14:52:00Z", **q):
        base = {"at": at, "order": ["alpaca", "yahoo"], "served": {"alpaca": 412, "yahoo": 46}, "wanted": 460,
                "missing": 2, "eligibleFirst": 414, "fellBack": False, "errors": {}, "notes": {},
                "providers": {"alpaca": {"plan": "free", "sipDelayMin": 16, "latest": "iex"}, "yahoo": {}}}
        base.update(q)
        return {"inputs": {"quotes": base, "bars": dict(base, served={"alpaca": 380, "yahoo": 60}, missing=0)}}

    def run_rows(self, docs, now=None):
        import urllib.error

        def fetch(repo, path):
            self.assertEqual(path, "data/intraday/feeds.json")
            d = docs.get(repo)
            if d is None:
                raise urllib.error.HTTPError(path, 404, "Not Found", {}, None)
            return d
        now = now or self.NOW
        return {r["repo"]: r for r in dh.feed_rows(now, now.astimezone(ZoneInfo("America/New_York")), fetch_fn=fetch)}

    def test_a_normal_pass(self):
        r = self.run_rows({"TRAPP2": self.rec()})["TRAPP2"]
        self.assertEqual((r["status"], r["ageMinutes"], r.get("watch")), ("ok", 8, None))
        self.assertEqual(r["note"], "quotes: alpaca 412 · yahoo 46 (Alpaca free: SIP to 16 min ago + IEX since), 2 not priced; "
                                    "bars: alpaca 380 · yahoo 60 (Alpaca free: SIP to 16 min ago + IEX since)")

    def test_no_record_yet_is_not_due(self):
        rows = self.run_rows({})
        self.assertEqual(sorted(rows), sorted(dh.BOOKS))
        self.assertTrue(all(r["status"] == "notDue" and r["http"] == 404 for r in rows.values()))

    def test_the_fallback_carried_it_is_watch(self):
        r = self.run_rows({"TRAPP2-2": self.rec(served={"alpaca": 0, "yahoo": 458}, fellBack=True,
                                                errors={"alpaca": "RuntimeError: HTTP 503"})})["TRAPP2-2"]
        self.assertEqual((r["status"], r["watch"]), ("ok", True))
        self.assertIn("alpaca served none of the 414 names it could - yahoo carried the pass (RuntimeError: HTTP 503)", r["watchWhy"])

    def test_an_old_fallback_is_only_stale(self):
        r = self.run_rows({"TRAPP2-3": self.rec(at="2026-12-23T13:00:00Z", fellBack=True)})["TRAPP2-3"]
        self.assertEqual((r["status"], r.get("watch")), ("stale", None))

    def test_closed_market_not_due_and_keys_note(self):
        sat = datetime(2026, 12, 26, 15, 0, tzinfo=timezone.utc)
        r = self.run_rows({"TRAPP2-4": self.rec(notes={"alpaca": "keys not set"}, served={"alpaca": 0, "yahoo": 460})}, now=sat)["TRAPP2-4"]
        self.assertEqual(r["status"], "notDue")
        self.assertIn("(Alpaca: keys not set)", r["note"])

    def test_paid_plan_reads_real_time(self):
        r = self.run_rows({"TRAPP2": self.rec(providers={"alpaca": {"plan": "sip", "sipDelayMin": 0, "latest": "sip"}})})["TRAPP2"]
        self.assertIn("(Alpaca sip: SIP real time)", r["note"])


class Scores(unittest.TestCase):
    """z286: supabase_scores_check() - the table the app reads first against the score file of the same SEC run."""

    NOW = datetime(2026, 12, 24, 12, 30, tzinfo=timezone.utc)

    def run_with(self, rows=None, error=None, index=None):
        import io
        seen = {}

        class Resp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def fake(req, timeout=None):
            seen["url"], seen["auth"] = req.full_url, req.get_header("Authorization")
            seen["apikey"] = req.get_header("Apikey")
            if error is not None:
                raise error
            return Resp(json.dumps(rows).encode())
        saved_open = dh.urllib.request.urlopen
        saved_env = {k: os.environ.get(k) for k in ("SUPABASE_URL", "SUPABASE_SERVICE_ROLE")}
        os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_ROLE"] = "https://abc.supabase.co", getattr(self, "KEY", SVC)
        dh.urllib.request.urlopen = fake
        try:
            return dh.supabase_scores_check(self.NOW, fetch_fn=lambda repo, path: index), seen
        finally:
            dh.urllib.request.urlopen = saved_open
            for k, v in saved_env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    def test_same_run_is_ok(self):
        row, seen = self.run_with([{"as_of": "2026-12-24T12:16:03Z"}], index={"asOf": "2026-12-24T12:16:03Z"})
        self.assertEqual((row["status"], row["path"], row["updated"]), ("ok", "management_scores", "2026-12-24T12:16:03Z"))
        self.assertEqual(row["note"], "rows from the same SEC run as the score file (12-24 07:16 ET)")
        self.assertTrue(seen["url"].startswith("https://abc.supabase.co/rest/v1/management_scores?select=as_of&order=as_of.desc"))
        self.assertEqual((seen["auth"], seen["apikey"]), ("Bearer " + SVC, SVC))

    def test_behind_the_run_is_stale_and_says_where(self):
        row, _ = self.run_with([{"as_of": "2026-12-22T23:31:59Z"}], index={"asOf": "2026-12-24T12:16:03Z"})
        self.assertEqual(row["status"], "stale")
        self.assertIn("behind the SEC run: rows as of 12-22 18:31 ET, the score file 12-24 07:16 ET", row["note"])
        self.assertIn("management_scores sync failed", row["note"])

    def test_empty_unreadable_and_no_secrets(self):
        self.assertEqual(self.run_with([], index={"asOf": "2026-12-24T12:16:03Z"})[0]["status"], "missing")
        self.assertEqual(self.run_with(error=OSError("timed out"))[0]["status"], "unknown")
        self.assertEqual(self.run_with([{"as_of": "2026-12-24T12:16:03Z"}], index=None)[0]["status"], "unknown")
        saved = {k: os.environ.pop(k, None) for k in ("SUPABASE_URL", "SUPABASE_SERVICE_ROLE", "SUPABASE_SERVICE_KEY")}
        try:
            self.assertIsNone(dh.supabase_scores_check(self.NOW))
        finally:
            for k, v in saved.items():
                if v is not None:
                    os.environ[k] = v

    def test_the_score_file_is_checked_daily_and_feeds_the_bot(self):
        c = [c for c in dh.CHECKS if c[2] == "data/sec/management/index.json"]
        self.assertEqual(c, [("Management score (SEC)", "TRAPP2-ANALYTICS", "data/sec/management/index.json", "doc", "daily", True)])


if __name__ == "__main__":
    unittest.main(verbosity=1)
