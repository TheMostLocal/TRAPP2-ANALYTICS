#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_two_new_books.py
#
#  z377 - TRAPP2-4 split over TRAPP2-4, TRAPP2-5 and TRAPP2-6. Two promises: every list of the books names all of them,
#  and until a new repo is filled and switched on nothing changes - no alert, no wait, no skipped sync.
#  Stdlib only, no network:  python tests/test_two_new_books.py
# ============================================================
import contextlib
import io
import json
import re
import sys
import tempfile
import types
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PIPE = ROOT / "pipeline"
sys.path.insert(0, str(PIPE))
try:
    import yfinance  # noqa: F401
except ImportError:                                       # fetch_news.py imports it; nothing here calls it
    sys.modules["yfinance"] = types.ModuleType("yfinance")
NEW = ("TRAPP2-5", "TRAPP2-6")
UTC = timezone.utc
# news_tickers.py's FOUNDING is on purpose the five books of 12-30: a new one counts from its first read on (z376)
FOUNDING = "FOUNDING = "


def gone(code=404):
    return urllib.error.HTTPError("https://x", code, "x", {}, io.BytesIO(b""))


class EveryList(unittest.TestCase):
    def test_every_list_of_books_names_the_new_ones(self):
        short = []
        for p in sorted(PIPE.glob("*.py")):
            for m in re.finditer(r"[(\[]\s*(?:f?\"(?:books/)?TRAPP2(?:-\d)?\"\s*,\s*)+f?\"(?:books/)?TRAPP2(?:-\d)?\"\s*[)\]]", p.read_text()):
                names = re.findall(r"TRAPP2(?:-\d)?", m.group(0))
                if p.read_text()[:m.start()].endswith(FOUNDING):
                    continue
                if "TRAPP2-4" in names and "TRAPP2-3" in names and not set(NEW) <= set(names):
                    short.append(f"{p.name}: {m.group(0)[:90]}")
        self.assertEqual(short, [])

    def test_every_url_list_names_the_new_ones(self):
        for f in ("compute_research.py", "fetch_news.py", "sync_ticker_snapshot.py"):
            s = (PIPE / f).read_text()
            for b in NEW:
                self.assertEqual(s.count(f"/{b}/main/data/master.json"), s.count("/TRAPP2-4/main/data/master.json"), (f, b))

    def test_the_jobs_check_the_new_ones_out_and_never_fail_on_them(self):
        n = 0
        for p in (ROOT / ".github" / "workflows").glob("*.yml"):
            s = p.read_text()
            if "path: books/TRAPP2-4" not in s:
                continue
            n += 1
            for b in NEW:
                at = s.index(f"path: books/{b}")
                self.assertIn("continue-on-error: true", s[s.rindex("- uses:", 0, at):at], (p.name, b))
        self.assertEqual(n, 3)

    def test_the_heartbeat_starts_and_shows_them(self):
        s = (ROOT / "supabase" / "heartbeat.sql").read_text()
        job = re.search(r"cron\.schedule\('valuatio-intraday'.*?\$\$\);", s, re.S).group(0)
        view = re.search(r"with books\(repo\) as \(values .*", s).group(0)
        for b in NEW:
            self.assertIn(f"'{b}'", job)
            self.assertIn(f"('{b}')", view)


class NotThereYet(unittest.TestCase):
    """The repos are missing, empty, or filled with their jobs off."""

    def test_health_leaves_them_out_until_the_first_record(self):
        import data_health as dh
        self.assertEqual(dh.off_books(None, lambda r, p: False), set(NEW))
        self.assertEqual(dh.off_books(None, lambda r, p: None), set(NEW))                       # the network: not proof
        self.assertEqual(dh.off_books(None, lambda r, p: r == "TRAPP2-5"), {"TRAPP2-6"})
        self.assertEqual(dh.off_books({"booksOn": list(NEW)}, lambda r, p: False), set())       # seen once: checked from then on

    def run_health(self, there, prev=None):
        """main() on made-up answers: every file of a repo in `there` reads, the others are 404. -> health.json"""
        import data_health as dh
        now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

        def fetch(repo, path):
            if repo not in there:
                raise gone()
            if path == "data/master.json":
                return [{"ticker": "AAA", "fetched_at": now}]
            return {"asOf": now, "updatedAt": now, "updated_at": now, "inputs": {"quotes": {"at": now, "served": {"alpaca": 1}}}}
        keep = dh.fetch, dh.readable, dh.repo_state, dh.runner_times, dh.OUT, dh.supabase_live_check, dh.supabase_integrity_check, dh.supabase_scores_check
        with tempfile.TemporaryDirectory() as d:
            dh.OUT = Path(d) / "health.json"
            if prev:
                dh.OUT.write_text(json.dumps(prev))
            dh.fetch, dh.readable, dh.repo_state = fetch, (lambda r, p: r in there), (lambda r: "gone")
            dh.runner_times = lambda: None
            dh.supabase_live_check = lambda *a, **k: None
            dh.supabase_integrity_check = dh.supabase_scores_check = lambda *a, **k: None
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    dh.main()
                return json.loads(dh.OUT.read_text())
            finally:
                (dh.fetch, dh.readable, dh.repo_state, dh.runner_times, dh.OUT, dh.supabase_live_check, dh.supabase_integrity_check,
                 dh.supabase_scores_check) = keep

    def test_health_run_with_and_without_them(self):
        import data_health as dh
        old = {r for _, r, *_ in dh.CHECKS if r not in NEW}
        doc = self.run_health(old)                                                             # not there yet: as today
        self.assertFalse([r for r in doc["checks"] if r["repo"] in NEW])
        self.assertEqual((doc["booksOn"], doc["booksDown"], doc["summary"]["missing"]), ([], [], 0))
        doc = self.run_health(old | set(NEW), doc)                                             # switched on: on the card
        self.assertEqual(doc["booksOn"], list(NEW))
        self.assertEqual({r["repo"] for r in doc["checks"] if r["repo"] in NEW}, set(NEW))
        doc = self.run_health(old | {"TRAPP2-5"}, doc)                                         # one vanishes: an alert like any book
        self.assertEqual([b["repo"] for b in doc["booksDown"]], ["TRAPP2-6"])

    def test_github_down_is_still_seen(self):
        import data_health as dh
        repos = list(dict.fromkeys(r for _, r, *_ in dh.CHECKS if r not in NEW))
        out = [{"repo": r, "status": "missing", "http": 404} for r in repos]
        self.assertEqual(dh.dark_books(out, None, probe=lambda r, p: False, why=lambda r: ""), ([], True))

    def pending(self, answers):
        import ontime as ot

        class St(dict):
            put = dict.__setitem__

        def gh(args, timeout=30):
            m = re.search(r"repos/[^/]+/(TRAPP2(?:-\d)?)/commits\?(.*)", args[1])
            a = answers.get(m.group(1), ("1", "1"))
            return a[0 if "since=" in m.group(2) else 1] if isinstance(a[0], tuple) else (a[0 if "since=" in m.group(2) else 1], "")
        keep, ot.gh = ot.gh, gh
        t21, ot.t21_nightly = ot.t21_nightly, lambda s, n: "fresh"
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                return ot.nightlies_pending(datetime(2026, 12, 31, 3, 0, tzinfo=UTC), St())
        finally:
            ot.gh, ot.t21_nightly = keep, t21

    def test_analytics_waits_for_a_new_book_only_after_its_first_nightly(self):
        nf = (None, "gh: Not Found (HTTP 404)")
        empty = (None, "gh: Git Repository is empty. (HTTP 409)")
        self.assertEqual(self.pending({}), [])
        self.assertEqual(self.pending({"TRAPP2-5": (nf, nf), "TRAPP2-6": (empty, empty)}), [])   # no repo, an empty one
        self.assertEqual(self.pending({"TRAPP2-5": ("0", "0")}), [])                             # filled, jobs off
        self.assertEqual(self.pending({"TRAPP2-5": ("0", "3")}), ["TRAPP2-5"])                   # it runs: waited for
        lost = (None, "gh: Bad gateway (HTTP 502)")
        self.assertEqual(self.pending({"TRAPP2-6": (lost, lost)}), ["TRAPP2-6 (unreadable)"])    # can't tell: waited for
        self.assertEqual(self.pending({"TRAPP2-4": (nf, nf)}), ["TRAPP2-4 (unreadable)"])        # the old books: as before

    def test_the_slots_keep_the_books_apart(self):
        import ontime as ot
        at = {b: [tuple(e["at"]) for e in ot.TABLE[b]] for b in ot.BOOKS}
        for wf in (0, 1):
            t = [at[b][wf] for b in ("TRAPP2-3", "TRAPP2-4") + NEW]
            self.assertEqual(len(set(t)), 4)
            self.assertEqual(t, sorted(t))

    def test_the_snapshot_sync_goes_on_without_them(self):
        import sync_ticker_snapshot as st
        url = {repo: u for u, repo in st.MASTER_SOURCES}
        keep = dict(st.UNREAD)
        try:
            for unread, lost in (({b: "HTTP 404" for b in NEW}, []), ({"TRAPP2-5": "HTTP 503"}, ["TRAPP2-5"]), ({"TRAPP2-4": "HTTP 404"}, ["TRAPP2-4"])):
                st.UNREAD.clear()
                st.UNREAD.update({url[b]: w for b, w in unread.items()})
                self.assertEqual(st.lost_inputs()[0], lost)
        finally:
            st.UNREAD.clear()
            st.UNREAD.update(keep)

    def test_the_symbol_record_is_whole_without_them(self):
        import symbols as sy
        rows = lambda *t: [{"ticker": x, "name": x, "price": "1", "asset_class": "Equity"} for x in t]        # noqa: E731
        old = [b for b in sy.BOOKS if b not in NEW]
        lists, masters = {b: "" for b in old}, {b: rows() for b in old}
        lists["TRAPP2-4"], masters["TRAPP2-4"] = "AAA\nBBB\n", rows("AAA", "BBB")
        args = ([], {}, {}, "2026-12-30", "x")
        doc = sy.build(lists, masters, *args)
        self.assertEqual((doc["partial"], sorted(doc["lists"])), ([], sorted(old)))                          # not filled yet: as today
        lists["TRAPP2-4"], masters["TRAPP2-4"] = "AAA\n", rows("AAA")                                        # BBB's line moved
        doc = sy.build(dict(lists, **{"TRAPP2-5": "BBB\n"}), dict(masters, **{"TRAPP2-5": rows("BBB")}), *args)
        self.assertEqual((doc["partial"], doc["counts"]["flagged"], "BBB" in doc["symbols"]), ([], 0, False))   # a move is no event
        doc = sy.build(dict(lists, **{"TRAPP2-5": "BBB\n"}), dict(masters, **{"TRAPP2-5": None}), *args)
        self.assertEqual(doc["partial"], ["TRAPP2-5"])                                                       # there but unread: partial

    def test_the_earnings_weights_are_not_held_back(self):
        import build_earnings_season as bs

        def get(b):
            if b in NEW:
                raise gone()
            if b == "TRAPP2-3":
                raise gone(503)
            return [{"ticker": "T" + b[-1], "price": "10", "marketcap": "5"}]
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(bs.book_prices(get)[1], ["TRAPP2-3"])


class TheNewsCap(unittest.TestCase):
    """The daily news reads TRAPP2-4's 400 largest names: the same names whether they sit in one repo or in three."""

    def names(self, books):
        import fetch_news as fn

        def urlopen(req, timeout=0):
            rows = books.get(req.full_url.split("/")[4])
            if rows is None:
                raise gone()
            return io.BytesIO(json.dumps(rows).encode())
        keep, fn.urllib.request.urlopen, cap = fn.urllib.request.urlopen, urlopen, fn.NEWS_TRAPP2_4_MAX
        fn.NEWS_TRAPP2_4_MAX = 40
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                return fn.load_universe()[0], len(fn.load_universe(whole=True)[0])
        finally:
            fn.urllib.request.urlopen, fn.NEWS_TRAPP2_4_MAX = keep, cap

    def test_one_repo_or_three(self):
        rows = [{"ticker": f"N{i}", "name": f"Name {i}", "marketcap": str((i * 37) % 101)} for i in range(100)]
        first = {"TRAPP2": [{"ticker": "AAPL", "name": "Apple", "marketcap": "9"}, rows[3]]}
        one, whole = self.names(dict(first, **{"TRAPP2-4": rows}))
        self.assertEqual((one[:2], len(one) <= 42, whole), (["AAPL", "N3"], True, 101))
        split = {"TRAPP2-4": rows[::3], "TRAPP2-5": rows[1::3], "TRAPP2-6": rows[2::3]}
        got, n = self.names(dict(first, **split))
        self.assertEqual((sorted(got), n), (sorted(one), 101))
        both = dict(split, **{"TRAPP2-4": rows})                                               # the days a name is in two books
        self.assertEqual((sorted(self.names(dict(first, **both))[0])), sorted(one))


if __name__ == "__main__":
    unittest.main()
