#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_analyst_records_sql.py
#
#  z246 - supabase/analyst_records.sql (firms, analysts, analyst_firm_tenure, analyst_calls) against a scratch Postgres
#  (16+) shaped like the live PORT + ANALYTICS project, with keep_forever.sql (z246) applied before AND after it, twice
#  each. Requests run the way PostgREST runs them (SET LOCAL ROLE + request.jwt.claims; an insert lists only the
#  columns the app sends, ON CONFLICT DO NOTHING for its ignore-duplicates). Uses tests/test_keep_forever_sql.py's
#  harness: a throwaway server and psycopg2; it creates (and drops) a database named z246 - NEVER a real project.
#    PG_TEST_DSN="host=localhost user=postgres password=..." python tests/test_analyst_records_sql.py
#  Without PG_TEST_DSN it skips (exit 0). 2026-12-22: 58 / 58 on Postgres 16 (keep_forever.sql z246 + this file, both orders, twice).
# ============================================================
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_keep_forever_sql as kf                                  # noqa: E402  (exits 0 itself without PG_TEST_DSN)

check, as_role, selfcheck = kf.check, kf.as_role, kf.selfcheck
OWNER, STRANGER, SQL = kf.OWNER, kf.STRANGER, kf.SQL
TABLES = ["firms", "analysts", "analyst_firm_tenure", "analyst_calls"]


def rest_insert(c, role, sub, table, rows):
    """PostgREST's POST /table?on_conflict=id with Prefer: resolution=ignore-duplicates, return=minimal."""
    cols = sorted({k for r in rows for k in r})
    sql = (f"insert into public.{table} ({', '.join(cols)}) select {', '.join(cols)} "
           f"from jsonb_populate_recordset(null::public.{table}, %s) on conflict (id) do nothing")
    return as_role(c, role, sub, sql=sql, args=(json.dumps(rows),))


def one(c, sql, args=None):
    ok, rows = as_role(c, "postgres", sql=sql, args=args, fetch=True)
    assert ok, rows
    return rows[0] if rows else None


def kept_for(c, tbl):
    ok, rows = as_role(c, "postgres", sql="select op, row_key, reason, by_role from public.kept_rows where tbl = %s order by id",
                       args=(tbl,), fetch=True)
    assert ok, rows
    return rows


# the row the app sends (TRAPP2-Frontend analystcalls.js pushToBackend, z246) for his BofA $MU call
BOFA_MU = {
    "id": "bank-of-america|MU|2026-12-18|1100|raise", "firm_id": "bank-of-america", "analyst_name": None, "ticker": "MU",
    "call_date": "2026-12-18", "action": "raise", "rating": "Buy", "rating_prior": "Buy", "target": 1100, "target_prior": 950,
    "direction": "bullish", "source": "@therotationwire", "source_posted_at": "2026-12-19",
    "raw": "Bank of America $1,100 - raised Friday from $950 after cutting Monday from $1,550, Buy kept",
    "writeup": None, "also": [], "history": [{"action": "cut", "date": "2026-12-14", "from": 1550, "to": 950}], "build": "z246",
}


def main():
    admin = kf.psycopg2.connect(kf.DSN, dbname="postgres")
    admin.autocommit = True
    admin.cursor().execute("drop database if exists z246")
    admin.cursor().execute("create database z246")
    c = kf.conn("z246")
    cur = c.cursor()
    cur.execute(kf.BOOT)
    cur.execute((SQL / "anon_write_lock.sql").read_text())
    cur.execute((SQL / "portfolio_owner_only.sql").read_text())
    cur.execute("insert into auth.users values (%s), (%s)", (OWNER, STRANGER))
    cur.execute("insert into public.app_owners(user_id, note) values (%s, 'owner')", (OWNER,))
    cur.execute((SQL / "theses_owner_only.sql").read_text())             # z318: the self-check expects its policies
    c.commit()

    print("apply keep_forever.sql, analyst_records.sql, keep_forever.sql, analyst_records.sql (idempotent, either order):")
    kfs, ars = (SQL / "keep_forever.sql").read_text(), (SQL / "analyst_records.sql").read_text()
    for i, body in enumerate([kfs, ars, kfs, ars], 1):
        cur = c.cursor()
        cur.execute(body)
        c.commit()
        check(True, f"applied step {i}")
    cur = c.cursor()
    cur.execute(kfs)
    c.commit()
    for t in TABLES:
        r = one(c, "select has_table_privilege('authenticated', %s, 'INSERT'), has_table_privilege('authenticated', %s, 'UPDATE'), "
                   "has_table_privilege('authenticated', %s, 'DELETE'), has_table_privilege('anon', %s, 'INSERT'), "
                   "has_table_privilege('anon', %s, 'SELECT')", (f"public.{t}",) * 5)
        check(r == (True, True, False, False, True), f"{t}: keep_forever.sql re-run after it keeps the owner's insert / update, "
                                                     f"no delete, anon read only {r}")

    print("the firms (seeded from the app's list):")
    check(one(c, "select count(*) from public.firms") == (71,), "71 firms")
    tiers = dict(as_role(c, "anon", sql="select tier, count(*) from public.firms where tier is not null group by 1", fetch=True)[1])
    check(tiers == {"bulge bracket": 5, "elite boutique": 7, "global bank": 7, "middle market": 6}, f"his 25 tiered firms {tiers}")
    r = one(c, "select name, 'BofA' = any (aliases), added_by from public.firms where id = 'bank-of-america'")
    check(r == ("Bank of America", True, "postgres (seed z246)"), f"Bank of America, BofA an alias, added by the seed {r}")
    check(one(c, "select home_listing from public.firms where id = 'rbc'") == ("RY.TO",), "RBC's home listing RY.TO")

    print("who may write:")
    ok, err = rest_insert(c, "anon", None, "analyst_calls", [BOFA_MU])
    check(not ok and "permission denied" in err, f"a visitor (anon) can't add a call ({err[:50]})")
    ok, err = rest_insert(c, "authenticated", STRANGER, "analyst_calls", [BOFA_MU])
    check(not ok and "row-level security" in err, f"a signed-in stranger can't either ({err[:50]})")
    ok, err = rest_insert(c, "authenticated", OWNER, "firms", [{"id": "bank-of-america", "name": "Bank of America",
                                                               "aliases": ["BofA"], "added_by": "app z246"}])
    check(ok, f"the owner's firms push of an existing firm is ignored ({err})")
    check(one(c, "select added_by from public.firms where id = 'bank-of-america'") == ("postgres (seed z246)",), "… the seed row unchanged")
    ok, err = rest_insert(c, "authenticated", OWNER, "analyst_calls", [BOFA_MU])
    check(ok, f"the owner adds his BofA $MU call ({err})")
    r = one(c, "select firm_id, ticker, call_date::text, action, target, target_prior, history, added_by, also "
               "from public.analyst_calls where id = %s", (BOFA_MU["id"],))
    check(r[:6] == ("bank-of-america", "MU", "2026-12-18", "raise", 1100, 950) and r[6] == BOFA_MU["history"]
          and r[7] == "authenticated" and r[8] == [], f"… stored as sent, history kept, added by 'authenticated' {r}")
    ok, err = rest_insert(c, "authenticated", OWNER, "analyst_calls", [dict(BOFA_MU, target_prior=1, raw="again")])
    check(ok and one(c, "select count(*), max(target_prior) from public.analyst_calls") == (1, 950),
          "the same call pasted again: still one row, the first one kept (ignore-duplicates)")
    fake = dict(BOFA_MU, id="citi|MU|2026-12-18|1000|cut", firm_id="citi", target=1000, action="cut",
                added_at="2000-01-01T00:00:00Z", added_by="someone else")
    ok, err = rest_insert(c, "authenticated", OWNER, "analyst_calls", [fake])
    r = one(c, "select added_at > now() - interval '1 hour', added_by from public.analyst_calls where id = %s", (fake["id"],))
    check(ok and r == (True, "authenticated (someone else)"), f"who added it and when are set by the database {r}")
    for label, bad, want in [
        ("an unknown firm", dict(BOFA_MU, id="bad-1", firm_id="no-such-bank"), "foreign key"),
        ("a lower-case ticker", dict(BOFA_MU, id="bad-2", ticker="mu"), "check"),
        ("a zero target", dict(BOFA_MU, id="bad-3", target=0), "check"),
        ("an unknown move", dict(BOFA_MU, id="bad-4", action="sell everything"), "check"),
        ("history that isn't a list", dict(BOFA_MU, id="bad-5", history={"a": 1}), "check"),
    ]:
        ok, err = rest_insert(c, "authenticated", OWNER, "analyst_calls", [bad])
        check(not ok and want in err, f"refused: {label} ({err[:60]})")

    print("analysts and their firms (one record per person; moves never rewrite):")
    ok, _ = as_role(c, "authenticated", OWNER, sql="insert into public.analysts (name) values ('John Smith'), ('John Smith')")
    ids = [r[0] for r in as_role(c, "postgres", sql="select id from public.analysts order by id", fetch=True)[1]]
    check(ok and len(ids) == 2, f"two people named John Smith are two records {ids}")
    ok, err = as_role(c, "authenticated", OWNER, sql="insert into public.analysts (name, source_key) values ('A', 'benzinga:1'), ('B', 'benzinga:1')")
    check(not ok and "unique" in err, "a feed's analyst id names one person only")
    a1 = ids[0]
    ok, err = as_role(c, "authenticated", OWNER, sql="insert into public.analyst_firm_tenure (analyst_id, firm_id, started_on) values (%s, 'citi', '2020-01-06')", args=(a1,))
    check(ok, f"his time at Citi opens ({err})")
    t1 = one(c, "select id from public.analyst_firm_tenure")[0]
    ok, err = as_role(c, "authenticated", OWNER, sql="update public.analyst_firm_tenure set firm_id = 'ubs' where id = %s", args=(t1,))
    check(not ok and "kept as made" in err, f"a tenure's firm can't be rewritten ({err[:60]})")
    ok, err = as_role(c, "authenticated", OWNER, sql="update public.analyst_firm_tenure set ended_on = '2026-06-30' where id = %s", args=(t1,))
    check(ok, f"a move closes it with an end date ({err})")
    ok, err = as_role(c, "authenticated", OWNER, sql="update public.analyst_firm_tenure set ended_on = '2026-07-31' where id = %s", args=(t1,))
    check(not ok and "set once" in err, f"… once ({err[:60]})")
    ok, err = as_role(c, "authenticated", OWNER, sql="insert into public.analyst_firm_tenure (analyst_id, firm_id, started_on, ended_on) values (%s, 'ubs', '2026-07-01', '2026-01-01')", args=(a1,))
    check(not ok and "analyst_firm_tenure_dates" in err, "an end before the start is refused")
    ok, _ = as_role(c, "authenticated", OWNER, sql="insert into public.analyst_firm_tenure (analyst_id, firm_id, started_on) values (%s, 'ubs', '2026-07-01')", args=(a1,))
    check(ok and one(c, "select count(*) from public.analyst_firm_tenure where analyst_id = %s", (a1,)) == (2,),
          "… and his time at UBS opens beside it")
    k = kept_for(c, "analyst_firm_tenure")
    check(len(k) == 1 and k[0][2] == "changed: ended_on" and k[0][3] == "authenticated", f"the open Citi row is kept {k}")

    print("a call is kept as made:")
    cid = fake["id"]                                                # Citi's call, credited to the firm only so far
    ok, err = as_role(c, "authenticated", OWNER, sql="update public.analyst_calls set target = 900 where id = %s", args=(cid,))
    check(not ok and "kept as made" in err, f"its target can't change ({err[:60]})")
    ok, err = as_role(c, "authenticated", OWNER, sql="update public.analyst_calls set analyst_id = %s where id = %s", args=(a1, cid))
    check(ok, f"the analyst matched later is set: the call is now credited to Citi and to him ({err})")
    r = one(c, "select c.firm_id, t.firm_id from public.analyst_calls c join public.analyst_firm_tenure t on t.analyst_id = c.analyst_id "
               "and c.call_date >= t.started_on and (t.ended_on is null or c.call_date <= t.ended_on) where c.id = %s", (cid,))
    check(r == ("citi", "ubs"), f"the call stays Citi's after his move (it is dated in his UBS time: {r})")
    ok, err = as_role(c, "authenticated", OWNER, sql="update public.analyst_calls set analyst_id = %s where id = %s", args=(ids[1], cid))
    check(not ok and "set once" in err, "… once: the other John Smith can't take it")
    ok, err = as_role(c, "authenticated", OWNER, sql="update public.analyst_calls set superseded_by = id where id = %s", args=(cid,))
    check(not ok and "analyst_calls_not_self" in err, "a call can't supersede itself")
    ok, err = as_role(c, "authenticated", OWNER, sql="update public.analyst_calls set superseded_by = %s where id = %s", args=(BOFA_MU["id"], cid))
    check(ok, f"superseded_by can be set ({err})")
    ok, err = as_role(c, "authenticated", OWNER, sql="delete from public.analyst_calls where id = %s", args=(cid,))
    check(not ok and "permission denied" in err, "the owner can't delete a call")
    ok, err = as_role(c, "service_role", sql="delete from public.analyst_calls where id = %s", args=(cid,))
    check(not ok and "permission denied" in err, "the service key can't either")
    ok, err = as_role(c, "postgres", sql="delete from public.analyst_calls where id = %s", args=(cid,))
    check(not ok and "kept forever" in err, f"nor the SQL editor without the admin switch ({err[:60]})")
    ok, err = as_role(c, "postgres", sql="truncate public.analyst_calls, public.analyst_firm_tenure, public.analysts, public.firms cascade")
    check(not ok and "kept forever" in err, "truncate refused")
    cur = c.cursor()
    cur.execute("set local valuatio.admin_erase = 'on'")
    cur.execute("delete from public.analyst_calls where id = %s", (cid,))
    cur.execute("select count(*) from public.kept_rows where tbl = 'analyst_calls' and op = 'DELETE'")
    erased = cur.fetchone()[0]
    c.rollback()
    check(erased == 1, "an admin erases on purpose with the switch - and the row is still kept in kept_rows")
    k = kept_for(c, "analyst_calls")
    check([x[2] for x in k] == ["changed: analyst_id", "changed: superseded_by"], f"each change kept the old row {k}")

    print("firms change, archived; their id never:")
    ok, err = as_role(c, "authenticated", OWNER, sql="update public.firms set aliases = aliases || array['Bank of Am'] where id = 'bank-of-america'")
    check(ok, f"the owner adds a nickname ({err})")
    ok, err = as_role(c, "authenticated", OWNER, sql="update public.firms set added_by = 'me' where id = 'citi'")
    check(not ok and "kept as made" in err, "who added a firm can't be rewritten")
    ok, err = as_role(c, "postgres", sql="update public.firms set id = 'bofa' where id = 'bank-of-america'")
    check(not ok, f"a firm's id can't be renamed ({err[:60]})")
    check([x[2] for x in kept_for(c, "firms")] == ["changed: aliases"], "the old aliases are kept")

    print("self-check:")
    sc = selfcheck(c)
    check(sc["ok"] is True and sc["build"] == "z318", f"clean, build z318 {sc['problems']}")
    regress = [
        ("alter table public.analyst_calls disable trigger analyst_calls_kept_as_made",
         "alter table public.analyst_calls enable trigger analyst_calls_kept_as_made",
         "keep-forever trigger missing or off: analyst_calls/analyst_calls_kept_as_made"),
        ("drop trigger firms_keep_forever on public.firms",
         "create trigger firms_keep_forever after update or delete on public.firms for each row execute function public.keep_forever_analyst()",
         "keep-forever trigger missing or off: firms/firms_keep_forever"),
        ("grant delete on public.analyst_calls to authenticated", "revoke delete on public.analyst_calls from authenticated",
         "authenticated may DELETE analyst_calls"),
        ("grant delete on public.firms to service_role", "revoke delete on public.firms from service_role",
         "service_role may delete firms (analyst records are kept forever)"),
        ("create policy evil on public.analyst_calls for delete to authenticated using (true)", "drop policy evil on public.analyst_calls",
         "write policy evil on analyst_calls (DELETE)"),
        ("grant execute on function public.keep_forever_analyst() to anon", "revoke execute on function public.keep_forever_analyst() from anon",
         "SECURITY DEFINER function keep_forever_analyst callable by anon / authenticated"),
    ]
    for do, undo, want in regress:
        as_role(c, "postgres", sql=do)
        sc = selfcheck(c)
        check(sc["ok"] is False and want in sc["problems"], f"caught: {want}")
        as_role(c, "postgres", sql=undo)
    check(selfcheck(c)["ok"] is True, "clean again after every regression was undone")
    c.close()
    print(f"\n{'ALL PASS' if not kf.FAILS else str(len(kf.FAILS)) + ' FAILED'}")
    return 1 if kf.FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
