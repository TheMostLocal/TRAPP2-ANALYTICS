#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_keep_forever_sql.py
#
#  z241 - supabase/keep_forever.sql against a scratch Postgres (16+) shaped like the live PORT + ANALYTICS project:
#  Supabase's roles and default grants, the z223 + z226 policies (applied from this repo's files), then the z241 file
#  twice. Every request runs the way PostgREST runs it: SET LOCAL ROLE + request.jwt.claims inside a transaction.
#  Needs a throwaway server and psycopg2; it creates (and drops) a database named z241 and the roles anon,
#  authenticated, service_role - NEVER point it at a real project.
#    PG_TEST_DSN="host=localhost user=postgres password=..." python tests/test_keep_forever_sql.py
#  Without PG_TEST_DSN it skips (exit 0). 2026-12-22: 47 / 47 on Postgres 16; z244 (no stale thesis): 51 / 51 (+2 "applied" lines).
#  z246 (the analyst tables in the grants + self-check; tested in test_analyst_records_sql.py): this file unchanged, all pass.
#  z318 (theses_owner_only.sql): that file is applied first, and the app's rows are written as the signed-in owner - the
#  public anon key can't any more. Who can read and write what is tested in test_theses_owner_only_sql.py.
# ============================================================
import json
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DSN = os.environ.get("PG_TEST_DSN", "").strip()
if not DSN:
    print("skip: set PG_TEST_DSN to a throwaway Postgres (see the header)")
    sys.exit(0)
import psycopg2                                                    # noqa: E402
SQL = REPO / "supabase"
OWNER = "11111111-1111-1111-1111-111111111111"
STRANGER = "22222222-2222-2222-2222-222222222222"

BOOT = """
do $$ begin
  if not exists (select 1 from pg_roles where rolname = 'anon') then create role anon nologin; end if;
  if not exists (select 1 from pg_roles where rolname = 'authenticated') then create role authenticated nologin; end if;
  if not exists (select 1 from pg_roles where rolname = 'service_role') then create role service_role nologin bypassrls; end if;
end $$;
grant usage on schema public to anon, authenticated, service_role;
alter default privileges for role postgres in schema public grant all on tables to anon, authenticated, service_role;
alter default privileges for role postgres in schema public grant all on functions to anon, authenticated, service_role;
alter default privileges for role postgres in schema public grant all on sequences to anon, authenticated, service_role;
create schema auth; grant usage on schema auth to anon, authenticated, service_role;
create table auth.users (id uuid primary key);
create function auth.uid() returns uuid language sql stable as
  $$ select (nullif(current_setting('request.jwt.claims', true), '')::jsonb ->> 'sub')::uuid $$;
create table public.analytics_kv (key text primary key, value jsonb, updated_at timestamptz default now());
create table public.portfolio_positions (id text primary key, position jsonb, updated_at timestamptz default now());
create table public.research_grades (ticker text primary key, grade jsonb);
create table public.regime_snapshots (id bigserial primary key, doc jsonb);
create table public.live_quotes (ticker text, book text, fetched_at timestamptz);
create table public.heartbeat_log (id bigserial primary key, at timestamptz, repo text);
create table public.management_scores (ticker text primary key, score numeric);
alter table public.analytics_kv enable row level security;
alter table public.portfolio_positions enable row level security;
alter table public.research_grades enable row level security;
alter table public.regime_snapshots enable row level security;
alter table public.live_quotes enable row level security;
alter table public.heartbeat_log enable row level security;
alter table public.management_scores enable row level security;
create policy "read live_quotes" on public.live_quotes for select to anon, authenticated using (true);
create policy management_scores_anon_read on public.management_scores for select to anon, authenticated using (true);
revoke all on public.heartbeat_log from anon, authenticated;
create view public.leadership_current with (security_invoker = true) as select 1 as x;
"""

FAILS = []


def check(cond, label):
    print(("  ok   " if cond else "  FAIL ") + label)
    if not cond:
        FAILS.append(label)


def conn(db):
    c = psycopg2.connect(DSN, dbname=db)
    c.autocommit = False
    return c


def as_role(c, role, sub=None, sql="", args=None, fetch=False):
    """Run one statement as PostgREST would. Returns (ok, rows_or_error_text)."""
    claims = {"role": role}
    if sub:
        claims["sub"] = sub
    cur = c.cursor()
    try:
        if role != "postgres":
            cur.execute(f"set local role {role}")
            cur.execute("select set_config('request.jwt.claims', %s, true)", (json.dumps(claims),))
        cur.execute(sql, args)
        rows = cur.fetchall() if fetch else None
        c.commit()
        return True, rows
    except Exception as e:                                         # noqa: BLE001
        c.rollback()
        return False, str(e).split("\n")[0]


def kept(c):
    ok, rows = as_role(c, "postgres", sql="select op, row_key, reason, by_role from public.kept_rows order by id", fetch=True)
    return rows


def selfcheck(c):
    ok, rows = as_role(c, "service_role", sql="select public.integrity_selfcheck()", fetch=True)
    assert ok, rows
    return rows[0][0]


def main():
    admin = psycopg2.connect(DSN, dbname="postgres")
    admin.autocommit = True
    admin.cursor().execute("drop database if exists z241")   # the roles are cluster-wide: made once, kept
    admin.cursor().execute("create database z241")
    c = conn("z241")
    cur = c.cursor()
    cur.execute(BOOT)
    cur.execute((SQL / "anon_write_lock.sql").read_text())
    cur.execute((SQL / "portfolio_owner_only.sql").read_text())
    cur.execute("insert into auth.users values (%s), (%s)", (OWNER, STRANGER))
    cur.execute("insert into public.app_owners(user_id, note) values (%s, 'owner')", (OWNER,))
    cur.execute((SQL / "theses_owner_only.sql").read_text())             # z318
    c.commit()

    print("before z241 (the live state):")
    ok, err = as_role(c, "anon", sql="insert into public.live_quotes values ('X','TRAPP2',now())")
    check(not ok and "row-level security" in err, f"anon insert live_quotes blocked by RLS only ({err[:60]})")
    ok, _ = as_role(c, "anon", sql="select has_table_privilege('anon','public.live_quotes','TRUNCATE')", fetch=True)
    check(ok, "anon holds TRUNCATE on live_quotes before z241 (RLS does not cover it)")

    print("apply keep_forever.sql (twice - idempotent):")
    body = (SQL / "keep_forever.sql").read_text()
    for i in (1, 2):
        cur = c.cursor()
        cur.execute(body)
        c.commit()
        check(True, f"applied pass {i}")

    print("1. write grants:")
    ok, err = as_role(c, "anon", sql="insert into public.live_quotes values ('X','TRAPP2',now())")
    check(not ok and "permission denied" in err, f"anon insert live_quotes -> permission denied ({err[:50]})")
    ok, err = as_role(c, "anon", sql="insert into public.portfolio_positions values ('e1','{}')")
    check(not ok and "permission denied" in err, "anon insert portfolio_positions -> permission denied")
    ok, err = as_role(c, "anon", sql="truncate public.research_grades")
    check(not ok and "permission denied" in err, "anon truncate research_grades -> permission denied")
    ok, err = as_role(c, "authenticated", STRANGER, sql="insert into public.portfolio_positions values ('e1','{}')")
    check(not ok and "row-level security" in err, "a signed-in stranger still stopped by the z226 policy")
    ok, _ = as_role(c, "anon", sql="select count(*) from public.live_quotes", fetch=True)
    check(ok, "anon still reads live_quotes")
    ok, err = as_role(c, "anon", sql="insert into public.analytics_kv values ('macro:x','{}')")
    check(not ok and "permission denied" in err, "anon can't write a macro: row (z318: no write grant at all)")

    print("2. kept rows - theses (probability:<TICKER>):")
    up = ("insert into public.analytics_kv(key, value) values (%s, %s) "
          "on conflict (key) do update set value = excluded.value, updated_at = now()")
    t1 = {"id": "t1", "ticker": "NVDA", "status": "open", "probTimeline": [1, 2], "snapshots": [{"at": "a"}]}
    check(as_role(c, "authenticated", OWNER, sql=up, args=("probability:NVDA", json.dumps(t1)))[0], "the owner writes probability:NVDA (t1)")
    check(kept(c) == [], "a new row keeps nothing")
    t1b = dict(t1, probTimeline=[1, 2, 3], snapshots=[{"at": "a"}, {"at": "b"}])
    as_role(c, "authenticated", OWNER, sql=up, args=("probability:NVDA", json.dumps(t1b)))
    check(kept(c) == [], "appending to the timeline keeps nothing (the new row holds it all)")
    as_role(c, "authenticated", OWNER, sql=up, args=("probability:NVDA", json.dumps(t1b)))
    check(kept(c) == [], "an identical re-push keeps nothing")
    t2 = {"id": "t2", "ticker": "NVDA", "status": "open", "probTimeline": [9], "snapshots": []}
    as_role(c, "authenticated", OWNER, sql=up, args=("probability:NVDA", json.dumps(t2)))
    k = kept(c)
    check(len(k) == 1 and k[-1][2] == "replaced by another thesis on the same ticker" and k[-1][3] == "authenticated",
          f"another thesis on NVDA keeps t1 ({k[-1] if k else None})")
    t2s = dict(t2, probTimeline=[])
    as_role(c, "authenticated", OWNER, sql=up, args=("probability:NVDA", json.dumps(t2s)))
    ok, rows = as_role(c, "postgres", sql="select jsonb_array_length(value->'probTimeline') from public.analytics_kv where key = 'probability:NVDA'", fetch=True)
    check(rows == [(1,)], "z244: a shorter copy of the same thesis is refused - the stored timeline stays")
    check(len(kept(c)) == 2 and kept(c)[-1][2].startswith("refused: a shorter copy of the same thesis"), "… and the refused copy is recorded")
    ok, rows = as_role(c, "postgres", sql="select jsonb_array_length(old_row->'value'->'probTimeline') from public.kept_rows order by id desc limit 1", fetch=True)
    check(rows == [(0,)], "… holding the copy that was not written")
    cur = c.cursor(); cur.execute("set local valuatio.admin_erase = 'on'"); cur.execute(up, ("probability:NVDA", json.dumps(t2s)))
    cur.execute("select jsonb_array_length(value->'probTimeline') from public.analytics_kv where key = 'probability:NVDA'")
    shortened = cur.fetchone()[0]; c.rollback()
    check(shortened == 0, "an admin can shorten one on purpose (rolled back here)")
    as_role(c, "authenticated", OWNER, sql=up, args=("probability:NVDA", json.dumps(dict(t2, status="hit"))))
    check(len(kept(c)) == 3 and kept(c)[-1][2] == "thesis changed", "an edited thesis keeps the old version")
    ok, rows = as_role(c, "postgres", sql="select old_row->'value'->>'id' from public.kept_rows where reason like 'replaced by%'", fetch=True)
    check(rows == [("t1",)], "the kept row holds the whole replaced thesis (t1)")

    print("2. kept rows - calls:")
    call = {"id": "c1", "ticker": "SPY", "source": "Me", "direction": "bullish", "date": "2026-12-18", "note": "x",
            "entry": 600, "live": 601, "rawPct": 0.1, "retPct": 0.1, "win": True, "days": 3}
    as_role(c, "authenticated", OWNER, sql=up, args=("call:c1", json.dumps(call)))
    as_role(c, "authenticated", OWNER, sql=up, args=("call:c1", json.dumps(dict(call, live=610, rawPct=1.6, retPct=1.6, days=4))))
    check(len(kept(c)) == 3, "a call's live score moving keeps nothing")
    as_role(c, "authenticated", OWNER, sql=up, args=("call:c1", json.dumps(dict(call, direction="bearish"))))
    check(len(kept(c)) == 4 and kept(c)[-1][1:3] == ("call:c1", "call changed"), "a call itself changed keeps the old call")
    as_role(c, "authenticated", OWNER, sql=up, args=("call:c1", json.dumps("garbage")))
    check(len(kept(c)) == 5 and kept(c)[-1][2] == "replaced", "a call overwritten with junk keeps the call")
    as_role(c, "authenticated", OWNER, sql=up, args=("calls:leaderboard:all", json.dumps([1])))
    as_role(c, "authenticated", OWNER, sql=up, args=("calls:leaderboard:all", json.dumps([2])))
    check(len(kept(c)) == 5, "calls:leaderboard rows (rebuilt from the calls) keep nothing")
    ok, err = as_role(c, "anon", sql="delete from public.analytics_kv where key = 'probability:NVDA'")
    check(not ok and "permission denied" in err, "anon can't delete an analytics_kv row")
    ok, err = as_role(c, "authenticated", OWNER, sql="update public.analytics_kv set key = 'probability:ZZZ' where key = 'probability:NVDA'")
    check(ok and kept(c)[-1][2] == "renamed to probability:ZZZ", "the owner renaming a thesis row keeps it")
    as_role(c, "service_role", sql="delete from public.analytics_kv where key = 'call:c1'")
    check(kept(c)[-1][1:] == ("call:c1", "deleted", "service_role"), "a deletion by the service key is kept, with who did it")

    print("2. kept rows - portfolio_positions:")
    pu = ("insert into public.portfolio_positions(id, position) values (%s, %s) "
          "on conflict (id) do update set position = excluded.position, updated_at = now()")
    n0 = len(kept(c))
    check(as_role(c, "authenticated", OWNER, sql=pu, args=("txn:1", json.dumps({"_kind": "transaction", "qty": 1, "ts": 1})))[0],
          "the owner writes a transaction")
    as_role(c, "authenticated", OWNER, sql=pu, args=("e1", json.dumps({"_kind": "entry", "mark": 1})))
    as_role(c, "authenticated", OWNER, sql=pu, args=("e1", json.dumps({"_kind": "entry", "mark": 2})))
    check(len(kept(c)) == n0, "re-upserting an entry with new marks keeps nothing")
    as_role(c, "authenticated", OWNER, sql=pu, args=("txn:1", json.dumps({"_kind": "transaction", "qty": 2, "ts": 1})))
    check(kept(c)[-1][1:3] == ("txn:1", "transaction changed (transactions are immutable)"), "a changed transaction is kept")
    as_role(c, "authenticated", OWNER, sql="delete from public.portfolio_positions where id = 'e1'")
    check(kept(c)[-1][1:4] == ("e1", "deleted", "authenticated"), "the owner removing a position keeps it")

    print("2. kept_rows itself:")
    ok, err = as_role(c, "service_role", sql="delete from public.kept_rows")
    check(not ok and "append-only" in err, "the service key can't delete kept rows")
    ok, err = as_role(c, "service_role", sql="update public.kept_rows set reason = 'x'")
    check(not ok and "append-only" in err, "the service key can't edit kept rows")
    ok, err = as_role(c, "postgres", sql="truncate public.kept_rows")
    check(not ok and "append-only" in err, "even postgres can't truncate without the admin switch")
    cur = c.cursor()
    cur.execute("set local valuatio.admin_erase = 'on'")
    cur.execute("delete from public.kept_rows where row_key = 'e1'")
    erased = cur.rowcount
    c.rollback()
    check(erased == 1, "an admin erases on purpose with set local valuatio.admin_erase = 'on' (rolled back here)")
    ok, err = as_role(c, "anon", sql="select count(*) from public.kept_rows", fetch=True)
    check(not ok and "permission denied" in err, "anon can't read kept rows")
    ok, rows = as_role(c, "authenticated", STRANGER, sql="select count(*) from public.kept_rows", fetch=True)
    check(ok and rows[0][0] == 0, "a signed-in stranger sees no kept rows")
    ok, rows = as_role(c, "authenticated", OWNER, sql="select count(*) from public.kept_rows", fetch=True)
    check(ok and rows[0][0] == len(kept(c)), f"the owner reads every kept row ({rows})")
    ok, err = as_role(c, "anon", sql="insert into public.kept_rows(tbl, op, row_key, reason, old_row) values ('x','DELETE','x','x','{}')")
    check(not ok and "permission denied" in err, "anon can't write kept rows directly")

    print("3. self-check:")
    sc = selfcheck(c)
    check(sc["ok"] is True and sc["problems"] == [] and sc["kept"] == len(kept(c)), f"clean: ok, kept {sc['kept']}")
    ok, err = as_role(c, "anon", sql="select public.integrity_selfcheck()", fetch=True)
    check(not ok and "permission denied" in err, "anon can't run the self-check")
    ok, err = as_role(c, "anon", sql="select public.kept_rows_actor()", fetch=True)
    check(not ok and "permission denied" in err, "anon can't call the trigger helpers")
    regress = [
        ("grant insert on public.live_quotes to anon", "revoke insert on public.live_quotes from anon", "anon may INSERT live_quotes"),
        ("create policy evil on public.live_quotes for insert to anon with check (true)", "drop policy evil on public.live_quotes",
         "write policy evil on live_quotes (INSERT)"),
        ("create function public.evil() returns int language sql security definer as 'select 1'", "drop function public.evil()",
         "SECURITY DEFINER function evil callable by anon / authenticated"),
        ("alter table public.analytics_kv disable trigger analytics_kv_no_stale_thesis",
         "alter table public.analytics_kv enable trigger analytics_kv_no_stale_thesis",
         "keep-forever trigger missing or off: analytics_kv/analytics_kv_no_stale_thesis"),
        ("alter table public.analytics_kv disable trigger analytics_kv_keep_forever",
         "alter table public.analytics_kv enable trigger analytics_kv_keep_forever",
         "keep-forever trigger missing or off: analytics_kv/analytics_kv_keep_forever"),
        ("create view public.evil_v as select 1 as x", "drop view public.evil_v", "view evil_v runs as its owner and anon can read it"),
        ("alter table public.research_grades disable row level security", "alter table public.research_grades enable row level security",
         "RLS off: research_grades"),
        ("grant select on public.kept_rows to anon", "revoke select on public.kept_rows from anon", "anon may read kept_rows"),
    ]
    for do, undo, want in regress:
        as_role(c, "postgres", sql=do)
        sc = selfcheck(c)
        check(sc["ok"] is False and want in sc["problems"], f"caught: {want}")
        as_role(c, "postgres", sql=undo)
    as_role(c, "postgres", sql="create table public.new_t (id int primary key); alter table public.new_t enable row level security")
    ok, rows = as_role(c, "postgres", sql="select has_table_privilege('anon','public.new_t','INSERT'), has_table_privilege('anon','public.new_t','SELECT')", fetch=True)
    check(rows == [(False, True)], f"a new table gives anon read only (default privileges) {rows}")
    check(selfcheck(c)["ok"] is True, "self-check clean again after every regression was undone")
    c.close()
    print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
