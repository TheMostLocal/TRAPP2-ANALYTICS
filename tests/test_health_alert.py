#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_health_alert.py
#
#  z259 (#23 item 4) - pipeline/health_alert.py against a faked GitHub API (stdlib only, no network):
#    python tests/test_health_alert.py
#  An issue only after two checks in a row, never twice, closed with a comment when the book reads again, nothing on a
#  pass where every GitHub repo was dark, pull requests ignored, the switch off, and main() never failing.
# ============================================================
import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import health_alert as ha                                          # noqa: E402

REPO = "TheMostLocal/TRAPP2-ANALYTICS"


class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeGitHub:
    def __init__(self, issues=(), fail=None):
        self.issues = [dict(i) for i in issues]
        self.calls = []
        self.fail = fail

    def __call__(self, req, timeout=None):
        body = json.loads(req.data.decode()) if req.data else None
        path = req.full_url.replace(ha.API, "")
        self.calls.append((req.get_method(), path, body))
        if self.fail:
            raise self.fail
        assert req.get_header("Authorization") == "Bearer tok"
        if req.get_method() == "GET":
            return Resp(json.dumps([i for i in self.issues if i.get("state", "open") == "open"]).encode())
        if req.get_method() == "POST" and path.endswith("/issues"):
            n = 100 + len(self.issues)
            self.issues.append({"number": n, "title": body["title"], "state": "open"})
            return Resp(json.dumps({"number": n}).encode())
        if req.get_method() == "PATCH":
            n = int(path.rsplit("/", 1)[1])
            for i in self.issues:
                if i["number"] == n:
                    i["state"] = body["state"]
            return Resp(b"{}")
        return Resp(b"{}")


def health(*books, github_down=False):
    return {"asOf": "2026-12-22T21:49:00Z", "alertPasses": 2, "githubDown": github_down,
            "booksDown": [{"repo": r, "files": 2, "since": "2026-12-22T21:19:00Z", "passes": p, "why": "GitHub has disabled the repo",
                           "feedsBot": True} for r, p in books],
            "checks": [{"name": f"{r} - the whole book", "repo": r, "rule": "book", "status": "missing", "note": f"note for {r}"}
                       for r, _ in books]}


class Alert(unittest.TestCase):
    def run_alert(self, h, gh):
        return ha.run(h, "tok", REPO, now="2026-12-22T21:50:00Z", opener=gh, log=lambda *a: None)

    def test_first_check_waits(self):
        gh = FakeGitHub()
        self.assertEqual(self.run_alert(health(("TRAPP2-3", 1)), gh), [])
        self.assertEqual([c[0] for c in gh.calls], ["GET"])

    def test_second_check_opens_one_issue(self):
        gh = FakeGitHub()
        self.assertEqual(self.run_alert(health(("TRAPP2-3", 2)), gh), [("open", "TRAPP2-3", 100)])
        post = [c for c in gh.calls if c[0] == "POST"][0]
        self.assertEqual((post[1], post[2]["title"]), (f"/repos/{REPO}/issues", "Data health: TRAPP2-3 is unreadable"))
        b = post[2]["body"]
        self.assertIn("**TRAPP2-3 reads nothing.** Every file the Data health loop reads from it (2 file(s)) has answered "
                      "'not found' since Tue 12-22 16:19 ET - 2 checks in a row", b)
        self.assertIn("**Why (GitHub):** GitHub has disabled the repo", b)
        self.assertIn("**The loop's note:** note for TRAPP2-3", b)
        self.assertIn("This issue closes itself when TRAPP2-3 reads again.", b)

    def test_never_twice(self):
        gh = FakeGitHub([{"number": 7, "title": "Data health: TRAPP2-3 is unreadable"}])
        self.assertEqual(self.run_alert(health(("TRAPP2-3", 5)), gh), [])
        self.assertEqual([c[0] for c in gh.calls], ["GET"])

    def test_closes_when_the_book_reads_again(self):
        gh = FakeGitHub([{"number": 7, "title": "Data health: TRAPP2-3 is unreadable"},
                         {"number": 8, "title": "Data health: TRAPP2-2 is unreadable", "pull_request": {}},   # a PR: left alone
                         {"number": 9, "title": "Something else"}])
        self.assertEqual(self.run_alert(health(), gh), [("close", "TRAPP2-3", 7)])
        self.assertEqual([(m, p) for m, p, _ in gh.calls[1:]],
                         [("POST", f"/repos/{REPO}/issues/7/comments"), ("PATCH", f"/repos/{REPO}/issues/7")])
        self.assertIn("TRAPP2-3 reads again (Tue 12-22 16:49 ET)", gh.calls[1][2]["body"])
        self.assertEqual(gh.calls[2][2], {"state": "closed", "state_reason": "completed"})

    def test_github_down_closes_nothing_opens_nothing(self):
        gh = FakeGitHub([{"number": 7, "title": "Data health: TRAPP2-3 is unreadable"}])
        self.assertEqual(self.run_alert(health(github_down=True), gh), [])
        self.assertEqual([c[0] for c in gh.calls], ["GET"])

    def test_one_open_one_waiting(self):
        gh = FakeGitHub()
        self.assertEqual(self.run_alert(health(("TRAPP2-3", 3), ("TRAPP2-CREDIT", 1)), gh), [("open", "TRAPP2-3", 100)])

    def test_title_round_trip(self):
        self.assertEqual(ha.book_of(ha.title("TRAPP2-1")), "TRAPP2-1")
        self.assertIsNone(ha.book_of("Data health: weekly note"))


class Main(unittest.TestCase):
    def main_with(self, h, env, opener=None):
        p = Path(tempfile.mkdtemp()) / "health.json"
        if h is not None:
            p.write_text(json.dumps(h))
        saved = (ha.HEALTH, ha.urllib.request.urlopen, {k: os.environ.get(k) for k in ("HEALTH_ALERT", "GH_TOKEN", "GITHUB_TOKEN")})
        ha.HEALTH = p
        if opener:
            ha.urllib.request.urlopen = opener
        for k in ("HEALTH_ALERT", "GH_TOKEN", "GITHUB_TOKEN"):
            os.environ.pop(k, None)
        os.environ.update(env)
        buf = io.StringIO()
        try:
            with redirect_stdout(buf):
                rc = ha.main()
        finally:
            ha.HEALTH, ha.urllib.request.urlopen = saved[0], saved[1]
            for k, v in saved[2].items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        return rc, buf.getvalue()

    def test_off(self):
        self.assertEqual(self.main_with(health(("TRAPP2-3", 2)), {"HEALTH_ALERT": "off", "GH_TOKEN": "tok"}),
                         (0, "[health-alert] off (HEALTH_ALERT)\n"))

    def test_no_token_warns_only_when_a_book_is_dark(self):
        self.assertEqual(self.main_with(health(), {}), (0, ""))
        rc, out = self.main_with(health(("TRAPP2-3", 2)), {})
        self.assertEqual(rc, 0)
        self.assertIn("a book is dark but there is no GH_TOKEN", out)

    def test_api_refused_never_fails(self):
        err = urllib.error.HTTPError("u", 403, "Forbidden", {}, io.BytesIO(b""))
        rc, out = self.main_with(health(("TRAPP2-3", 2)), {"GH_TOKEN": "tok"}, FakeGitHub(fail=err))
        self.assertEqual(rc, 0)
        self.assertIn("GitHub API HTTP 403 - no alert change this pass (does health.yml grant issues: write?", out)

    def test_unreadable_file_never_fails(self):
        rc, out = self.main_with(None, {"GH_TOKEN": "tok"})
        self.assertEqual(rc, 0)
        self.assertIn("data/health.json not read", out)

    def test_end_to_end_opens(self):
        gh = FakeGitHub()
        rc, out = self.main_with(health(("TRAPP2-3", 2)), {"GH_TOKEN": "tok"}, gh)
        self.assertEqual((rc, out.strip()), (0, "[health-alert] opened #100 - Data health: TRAPP2-3 is unreadable"))


if __name__ == "__main__":
    unittest.main(verbosity=1)
