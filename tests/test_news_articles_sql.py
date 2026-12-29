#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_news_articles_sql.py
#
#  z336 - supabase/news_articles.sql against a scratch Postgres shaped like the project (tests/test_keep_forever_sql.py's
#  harness; a throwaway database named z336). The pipeline's upsert is run the way PostgREST runs it.
#    PG_TEST_DSN="host=localhost user=postgres ..." python tests/test_news_articles_sql.py      (skips without PG_TEST_DSN)
# ============================================================
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_keep_forever_sql as kf                                  # noqa: E402  (exits 0 itself without PG_TEST_DSN)

check, as_role, conn = kf.check, kf.as_role, kf.conn
OWNER, SQL = kf.OWNER, kf.SQL
UPSERT = ('with src as (insert into public.news_articles (id, url, headline, ticker, tickers, topics, targets, published_at, time_check) '
          'select id, url, headline, ticker, tickers, topics, targets, published_at, time_check from jsonb_to_recordset(%s) as _(id text, url text, '
          'headline text, ticker text, tickers text[], topics text[], targets jsonb, published_at timestamptz, time_check text) '
          'on conflict (id) do update set headline = excluded.headline, tickers = excluded.tickers, topics = excluded.topics, '
          'targets = excluded.targets, published_at = excluded.published_at, time_check = excluded.time_check returning 1) select count(*) from src')


def row(i, t, hours, **kw):
    return dict({"id": f"a{i}", "url": f"https://x.com/{i}", "headline": f"story {i}", "ticker": t, "tickers": [t] if t else [],
                 "topics": ["analyst"], "targets": [{"value": 350, "quote": "Wedbush raises Apple price target to $350"}],
                 "published_at": f"now-{hours}h", "time_check": "ok"}, **kw)


def main():
    import psycopg2
    admin = psycopg2.connect(kf.DSN, dbname="postgres")
    admin.autocommit = True
    admin.cursor().execute("drop database if exists z336")
    admin.cursor().execute("create database z336")
    c = conn("z336")
    cur = c.cursor()
    cur.execute(kf.BOOT)
    cur.execute("insert into auth.users values (%s)", (OWNER,))
    c.commit()
    for _ in (1, 2):
        cur = c.cursor()
        cur.execute((SQL / "news_articles.sql").read_text())
        c.commit()
    check(True, "news_articles.sql applied twice")

    ok, now = as_role(c, "postgres", sql="select now()", fetch=True)
    import datetime as dt
    t0 = now[0][0]
    rows = [row(1, "AAPL", 1), row(2, "AAPL", 3), row(3, "MSFT", 30), row(4, "", 2), row(5, "AAPL", 200)]
    for r in rows:
        r["published_at"] = (t0 - dt.timedelta(hours=float(r["published_at"][4:-1]))).isoformat()
    ok, n = as_role(c, "service_role", sql=UPSERT, args=(json.dumps(rows),), fetch=True)
    check(ok and n == [(5,)], f"the pipeline (service key) upserts ({n})")
    ok, first = as_role(c, "postgres", sql="select first_seen_at from public.news_articles where id = 'a1'", fetch=True)
    rows[0]["headline"] = "story 1 (updated)"
    ok, n = as_role(c, "service_role", sql=UPSERT, args=(json.dumps(rows[:1]),), fetch=True)
    ok, again = as_role(c, "postgres", sql="select first_seen_at, headline from public.news_articles where id = 'a1'", fetch=True)
    check(again[0][0] == first[0][0] and again[0][1] == "story 1 (updated)", "an update keeps first_seen_at")

    for who, sub, name in (("anon", None, "a visitor"), ("authenticated", OWNER, "a signed-in account")):
        ok, r = as_role(c, who, sub, sql="select count(*) from public.news_articles where published_at > now() - interval '7 days'", fetch=True)
        check(ok and r == [(4,)], f"{name} reads the news ({r})")
        ok, err = as_role(c, who, sub, sql="insert into public.news_articles (id, url, headline, published_at) values ('x', 'u', 'h', now())")
        check(not ok, f"{name} can't add a story")
        ok, err = as_role(c, who, sub, sql="update public.news_articles set headline = 'x'")
        check(not ok, f"{name} can't change one")
        ok, err = as_role(c, who, sub, sql="delete from public.news_articles")
        check(not ok, f"{name} can't delete one")
        ok, err = as_role(c, who, sub, sql="truncate public.news_articles")
        check(not ok, f"{name} can't truncate")
    ok, b = as_role(c, "anon", sql="select ticker, n24h, n7d from public.news_buzz order by ticker", fetch=True)
    check(ok and b == [("AAPL", 2, 2), ("MSFT", 0, 1)], f"news_buzz counts by ticker, 7 days ({b})")
    ok, r = as_role(c, "anon", sql="select targets->0->>'quote' from public.news_articles where id = 'a2'", fetch=True)
    check(ok and r == [("Wedbush raises Apple price target to $350",)], "the target's sentence is stored as written")
    ok, _ = as_role(c, "service_role", sql="delete from public.news_articles where published_at < now() - interval '180 days'")
    ok2, r = as_role(c, "postgres", sql="select count(*) from public.news_articles", fetch=True)
    check(ok and r == [(5,)], "the prune keeps stories inside the window (200 h is inside 180 days)")
    ok, err = as_role(c, "service_role", sql="insert into public.news_articles (id, url, headline, published_at, time_check) values ('y', 'u', 'h', now(), 'nope')")
    check(not ok, "time_check outside the list is refused")
    c.close()
    admin.cursor().execute("drop database if exists z336")
    print("ALL PASS" if not kf.FAILS else f"{len(kf.FAILS)} FAILED")
    sys.exit(1 if kf.FAILS else 0)


if __name__ == "__main__":
    main()
