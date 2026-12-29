#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_transitions_fetch.py
#
#  z327 (Opus; ⏰ 130 (cc)) - transitions.fetch_json asks GitHub again after a 503 (5, 15, 40 s; no waiting here) and
#  not after a 404:  python tests/test_transitions_fetch.py
# ============================================================
import io
import json
import sys
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
import transitions as tr      # noqa: E402


class R(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *e): return False


class FetchRetries(unittest.TestCase):
    def setUp(self):
        self._open, self._sleep, self.slept = urllib.request.urlopen, time.sleep, []
        time.sleep = self.slept.append

    def tearDown(self):
        urllib.request.urlopen, time.sleep = self._open, self._sleep

    def answers(self, *seq):
        seq, calls = list(seq), []
        def f(req, timeout=None):
            calls.append(req.full_url)
            a = seq.pop(0)
            if isinstance(a, int):
                raise urllib.error.HTTPError(req.full_url, a, "x", {}, io.BytesIO(b""))
            return R(json.dumps(a).encode())
        urllib.request.urlopen = f
        return calls

    def test_503_then_data(self):
        calls = self.answers(503, 503, [{"date": "2026-12-28", "close": 1.0}])
        self.assertEqual(tr.fetch_json("https://raw.githubusercontent.com/x/SPY.json"), [{"date": "2026-12-28", "close": 1.0}])
        self.assertEqual((len(calls), self.slept), (3, [5, 15]))

    def test_404_is_not_asked_twice(self):
        calls = self.answers(404)
        self.assertIsNone(tr.fetch_json("https://raw.githubusercontent.com/x/NOPE.json"))
        self.assertEqual((len(calls), self.slept), (1, []))

    def test_four_503s_give_up(self):
        calls = self.answers(503, 503, 503, 503)
        self.assertIsNone(tr.fetch_json("https://raw.githubusercontent.com/x/SPY.json"))
        self.assertEqual((len(calls), self.slept), (4, [5, 15, 40]))


if __name__ == "__main__":
    unittest.main()
