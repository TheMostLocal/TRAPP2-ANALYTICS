#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_theses_owner_only_sql.py
#
#  z318 - supabase/theses_owner_only.sql and its way back, against a scratch Postgres (16+) shaped like the live PORT +
#  ANALYTICS project. Four callers - a visitor (the public anon key), another signed-in account, the owner, the
#  pipelines' service key - each try to read, add, change, rename and delete a thesis, a call and a macro row, before the
#  change, after it, after the way back, and after it again. Requests run the way PostgREST runs them (SET LOCAL ROLE +
#  request.jwt.claims; its upsert statement for the app's Prefer: resolution=merge-duplicates).
#  Uses tests/test_keep_forever_sql.py's harness: a throwaway server and psycopg2; it creates (and drops) a database
#  named z318 - NEVER a real project. The rows are made up.
#    PG_TEST_DSN="host=localhost user=postgres password=..." python tests/test_theses_owner_only_sql.py
#  Without PG_TEST_DSN it skips (exit 0). 2026-12-26: 136 / 136 on Postgres 16.
# ============================================================
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_keep_forever_sql as kf                                  # noqa: E402  (exits 0 itself without PG_TEST_DSN)

check, as_role, selfcheck = kf.check, kf.as_role, kf.selfcheck
OWNER, STRANGER, SQL = kf.OWNER, kf.STRANGER, kf.SQL
VISITOR, OTHER, HIM, PIPE = ("anon", None), ("authenticated", STRANGER), ("authenticated", OWNER), ("service_role", None)
WHO = {VISITOR: "a visitor", OTHER: "another signed-in account", HIM: "the owner", PIPE: "the service key"}

THESIS = {"id": "t1", "ticker": "AAA", "strike": 10, "probTimeline": [1, 2], "snapshots": [{"at": "a"}]}
CALL = {"id": "c1", "ticker": "AAA", "source": "Some Bank", "direction": "bullish", "date": "2026-12-01"}
# Collin, 12-26 1441 ET: "lock mine but not the ones made by analysts or banks" - theses and his own calls are his, a bank's call is public
HIS = {"probability:AAA": THESIS, "probability:BBB": dict(THESIS, id="t2", ticker="BBB"),
       "probability:DDD": dict(THESIS, id="t4", ticker="DDD", source="import", sourceAuthor="imported", sourceText="AAA to 10"),
       "call:mine": dict(CALL, id="mine", source="Me"), "call:mine2": dict(CALL, id="mine2", source=" me "),
       "call:nosource": {k: v for k, v in CALL.items() if k != "source"}, "call:blank": dict(CALL, id="blank", source=""),
       "call:junk": "text", "calls:leaderboard:year": [{"source": "Some Bank", "n": 1}, {"source": "Me", "n": 1}],
       "calls:leaderboard:odd": {"source": "Some Bank"}, "calls:leaderboard:unsourced": [{"n": 1}]}
SHOWN = {"macro:cpi": {"v": 1}, "regime:current": {"r": "neutral"}, "call:c1": CALL, "call:c2": dict(CALL, id="c2", source="Meridian Research"),
         "calls:leaderboard:all": [{"source": "Some Bank", "n": 1}], "calls:leaderboard:month": []}
SEED = {**HIS, **SHOWN}
PUBLIC = set(SHOWN)


def upsert(c, who, rows):
    """The app's push: POST /analytics_kv?on_conflict=key, Prefer: resolution=merge-duplicates,return=minimal."""
    sql = ('with src as (insert into public.analytics_kv ("key", "updated_at", "value") '
           'select "key", now(), "value" from jsonb_to_recordset(%s) as _("key" text, "value" jsonb) '
           'on conflict ("key") do update set "key" = excluded."key", "updated_at" = excluded."updated_at", '
           '"value" = excluded."value" returning 1) select count(*) from src')
    return as_role(c, who[0], who[1], sql=sql, args=(json.dumps([{"key": k, "value": v} for k, v in rows.items()]),), fetch=True)


def keys(c, who):
    ok, rows = as_role(c, who[0], who[1], sql="select key from public.analytics_kv", fetch=True)
    return {r[0] for r in rows} if ok else rows


def table(c):
    ok, rows = as_role(c, "postgres", sql="select key, value from public.analytics_kv order by key", fetch=True)
    return dict(rows)


def apply(c, *names):
    cur = c.cursor()
    cur.execute("\n".join((SQL / n).read_text() for n in names))     # one transaction, as a migration runs
    c.commit()


def refused(c, who, what, sql, args=None):
    """The statement errors, or runs and touches nothing: either way the table is as it was."""
    before = table(c)
    ok, err = as_role(c, who[0], who[1], sql=sql, args=args)
    check(table(c) == before, f"{WHO[who]} can't {what} ({'0 rows' if ok else err[:52]})")


def open_state(c, label):
    print(f"{label}: open to everyone")
    for who in (VISITOR, OTHER, HIM):
        check(keys(c, who) == set(SEED), f"{WHO[who]} reads every row")
    ok, _ = upsert(c, VISITOR, {"probability:AAA": dict(THESIS, strike=99)})
    check(ok and table(c)["probability:AAA"]["strike"] == 99, "a visitor rewrites one of his theses")
    as_role(c, "postgres", sql="update public.analytics_kv set value = %s where key = 'probability:AAA'", args=(json.dumps(THESIS),))


def locked_state(c, label):
    print(f"{label}: his rows are his alone")
    seed = table(c)
    for who in (VISITOR, OTHER):
        check(keys(c, who) == PUBLIC, f"{WHO[who]} reads the {len(PUBLIC)} public rows and none of his {len(HIS)}")
        ok, rows = as_role(c, who[0], who[1], sql="select count(*) from public.analytics_kv where key like 'probability:%%' or value ->> 'source' ilike '%%me ' or value ->> 'source' = 'Me' or value::text like '%%probTimeline%%'", fetch=True)
        check(ok and rows == [(0,)], f"{WHO[who]} finds nothing by asking for his rows by name or by content")
        check(not upsert(c, who, {"probability:AAA": dict(THESIS, strike=99)})[0], f"{WHO[who]}'s push over a thesis is refused")
        check(not upsert(c, who, {"probability:NEW": THESIS})[0], f"{WHO[who]}'s push of a new thesis is refused")
        check(not upsert(c, who, {"call:c1": dict(CALL, direction="bearish")})[0], f"{WHO[who]}'s push over a bank's call is refused (it reads it, no more)")
        check(not upsert(c, who, {"call:mine": dict(CALL, source="Some Bank")})[0], f"{WHO[who]} can't make his own call public by renaming its source")
        refused(c, who, "change a thesis", "update public.analytics_kv set value = '{}' where key = 'probability:AAA'")
        refused(c, who, "change every row", "update public.analytics_kv set value = '{}'")
        refused(c, who, "rename a thesis out of sight", "update public.analytics_kv set key = 'macro:x' where key = 'probability:AAA'")
        refused(c, who, "add a macro row", "insert into public.analytics_kv(key, value) values ('macro:x', '{}')")
        refused(c, who, "delete a row", "delete from public.analytics_kv")
        refused(c, who, "empty the table", "truncate public.analytics_kv")
        ok, rows = as_role(c, who[0], who[1], sql="select count(*) from public.app_owners", fetch=True)
        check(ok and rows == [(0,)], f"{WHO[who]} can't see who the owner is")
        refused(c, who, "put themselves on the owner list", "insert into public.app_owners(user_id, note) values (%s, 'me')", (STRANGER,))
        ok, rows = as_role(c, who[0], who[1], sql="select count(*) from public.kept_rows", fetch=True)
        check(not ok or rows == [(0,)], f"{WHO[who]} can't read the kept older versions")
    check(table(c) == seed, "nothing in the table moved")

    check(keys(c, HIM) == set(SEED), "the owner reads all of it")
    ok, n = upsert(c, HIM, {"probability:AAA": dict(THESIS, strike=12, probTimeline=[1, 2, 3]), "probability:CCC": dict(THESIS, id="t3", ticker="CCC"),
                            "call:c1": dict(CALL, note="n"), "calls:leaderboard:all": [{"source": "Some Bank", "n": 2}]})
    t = table(c)
    check(ok and n == [(4,)] and t["probability:AAA"]["strike"] == 12 and "probability:CCC" in t and t["call:c1"]["note"] == "n",
          "the owner's push (theses, a new one, a call, the scores in one batch) is saved")
    ok, rows = as_role(c, "authenticated", OWNER, sql="select row_key, reason from public.kept_rows order by id desc limit 2", fetch=True)
    check(ok and {r[0] for r in rows} == {"probability:AAA", "call:c1"}, "the older versions of what he changed are kept, and he reads them")
    refused(c, HIM, "write a pipeline row", "insert into public.analytics_kv(key, value) values ('macro:x', '{}')")
    refused(c, HIM, "delete a thesis from the database (keep-forever)", "delete from public.analytics_kv where key = 'probability:AAA'")
    check(keys(c, PIPE) >= set(SEED), "the service key reads all of it")
    check(upsert(c, PIPE, {"macro:cpi": {"v": 2}, "probability:BBB": dict(THESIS, id="t2", ticker="BBB", note="p")})[0], "the service key writes both kinds")
    as_role(c, "postgres", sql="insert into public.analytics_kv(key, value) values ('newkind:x', '{}')")
    check("newkind:x" not in keys(c, VISITOR) and "newkind:x" in keys(c, HIM), "a kind of row nobody listed is hidden from visitors")
    cur = c.cursor()
    cur.execute("set local valuatio.admin_erase = 'on'")
    cur.execute("delete from public.analytics_kv")
    for k, v in SEED.items():
        cur.execute("insert into public.analytics_kv(key, value) values (%s, %s)", (k, json.dumps(v)))
    c.commit()


def main():
    admin = kf.psycopg2.connect(kf.DSN, dbname="postgres")
    admin.autocommit = True
    admin.cursor().execute("drop database if exists z318")
    admin.cursor().execute("create database z318")
    c = kf.conn("z318")
    cur = c.cursor()
    cur.execute(kf.BOOT)
    cur.execute((SQL / "anon_write_lock.sql").read_text())
    cur.execute((SQL / "portfolio_owner_only.sql").read_text())
    c.commit()
    LOCK = ("theses_owner_only.sql", "keep_forever.sql")

    print("no owner on the list:")
    try:
        apply(c, *LOCK)
        check(False, "it must refuse to run")
    except Exception as e:                                         # noqa: BLE001
        c.rollback()
        check("no signed-up owner" in str(e), "it refuses to run, so it can't lock him out")
    cur = c.cursor()
    cur.execute("select policyname from pg_policies where tablename = 'analytics_kv' order by 1")
    check([r[0] for r in cur.fetchall()] == ["analytics_kv_anon_insert_app", "analytics_kv_anon_read", "analytics_kv_anon_update_app"],
          "… and nothing was changed")
    cur.execute("insert into auth.users values (%s), (%s)", (OWNER, STRANGER))
    cur.execute("insert into public.app_owners(user_id, note) values (%s, 'owner')", (OWNER,))
    for k, v in SEED.items():
        cur.execute("insert into public.analytics_kv(key, value) values (%s, %s)", (k, json.dumps(v)))
    c.commit()

    open_state(c, "before z318 (the live state)")
    apply(c, *LOCK)
    locked_state(c, "after z318")
    sc = selfcheck(c)
    check(sc["ok"] is True and sc["build"] == "z318", f"the self-check is clean ({sc['problems']})")
    apply(c, *LOCK)
    apply(c, *LOCK)
    locked_state(c, "after running it twice more")

    print("the self-check catches it coming open again:")
    for do, undo, want in [
        ("alter policy analytics_kv_anon_read on public.analytics_kv using (true)",
         (SQL / "theses_owner_only.sql").read_text(),
         "read policy analytics_kv_anon_read on analytics_kv may show his own rows to visitors"),
        ("create policy peek on public.portfolio_positions for select to authenticated using (id <> '')", "drop policy peek on public.portfolio_positions",
         "read policy peek on portfolio_positions may show his own rows to visitors"),
        ("grant update on public.analytics_kv to anon", "revoke update on public.analytics_kv from anon", "anon may UPDATE analytics_kv"),
        ("create policy analytics_kv_anon_insert_app on public.analytics_kv for insert to anon with check (true)",
         "drop policy analytics_kv_anon_insert_app on public.analytics_kv", "write policy analytics_kv_anon_insert_app on analytics_kv (INSERT)"),
    ]:
        as_role(c, "postgres", sql=do)
        sc = selfcheck(c)
        check(sc["ok"] is False and want in sc["problems"], f"caught: {want}")
        as_role(c, "postgres", sql=undo)
    check(selfcheck(c)["ok"] is True, "clean again once undone")
    try:
        apply(c, "anon_write_lock.sql")
        check(False, "z223's file must not run again")
    except Exception as e:                                         # noqa: BLE001
        c.rollback()
        check("already exists" in str(e) and keys(c, VISITOR) == PUBLIC, "running z223's old file again stops, and opens nothing")

    apply(c, "theses_owner_only_rollback.sql")
    open_state(c, "after the way back")
    check(selfcheck(c)["ok"] is False, "and the self-check says it is open")
    apply(c, *LOCK)
    locked_state(c, "locked again")
    check(selfcheck(c)["ok"] is True, "clean")
    c.close()
    print(f"\n{'ALL PASS' if not kf.FAILS else str(len(kf.FAILS)) + ' FAILED'}")
    return 1 if kf.FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
