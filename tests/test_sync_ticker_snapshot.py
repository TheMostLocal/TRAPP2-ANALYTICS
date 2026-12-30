#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_sync_ticker_snapshot.py
#
#  z327 (Opus; SR-164) - pipeline/sync_ticker_snapshot.py, offline:  python tests/test_sync_ticker_snapshot.py
#  A read that GitHub answers 503 for is asked again (5, 15, 40 s - no waiting here); a lost equity book writes nothing;
#  lost grades or signals leave their columns out of the upsert, so Supabase keeps the last good values.
# ============================================================
import io
import json
import os
import sys
import unittest
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
for k in ("SUPABASE_URL", "SUPABASE_SERVICE_ROLE", "SUPABASE_SERVICE_ROLE_KEY", "SUPABASE_SECRET_KEY"):
    os.environ.pop(k, None)
import sync_ticker_snapshot as sts      # noqa: E402

BOOK = {repo: [{"ticker": f"{repo.replace('-', '')}A", "name": f"{repo} A", "price": 10.0}] for _, repo in sts.MASTER_SOURCES}
GRADES = {"byTicker": {"TRAPP2A": {"grade": "B+", "gradeScore": 71.5, "coverage": 9, "coverageTotal": 10}}}
SIGNALS = {"signals": {"TRAPP2A": {"tier": "buy", "confidence": 0.7, "note": "x"}}}


class Fake:
    """urlopen by URL: a list of answers per URL, used in order (an int = that HTTP error, 'timeout' = a timeout)."""
    def __init__(self, plan):
        self.plan, self.calls = {u: list(v) for u, v in plan.items()}, []

    def __call__(self, req, timeout=None):
        url = req.full_url if hasattr(req, "full_url") else req
        self.calls.append(url)
        todo = self.plan.get(url) or [404]
        a = todo.pop(0) if len(todo) > 1 else todo[0]
        if a == "timeout":
            raise TimeoutError("timed out")
        if isinstance(a, int):
            raise urllib.error.HTTPError(url, a, "x", {}, io.BytesIO(b""))
        body = json.dumps(a).encode()

        class R(io.BytesIO):
            def __enter__(self): return self
            def __exit__(self, *e): return False
        return R(body)


def plan(**over):
    p = {url: [BOOK[repo]] for url, repo in sts.MASTER_SOURCES}
    p[sts.GRADES_URL], p[sts.SIGNALS_URL] = [GRADES], [SIGNALS]
    for url, repo in sts.MASTER_SOURCES:
        if repo in over:
            p[url] = over[repo]
    if "grades" in over:
        p[sts.GRADES_URL] = over["grades"]
    if "signals" in over:
        p[sts.SIGNALS_URL] = over["signals"]
    return p


class SnapshotGuard(unittest.TestCase):
    def setUp(self):
        self._urlopen, self._sleep, self._upsert = sts.urllib.request.urlopen, sts.time.sleep, sts.upsert
        self.slept, self.upserted = [], []
        sts.time.sleep = self.slept.append
        sts.upsert = lambda rows: (self.upserted.append(rows), len(rows))[1]
        sts.UNREAD.clear()

    def tearDown(self):
        sts.urllib.request.urlopen, sts.time.sleep, sts.upsert = self._urlopen, self._sleep, self._upsert
        sts.UNREAD.clear()

    def run_main(self, p):
        f = Fake(p)
        sts.urllib.request.urlopen = f
        out = io.StringIO()
        from contextlib import redirect_stdout
        with redirect_stdout(out):
            code = sts.main()
        return code, f, out.getvalue()

    def test_a_503_is_asked_again_and_the_run_completes(self):
        code, f, log = self.run_main(plan(**{"TRAPP2-3": [503, 503, BOOK["TRAPP2-3"]]}))
        self.assertEqual(code, 0)
        self.assertEqual(self.slept, [5, 15])
        rows = {r["ticker"]: r for r in self.upserted[0]}
        self.assertIn("TRAPP23A", rows)
        self.assertEqual(rows["TRAPP2A"]["grade"], "B+")
        self.assertEqual(rows["TRAPP2A"]["signal_tier"], "buy")

    def test_a_lost_equity_book_writes_nothing(self):
        code, f, log = self.run_main(plan(**{"TRAPP2-4": [503]}))
        self.assertEqual(code, 1)
        self.assertEqual(self.upserted, [], "no upsert from half the books")
        self.assertEqual(self.slept, [5, 15, 40])
        self.assertIn("TRAPP2-4 unread after the retries", log)

    def test_trapp2_1_missing_is_fine_and_asked_once(self):
        code, f, log = self.run_main(plan(**{"TRAPP2-1": [404]}))
        self.assertEqual(code, 0)
        t1 = [u for u, r in sts.MASTER_SOURCES if r == "TRAPP2-1"][0]
        self.assertEqual(f.calls.count(t1), 1)
        self.assertEqual(self.slept, [])
        self.assertEqual(len(self.upserted[0]), len(sts.MASTER_SOURCES) - 1)   # z377: every book but the missing one

    def test_lost_grades_keep_their_columns(self):
        code, f, log = self.run_main(plan(grades=["timeout"]))
        self.assertEqual(code, 0)
        rows = self.upserted[0]
        self.assertTrue(rows and all(not set(sts.GRADE_KEYS) & set(r) for r in rows), "grade columns left out")
        self.assertTrue(all("price" in r and "signal_tier" in r for r in rows))
        self.assertEqual(len({tuple(sorted(r)) for r in rows}), 1, "one column list for the batch")
        self.assertIn("the grades unread", log)

    def test_signals_unread_vs_signals_file_gone(self):
        code, f, log = self.run_main(plan(signals=[502]))
        self.assertTrue(all(not set(sts.SIGNAL_KEYS) & set(r) for r in self.upserted[0]), "unread: columns kept")
        self.upserted.clear()
        sts.UNREAD.clear()
        code, f, log = self.run_main(plan(signals=[404]))
        self.assertTrue(all(r["signal_tier"] is None for r in self.upserted[0]), "no file: cleared as before")


if __name__ == "__main__":
    unittest.main()
