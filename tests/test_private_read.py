# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_private_read.py
#  z239 - SR-TOP: XTRAPP and TRAPP2-PORT are key-only. Pins: (1) with PRIVATE_READ_TOKEN set, a raw URL into those two
#  repos becomes the GitHub API (raw media type) with the token; (2) the token never goes anywhere else - not to
#  raw.githubusercontent.com, not for TRAPP2-BOT (Bets is public) or any other repo, not to another host; (3) without the
#  token nothing changes; (4) the privacy probe never sends a credential and reads nothing (HEAD); (5) human_corrections.py
#  (the same file in all five repos) and fetch_news.py read XTRAPP this way; (6) the workflow steps that read XTRAPP get
#  the secret, and no other step does. Offline, < 1 s.
#  Run: python tests/test_private_read.py   (or python -m pytest tests/test_private_read.py -q)
# ============================================================
import io
import os
import sys
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
import private_read as pr  # noqa: E402
import human_corrections as hc  # noqa: E402

RAW = "https://raw.githubusercontent.com/TheMostLocal"
TOK = "github_pat_TEST_ONLY_not_a_real_token"


def _auth(req):
    return {k.lower(): v for k, v in req.header_items()}.get("authorization")


def test_private_repo_goes_through_the_api_with_the_token():
    env = {pr.TOKEN_ENV: TOK}
    for repo, path in pr.PRIVATE_PATHS:
        r = pr.request(f"{RAW}/{repo}/main/{path}", {"User-Agent": "t"}, env=env)
        assert r.full_url == f"https://api.github.com/repos/TheMostLocal/{repo}/contents/{path}?ref=main", r.full_url
        assert _auth(r) == f"Bearer {TOK}"
        assert {k.lower(): v for k, v in r.header_items()}["accept"] == "application/vnd.github.raw"
    r = pr.request(f"{RAW}/XTRAPP/refs/heads/main/data/xtrapp_data.json", env=env)          # the refs/heads/ form too
    assert r.full_url.endswith("/XTRAPP/contents/data/xtrapp_data.json?ref=main") and _auth(r)


def test_the_token_goes_nowhere_else():
    env = {pr.TOKEN_ENV: TOK}
    for url in (f"{RAW}/TRAPP2-BOT/main/data/bot_training_data.json",       # Bets is public (entry 22)
                f"{RAW}/TRAPP2-ANALYTICS/main/data/research_grades.json",
                f"{RAW}/TRAPP2/main/data/master.json",
                "https://example.com/TheMostLocal/XTRAPP/main/data/xtrapp_data.json",
                "https://raw.githubusercontent.com.evil.example/TheMostLocal/XTRAPP/main/x.json",
                f"{RAW}/XTRAPP/other-branch/data/xtrapp_data.json"):
        r = pr.request(url, {"User-Agent": "t"}, env=env)
        assert r.full_url == url and _auth(r) is None, url
    assert pr.private_repo(f"{RAW}/TRAPP2-BOT/main/x.json") is None and pr.private_repo(f"{RAW}/XTRAPP/main/x.json") == "XTRAPP"


def test_no_token_no_change():
    for repo, path in pr.PRIVATE_PATHS:
        url = f"{RAW}/{repo}/main/{path}"
        r = pr.request(url, {"User-Agent": "t"}, env={})
        assert r.full_url == url and _auth(r) is None
    r = pr.request(f"{RAW}/XTRAPP/main/data/xtrapp_data.json", env={pr.TOKEN_ENV: "   "})    # blank = not set
    assert r.full_url.startswith(RAW) and _auth(r) is None


def test_probe_sends_no_credential_and_reads_nothing():
    seen = []

    class Resp(io.BytesIO):
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def opener(req, timeout=None):
        seen.append(req)
        if "TRAPP2-PORT" in req.full_url:
            raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, None)
        return Resp(b"")

    os.environ[pr.TOKEN_ENV] = TOK                                          # even with the secret in the environment
    try:
        assert pr.probe_public("TheMostLocal", "XTRAPP", "data/xtrapp_data.json", opener=opener) == 200
        assert pr.probe_public("TheMostLocal", "TRAPP2-PORT", "data/portfolio_data.json", opener=opener) == 404
        assert pr.probe_public("TheMostLocal", "XTRAPP", "x.json", opener=lambda *a, **k: (_ for _ in ()).throw(OSError("down"))) is None
    finally:
        os.environ.pop(pr.TOKEN_ENV, None)
    for req in seen:
        assert req.get_method() == "HEAD" and _auth(req) is None and req.full_url.startswith(RAW + "/")
        assert not any("cookie" == k.lower() for k, _ in req.header_items())


def test_human_corrections_and_news_read_xtrapp_this_way():
    os.environ[pr.TOKEN_ENV] = TOK
    try:
        r = hc._request(hc.XTRAPP_URL, {"User-Agent": "t"})
        assert r.full_url.startswith("https://api.github.com/repos/") and r.full_url.endswith("/XTRAPP/contents/data/xtrapp_data.json?ref=main")
        assert _auth(r) == f"Bearer {TOK}"
        r = hc._request(f"{RAW}/TRAPP2-BOT/main/data/bot_training_data.json", {"User-Agent": "t"})
        assert _auth(r) is None and r.full_url.startswith(RAW)
    finally:
        os.environ.pop(pr.TOKEN_ENV, None)
    r = hc._request(hc.XTRAPP_URL, {"User-Agent": "t"})
    assert r.full_url == hc.XTRAPP_URL and _auth(r) is None
    news = (ROOT / "pipeline" / "fetch_news.py").read_text()
    assert "private_read.request(XTRAPP_URL" in news and "urllib.request.Request(XTRAPP_URL" not in news
    wrap = (ROOT / "pipeline" / "market_wrap.py").read_text()
    assert "private_read.request(url" in wrap


def test_workflows_pass_the_secret_only_where_xtrapp_is_read():
    import yaml
    want = {("analytics.yml", "Financial statements audit (z220)"), ("analytics.yml", "Apply human grades (XTRAPP)"),
            ("analytics.yml", "Pull news corpus"), ("trends.yml", "Market wrap + discrepancy checks (z216 - never fails the job)"),
            ("trends.yml", "Review's answers on new tickers, each with its book (z406 - never fails the job)"),      # z406: Review's answers
            ("sec.yml", "Financial statements audit (z220; self-test first - never blocks the commit)"),
            ("sec-bulk.yml", "Financial statements audit (self-test first - never blocks the commit)"),      # z389: it dropped the owner's values every night without it
            ("sec.yml", "People - Review's same-person answers from XTRAPP (z265; self-test first; never blocks the run)"),   # z273: z265's step
            ("news.yml", "The whole book's news into Supabase"),   # z336: fetch_news.py applies XTRAPP's human article fixes
            ("news.yml", "Tickers the news names that no book has (z376; self-test first - never fails the job)")}   # z376: Review's answers
    got = set()
    for f in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        doc = yaml.safe_load(f.read_text())
        for job in (doc.get("jobs") or {}).values():
            assert "PRIVATE_READ_TOKEN" not in str(job.get("env") or {}), f"{f.name}: job-level env exposes the token to every step"
            for st in job.get("steps") or []:
                if "PRIVATE_READ_TOKEN" in str(st.get("env") or {}):
                    assert st["env"]["PRIVATE_READ_TOKEN"] == "${{ secrets.PRIVATE_READ_TOKEN }}"
                    got.add((f.name, st.get("name")))
                assert "PRIVATE_READ_TOKEN" not in str(st.get("run") or ""), f"{f.name}: the token is never on a command line"
    assert got == want, (got ^ want)


if __name__ == "__main__":                       # plain-python runner (the workflow has no pytest)
    ok = fail = 0
    for name, fn in sorted((k, v) for k, v in dict(globals()).items() if k.startswith("test_") and callable(v)):
        try:
            fn()
            ok += 1
            print(f"PASS {name}")
        except Exception as ex:                  # noqa: BLE001
            import traceback
            fail += 1
            print(f"FAIL {name}: {type(ex).__name__} {ex}")
            traceback.print_exc(limit=3)
    print(f"\n{ok} passed, {fail} failed")
    sys.exit(1 if fail else 0)
