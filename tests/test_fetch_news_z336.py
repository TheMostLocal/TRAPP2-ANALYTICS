#!/usr/bin/env python3
"""TRAPP2-ANALYTICS / tests/test_fetch_news_z336.py - z336: fetch_news.py end to end with a stand-in yfinance and Supabase:
the whole book with --all, the fetch pool keeps the book's order, every article enriched, rows upserted then old ones
pruned, a missing table is a warning (exit 0), and the default run still writes latest.json with no Supabase calls.
    python3 tests/test_fetch_news_z336.py"""
import io
import json
import os
import sys
import tempfile
import types
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
NEWS = {
    "AAPL": [{"content": {"title": "Wedbush raises Apple price target to $350 from $325, keeps Outperform", "summary": "By Jane Roe NEW YORK (Reuters) - Apple (NASDAQ: AAPL) shares rose.",
                          "pubDate": "2026-12-29T14:00:00Z", "provider": {"displayName": "Reuters"}, "canonicalUrl": {"url": "https://x.com/aapl-1?utm_source=a"},
                          "finance": {"stockTickers": [{"symbol": "AAPL"}, {"symbol": "MSFT"}]}}}],
    "MSFT": [{"content": {"title": "Microsoft unveils Copilot Vision for Windows", "summary": "Microsoft launched it today.", "pubDate": "2026-12-29T13:00:00Z",
                          "provider": {"displayName": "Yahoo Finance"}, "canonicalUrl": {"url": "https://x.com/msft-1"}}}],
    "COST": [{"content": {"title": "Costco Wholesale named one of the World's Most Admired Companies", "summary": "", "pubDate": "2026-12-29T12:00:00Z",
                          "provider": {"displayName": "PR Newswire"}, "canonicalUrl": {"url": "https://x.com/award-1"}}}],
    "NVDA": [{"content": {"title": "Costco Wholesale named one of the World's Most Admired Companies", "summary": "", "pubDate": "2026-12-29T12:00:00Z",
                          "provider": {"displayName": "PR Newswire"}, "canonicalUrl": {"url": "https://x.com/award-2"}}}],
}
fake = types.ModuleType("yfinance")
fake.Ticker = lambda t: types.SimpleNamespace(news=NEWS.get(t, []))
sys.modules["yfinance"] = fake
import fetch_news as fn                                                         # noqa: E402

FAILS = []


def check(cond, label):
    print(("  ok   " if cond else "  FAIL ") + label)
    if not cond:
        FAILS.append(label)


def main():
    calls = []
    fn.load_universe = lambda whole=False: (["NVDA", "AAPL", "MSFT", "COST"] + (["ZZZ1", "ZZZ2"] if whole else []),
                                            {"NVDA": ["NVIDIA"], "AAPL": ["APPLE"], "MSFT": ["MICROSOFT"], "COST": ["COSTCO", "WHOLESALE"]})
    fn.apply_xtrapp_fixes = lambda items: (items, {"loaded": 0, "retagged": 0, "untagged": 0, "dropped": 0, "edited": 0, "error": None})
    fn.SLEEP = 0
    fn.RSS_FALLBACK = False                 # no network in a test
    fn._sb = lambda method, path, body=None, prefer=None: calls.append((method, path, body, prefer)) or b""
    with tempfile.TemporaryDirectory() as d:
        fn.OUT = Path(d) / "latest.json"
        os.environ.update(SUPABASE_URL="https://p.supabase.co/rest/v1/", SUPABASE_SERVICE_ROLE="svc")
        rc = fn.main(["--all", "--supabase", "--no-latest", "--workers", "3"])
        check(rc == 0 and not fn.OUT.exists(), "--all --supabase --no-latest: exit 0, no latest.json")
        posts = [c for c in calls if c[0] == "POST"]
        rows = [r for c in posts for r in c[2]]
        check(len(posts) == 1 and posts[0][1] == "/rest/v1/news_articles?on_conflict=id" and posts[0][3].startswith("resolution=merge-duplicates"), "one upsert into news_articles")
        by = {r["url"]: r for r in rows}
        a = by.get("https://x.com/aapl-1?utm_source=a")
        check(a and a["ticker"] == "AAPL" and a["author"] == "Jane Roe" and a["targets"][0]["value"] == 350 and a["targets"][0]["by"]["firm"] == "Wedbush"
              and a["tickers"][:2] == ["AAPL", "MSFT"] and "analyst" in a["topics"] and a["time_check"] == "ok" and a["published_at"] == "2026-12-29T14:00:00Z",
              f"AAPL row enriched ({a and (a['tickers'], a['topics'])})")
        m = by.get("https://x.com/msft-1")
        check(m and m["product"] == "Copilot Vision for Windows" and "product" in m["topics"], f"product read ({m and m['product']})")
        w = by.get("https://x.com/award-2")
        check(w and w["ticker"] == "COST" and w["award_of"] == "COST", f"the award fetched under NVDA is paired with Costco ({w and w['ticker']})")
        check(len({r['id'] for r in rows}) == len(rows) == 4, "one row per story")
        dels = [c for c in calls if c[0] == "DELETE"]
        check(len(dels) == 1 and dels[0][1].startswith("/rest/v1/news_articles?published_at=lt.") and fn._sb_creds() == ("https://p.supabase.co", "svc"), "old rows pruned; the URL's /rest/v1 suffix tolerated")

        # z342: stored rows filed before the evidence rule are re-scored once and stamped
        pages = [[{"id": "r1", "url": "https://x.com/o", "headline": "Oracle Will Be Hit By Tax Loss Selling", "summary": "", "ticker": "AAPL", "tickers": ["AAPL", "MSFT"],
                   "suggested": "AAPL", "confident": True, "published_at": "2026-12-28T10:00:00Z", "via": "yfinance"},
                  {"id": "r2", "url": "https://x.com/m", "headline": "Microsoft (MSFT) climbs", "summary": "", "ticker": "MSFT", "tickers": ["MSFT"],
                   "suggested": "MSFT", "confident": True, "published_at": "2026-12-28T11:00:00Z", "via": None}], []]
        got = []
        def store(method, path, body=None, prefer=None):
            got.append((method, path, body))
            return json.dumps(pages.pop(0) if method == "GET" and pages else []).encode() if method == "GET" else b""
        fn._sb = store
        read, changed = fn.rescore_store({"AAPL", "MSFT", "NVDA", "COST"}, {"AAPL": ["APPLE"], "MSFT": ["MICROSOFT"]})
        w = [r for m, p, b in got if m == "POST" for r in b]
        check(read == 2 and changed == 1, f"re-scored 2, changed 1 ({read}, {changed})")
        check(w[0]["ticker"] == "" and w[0]["confident"] is False and w[0]["via"] == "yfinance·v2", f"Oracle (not in the book) under AAPL: no ticker claimed ({w[0]['ticker']!r})")
        check(w[1]["ticker"] == "MSFT" and w[1]["via"] == "pipeline·v2" and "via.not.like.*v2" in got[0][1], "the right row kept and stamped; only unstamped rows are read")

        # the table isn't there yet: a warning, the run still succeeds
        def missing(*a, **k):
            raise urllib.error.HTTPError("u", 404, "nf", {}, io.BytesIO(b'{"code":"PGRST205"}'))
        fn._sb = missing
        out = io.StringIO(); old = sys.stdout; sys.stdout = out
        try:
            rc = fn.main(["--all", "--supabase", "--no-latest"])
        finally:
            sys.stdout = old
        check(rc == 0 and "apply supabase/news_articles.sql" in out.getvalue(), "no table yet: says so, exit 0")

        # the default run (analytics.yml): latest.json written with the new fields, no Supabase calls
        calls.clear(); fn._sb = lambda *a, **k: calls.append(a) or b""
        rc = fn.main([])
        j = json.loads(fn.OUT.read_text())
        it = {x["url"]: x for x in j["items"]}
        check(rc == 0 and not calls and j["count"] == 4 and it["https://x.com/aapl-1?utm_source=a"]["targets"][0]["quote"].startswith("Wedbush raises"),
              "the default run writes latest.json with the targets, and pushes nothing")
        check([x["datetime"] for x in j["items"]] == sorted((x["datetime"] for x in j["items"]), reverse=True), "newest first")
    print("ALL PASS" if not FAILS else f"{len(FAILS)} FAILED")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
