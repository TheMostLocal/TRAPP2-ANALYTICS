#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_admin_feedback_sql.py
#
#  z335 - supabase/admin_feedback.sql against a scratch Postgres shaped like the live project (tests/test_keep_forever_sql.py's
#  harness; it creates and drops a database named z335 - NEVER a real project). A visitor, another account, the owner and the
#  service key each try to read, add, change, delete and truncate notes.
#    PG_TEST_DSN="host=localhost user=postgres ..." python tests/test_admin_feedback_sql.py      (skips without PG_TEST_DSN)
# ============================================================
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_keep_forever_sql as kf                                  # noqa: E402  (exits 0 itself without PG_TEST_DSN)

check, as_role, conn = kf.check, kf.as_role, kf.conn
OWNER, STRANGER, SQL = kf.OWNER, kf.STRANGER, kf.SQL
ADD = "insert into public.admin_feedback (page, category, priority, note) values ('Bets › Portfolio', 'bug', 'now', 'the chart and the card differ') returning id"


def main():
    import psycopg2
    admin = psycopg2.connect(kf.DSN, dbname="postgres")
    admin.autocommit = True
    admin.cursor().execute("drop database if exists z335")
    admin.cursor().execute("create database z335")
    c = conn("z335")
    cur = c.cursor()
    cur.execute(kf.BOOT)
    cur.execute((SQL / "portfolio_owner_only.sql").read_text())
    cur.execute("insert into auth.users values (%s), (%s)", (OWNER, STRANGER))
    cur.execute("insert into public.app_owners(user_id, note) values (%s, 'owner')", (OWNER,))
    c.commit()
    for i in (1, 2):                                                 # safe to run twice
        cur = c.cursor()
        cur.execute((SQL / "admin_feedback.sql").read_text())
        c.commit()
    check(True, "admin_feedback.sql applied twice")

    ok, rows = as_role(c, "authenticated", OWNER, sql=ADD, fetch=True)
    check(ok and rows and rows[0][0] == 1, f"the owner adds a note ({rows})")
    ok, rows = as_role(c, "authenticated", OWNER, sql="select author::text, status, page from public.admin_feedback", fetch=True)
    check(ok and rows == [(OWNER, "new", "Bets › Portfolio")], f"the owner reads it back as his, status new ({rows})")
    ok, err = as_role(c, "authenticated", OWNER, sql=f"insert into public.admin_feedback (author, page, note) values ('{STRANGER}', 'x', 'as someone else')")
    check(not ok, f"the owner can't add a note as someone else ({str(err)[:50]})")
    ok, err = as_role(c, "authenticated", OWNER, sql="insert into public.admin_feedback (page, note, status) values ('x', 'already done', 'done')")
    check(not ok, "the owner can't add a note already marked done")
    ok, err = as_role(c, "authenticated", OWNER, sql="update public.admin_feedback set status = 'done'")
    check(not ok or "UPDATE 0" in str(err) or err is None, "the owner can't change a note's status (the intake does)")
    ok, rows = as_role(c, "postgres", sql="select status from public.admin_feedback", fetch=True)
    check(rows == [("new",)], "  … it is still new")
    ok, err = as_role(c, "authenticated", OWNER, sql="delete from public.admin_feedback")
    check(not ok, "the owner can't delete a note")
    ok, err = as_role(c, "authenticated", OWNER, sql="insert into public.admin_feedback (page, category, note) values ('x', 'nonsense', 'a note')")
    check(not ok, "a category outside the list is refused")
    ok, err = as_role(c, "authenticated", OWNER, sql="insert into public.admin_feedback (page, note) values ('x', '  ')")
    check(not ok, "an empty note is refused")

    for who, sub, name in (("anon", None, "a visitor"), ("authenticated", STRANGER, "another account")):
        ok, err = as_role(c, who, sub, sql=ADD, fetch=True)
        check(not ok, f"{name} can't add a note ({str(err)[:60]})")
        ok, rows = as_role(c, who, sub, sql="select count(*) from public.admin_feedback", fetch=True)
        check((not ok) or rows == [(0,)], f"{name} reads nothing ({rows})")
        ok, err = as_role(c, who, sub, sql="truncate public.admin_feedback")
        check(not ok, f"{name} can't truncate it")

    ok, _ = as_role(c, "service_role", sql="update public.admin_feedback set status = 'filed', filed_at = now(), filed_path = 'FIX/2026-12-29-1-x.md' where id = 1")
    check(ok, "the service key files a note")
    ok, rows = as_role(c, "authenticated", OWNER, sql="select status, filed_path from public.admin_feedback", fetch=True)
    check(rows == [("filed", "FIX/2026-12-29-1-x.md")], f"the owner sees it filed ({rows})")
    # z348: the protection self-check (keep_forever.sql, read by data_health every 30 minutes) knows this table - from the day
    # it was made it reported 'authenticated may INSERT admin_feedback' as a missing protection
    cur = c.cursor()
    for f in ("theses_owner_only.sql", "keep_forever.sql"):
        cur.execute((SQL / f).read_text())
    c.commit()
    probs = lambda: [p for p in (as_role(c, "postgres", sql="select public.integrity_selfcheck()", fetch=True)[1][0][0].get("problems") or []) if "admin_feedback" in p]
    check(probs() == [], f"the self-check accepts the owner's notes ({probs()})")
    cur = c.cursor()
    cur.execute("create policy evil on public.admin_feedback for select to anon using (true)")
    c.commit()
    check(any("evil" in p for p in probs()), f"… and still reports a policy that would show them to visitors ({probs()})")
    c.close()
    admin.cursor().execute("drop database if exists z335")
    print("ALL PASS" if not kf.FAILS else f"{len(kf.FAILS)} FAILED")
    sys.exit(1 if kf.FAILS else 0)


if __name__ == "__main__":
    main()
