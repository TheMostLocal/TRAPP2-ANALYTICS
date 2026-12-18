# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_t21_mirror.py           run: python tests/test_t21_mirror.py
#  z211 - t21_mirror.install(): a TRAPP2-1 raw URL opened anywhere in the process tries the local runner's mirror first,
#  then GitHub, exactly as before. Covers: routing, no credentials to the mirror, the query dropped, GitHub's own error
#  when neither has it, other URLs / POSTs untouched, the contents-API listing from the manifest, the per-process cache,
#  gzip, the off switch, idempotence, the history guard (egress); data_health dating TRAPP2-1 by the manifest; the
#  patterns' quad history over HTTP.
#  (The same t21_mirror.py ships to TRAPP2-QUANT, TRAPP2-CREDIT and TRAPP2-OPTIONS.)
# ============================================================
import gzip
import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
import urllib.response
import email.message
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import t21_mirror as t21  # noqa: E402

M = "https://gixshznhazbnsnwzmyrr.supabase.co/storage/v1/object/public/mirror/TRAPP2-1/main/"
G = "https://raw.githubusercontent.com/TheMostLocal/TRAPP2-1/main/"
VECTORS = {"data/history/^GSPC.json": "data/history/(5E)GSPC.json", "data/fx/rates.json": "data/fx/rates.json",
           "data/history/DX=F.json": "data/history/DX=F.json", "data/a (b).json": "data/a(20)(28)b).json",
           "data/é.json": "data/(C3A9).json", "data/x%y?z#w.json": "data/x(25)y(3F)z(23)w.json"}
MANIFEST = {"files": [{"path": "data/macro/DGS10.json", "size": 10, "sha256": "a", "t": "2026-11-30T15:00:00Z"},
                      {"path": "data/macro/quad.json", "size": 5, "sha256": "b", "t": "2026-11-30T14:15:00Z"},
                      {"path": "data/macro/sub/x.json", "size": 1, "sha256": "c", "t": "2026-11-30T14:00:00Z"},
                      {"path": "data/fx/rates.json", "size": 4, "sha256": "d", "t": "2026-11-30T15:32:00Z"}]}


def resp(url, body, gz=False):
    msg = email.message.Message()
    if gz:
        msg["Content-Encoding"] = "gzip"
        body = gzip.compress(body)
    return urllib.response.addinfourl(io.BytesIO(body), msg, url, 200)


class Net:
    """The 'real' urlopen under the wrapper: url -> bytes | int (HTTP error) | Exception."""

    def __init__(self, table, gz=()):
        self.table, self.gz, self.seen = table, set(gz), []

    def __call__(self, req, data=None, timeout=None, *a, **k):
        url = req.full_url if isinstance(req, urllib.request.Request) else str(req)
        hdrs = dict(req.header_items()) if isinstance(req, urllib.request.Request) else {}
        self.seen.append((url, hdrs))
        v = self.table.get(url, 404)
        if isinstance(v, Exception):
            raise v
        if isinstance(v, int):
            raise urllib.error.HTTPError(url, v, "Not Found", {}, io.BytesIO(b"{}"))
        return resp(url, v, url in self.gz)


class Base(unittest.TestCase):
    def setUp(self):
        self._open = urllib.request.urlopen
        self._env = {k: os.environ.get(k) for k in ("RUNNER_TEMP", "T21_MIRROR", "T21_HISTORY")}
        os.environ["RUNNER_TEMP"] = tempfile.mkdtemp()
        os.environ.pop("T21_MIRROR", None)
        os.environ.pop("T21_HISTORY", None)
        for k in t21.STATS:
            t21.STATS[k] = 0
        t21._manifest.update(t=0.0, files=None, fail_t=0.0)

    def tearDown(self):
        t21.uninstall()
        urllib.request.urlopen = self._open
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def net(self, table, gz=()):
        n = Net(table, gz)
        urllib.request.urlopen = n
        self.assertTrue(t21.install())
        return n

    def get(self, url, **headers):
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=10) as r:
            return r.read()


class Rule(Base):
    def test_vectors_and_candidates(self):
        for a, b in VECTORS.items():
            self.assertEqual(t21.mirror_key(a), b)
        self.assertEqual(t21.candidates(G + "data/history/%5EGSPC.json?_=5")[0], M + "data/history/(5E)GSPC.json")
        self.assertEqual(t21.candidates("https://raw.githubusercontent.com/TheMostLocal/TRAPP2/main/data/master.json"),
                         ["https://raw.githubusercontent.com/TheMostLocal/TRAPP2/main/data/master.json"])


class Wrapper(Base):
    def test_mirror_first_no_token_no_query(self):
        n = self.net({M + "data/fx/rates.json": b'{"EUR":1.1}'})
        self.assertEqual(self.get(G + "data/fx/rates.json?_=123", Authorization="Bearer ghp_SECRET", Cookie="x=1"), b'{"EUR":1.1}')
        self.assertEqual([u for u, _ in n.seen], [M + "data/fx/rates.json"])
        self.assertNotIn("Authorization", n.seen[0][1])
        self.assertNotIn("Cookie", n.seen[0][1])

    def test_github_when_the_mirror_misses_and_githubs_own_error(self):
        n = self.net({M + "data/a.json": 400, G + "data/a.json": b"[1]"})
        self.assertEqual(self.get(G + "data/a.json"), b"[1]")
        self.net({M + "data/b.json": urllib.error.URLError("offline")})
        with self.assertRaises(urllib.error.HTTPError) as cm:              # neither: GitHub's 404, as before
            self.get(G + "data/b.json")
        self.assertEqual(cm.exception.code, 404)
        self.assertEqual((t21.STATS["github"], t21.STATS["missing"]), (1, 1))

    def test_other_urls_and_posts_untouched(self):
        other = "https://raw.githubusercontent.com/TheMostLocal/TRAPP2/main/data/master.json"
        n = self.net({other: b"{}", G + "data/x.json": b"{}"})
        self.get(other)
        with urllib.request.urlopen(urllib.request.Request(G + "data/x.json", data=b"{}", method="POST")) as r:
            r.read()
        self.assertEqual([u for u, _ in n.seen], [other, G + "data/x.json"])

    def test_contents_api_from_the_manifest(self):
        n = self.net({M + "data/_runner/manifest.json": json.dumps(MANIFEST).encode(), M + "data/macro/DGS10.json": b'{"ok":1}'})
        with urllib.request.urlopen("https://api.github.com/repos/TheMostLocal/TRAPP2-1/contents/data/macro") as r:
            listing = json.loads(r.read())
        self.assertEqual([(x["name"], x["type"]) for x in listing], [("DGS10.json", "file"), ("quad.json", "file"), ("sub", "dir")])
        self.assertEqual(self.get(listing[0]["download_url"]), b'{"ok":1}')         # the download goes to the mirror too
        self.assertEqual(t21.manifest_times()["data/fx/rates.json"], "2026-11-30T15:32:00Z")
        self.assertEqual(sum(1 for u, _ in n.seen if u.endswith("manifest.json")), 1)    # read once per 5 min

    def test_cache_and_gzip(self):
        h = M + "data/history/SPY.json"
        n = self.net({h: b"[[1,2]]", M + "data/fx/rates.json": b"{}"}, gz=[h])
        self.assertEqual(self.get(G + "data/history/SPY.json", **{"Accept-Encoding": "gzip"}), b"[[1,2]]")
        self.assertEqual(self.get(G + "data/history/SPY.json"), b"[[1,2]]")         # this process's cache
        self.get(G + "data/fx/rates.json")
        self.get(G + "data/fx/rates.json")                                           # FX: never cached
        self.assertEqual([u for u, _ in n.seen if not u.endswith("manifest.json")], [h, M + "data/fx/rates.json", M + "data/fx/rates.json"])
        self.assertEqual(t21.STATS["cached"], 1)
        self.assertLessEqual(sum(1 for u, _ in n.seen if u.endswith("manifest.json")), 1)   # unreadable: asked once

    def test_z218_cache_dropped_when_the_runner_republished(self):
        import time as _time
        h = M + "data/history/(5E)GSPC.json"
        table = {h: b'[{"date":"2026-12-10","close":7046.57}]'}
        n = self.net(table)
        self.assertIn(b"12-10", self.get(G + "data/history/%5EGSPC.json"))
        cache = t21._cache_path(h)
        old = _time.time() - 3600                                  # cached an hour ago
        os.utime(cache, (old, old))
        # the runner republished 30 min ago (after the copy was cached): the mirror's copy is read again
        man = {"files": [{"path": "data/history/^GSPC.json", "t": _time.strftime("%Y-%m-%dT%H:%M:%SZ", _time.gmtime(_time.time() - 1800))}]}
        table[M + "data/_runner/manifest.json"] = json.dumps(man).encode()
        table[h] = b'[{"date":"2026-12-16","close":6974.08}]'
        t21._manifest.update(t=0.0, files=None, fail_t=0.0)
        self.assertIn(b"12-16", self.get(G + "data/history/%5EGSPC.json"))
        self.assertIn(b"12-16", open(cache, "rb").read())          # and the cache holds the new copy
        # unchanged since it was cached (manifest time before the cache's): the cached copy, no new read
        seen = len([u for u, _ in n.seen if u == h])
        self.assertIn(b"12-16", self.get(G + "data/history/%5EGSPC.json"))
        self.assertEqual(len([u for u, _ in n.seen if u == h]), seen)
        # fetch_json (the module's own reader) applies the same rule; epoch-second manifest times too
        os.utime(cache, (old, old))
        man["files"][0]["t"] = int(_time.time() - 60)
        table[M + "data/_runner/manifest.json"] = json.dumps(man).encode()
        table[h] = b'[{"date":"2026-12-17","close":7196.60}]'
        t21._manifest.update(t=0.0, files=None, fail_t=0.0)
        self.assertEqual(t21.fetch_json(G + "data/history/%5EGSPC.json")[0]["date"], "2026-12-17")

    def test_z218_parse_t(self):
        self.assertEqual(t21._parse_t("1970-01-01T00:01:40Z"), 100.0)
        self.assertEqual(t21._parse_t(100), 100.0)
        self.assertEqual(t21._parse_t(100000), 100000.0)
        self.assertEqual(t21._parse_t(1765000000000), 1765000000.0)
        self.assertIsNone(t21._parse_t("nope"))
        self.assertFalse(t21._runner_changed(None, 0))

    def test_gzip_asked_decoded_and_the_callers_agent_kept(self):
        n = self.net({M + "data/fx/rates.json": b'{"EUR":1.1}'}, gz=[M + "data/fx/rates.json"])
        self.assertEqual(self.get(G + "data/fx/rates.json"), b'{"EUR":1.1}')                   # plain bytes back
        self.assertEqual(self.get(G + "data/fx/rates.json", **{"Accept-Encoding": "identity", "User-Agent": "x/1"}),
                         b'{"EUR":1.1}')
        self.assertEqual([h.get("Accept-encoding") for _, h in n.seen], ["gzip", "gzip"])
        self.assertEqual([h.get("User-agent") for _, h in n.seen], ["valuatio", "x/1"])

    def test_history_guard(self):
        n = self.net({M + "data/history/(5E)GSPC.json": b"[1]", M + "data/history/(5E)HSI.json": b"[2]",
                      M + "data/history/SPY.json": b"[3]"})
        self.assertEqual(self.get(G + "data/history/%5EGSPC.json"), b"[1]")                  # a benchmark: the mirror
        with self.assertRaises(urllib.error.HTTPError) as cm:                                 # a bulk read: GitHub's 404
            self.get(G + "data/history/%5EHSI.json")
        self.assertEqual(cm.exception.code, 404)
        self.assertNotIn(M + "data/history/(5E)HSI.json", [u for u, _ in n.seen])
        self.assertEqual((t21.STATS["held"], t21.STATS["missing"], t21.STATS["mirror"]), (1, 0, 1))
        self.assertIsNone(t21.fetch_json(G + "data/history/%5EHSI.json"))                     # the explicit reader too
        self.assertEqual(t21.STATS["held"], 2)
        os.environ["T21_HISTORY"] = "all"
        self.assertEqual(self.get(G + "data/history/%5EHSI.json"), b"[2]")
        os.environ["T21_HISTORY"] = "^hsi"
        self.assertEqual(t21.fetch_json(G + "data/history/%5EHSI.json"), [2])
        self.assertEqual(t21.candidates(G + "data/history/SPY.json"), [G + "data/history/SPY.json"])
        self.assertTrue(t21.allowed(G + "data/fx/rates.json"))                               # only history is guarded

    def test_off_switch_and_idempotent(self):
        os.environ["T21_MIRROR"] = "off"
        before = urllib.request.urlopen
        self.assertFalse(t21.install())
        self.assertIs(urllib.request.urlopen, before)
        os.environ.pop("T21_MIRROR")
        n = Net({})
        urllib.request.urlopen = n
        self.assertTrue(t21.install())
        w = urllib.request.urlopen
        self.assertTrue(t21.install())
        self.assertIs(urllib.request.urlopen, w)
        t21.uninstall()
        self.assertIs(urllib.request.urlopen, n)


class Readers(Base):
    def test_data_health_dates_trapp2_1_by_the_manifest(self):
        import importlib
        n = self.net({M + "data/_runner/manifest.json": json.dumps(MANIFEST).encode(),
                      M + "data/_runner/status.json": json.dumps({"updatedAt": "2026-11-30T15:40:00Z"}).encode()})
        dh = importlib.import_module("data_health")
        times = dh.runner_times()
        self.assertEqual(times["data/macro/quad.json"], "2026-11-30T14:15:00Z")
        self.assertTrue(any(c[2] == "data/_runner/status.json" for c in dh.CHECKS))
        self.assertGreaterEqual(len(n.seen), 1)

    def test_patterns_quad_history_over_http(self):
        import importlib
        doc = {"knownLagMonths": 3, "rows": [{"date": "2026-01-31", "quad": "Q2"}, {"date": "2026-02-28", "quad": "Q3"}]}
        self.net({M + "data/macro/quad_history_full.json": json.dumps(doc).encode()})
        sp = importlib.import_module("scan_patterns")
        old = sp.BOOKS
        sp.BOOKS = ["/nonexistent/TRAPP2-1"]
        try:
            known, lag = sp.load_quad_history()
        finally:
            sp.BOOKS = old
        self.assertEqual((known, lag), ({"2026-04": "Q2", "2026-05": "Q3"}, 3))


if __name__ == "__main__":
    unittest.main(verbosity=2)
