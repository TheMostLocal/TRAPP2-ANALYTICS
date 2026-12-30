-- ============================================================
--  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
--  >>> FILE PATH:   supabase/keep_forever.sql
--
--  z241 (2026-12-22) - WRITE LOCK + KEEP FOREVER for the PORT + ANALYTICS project (gixshznhazbnsnwzmyrr).
--  Applied as migration keep_forever_z241. Safe to re-run: every statement is idempotent.
--  Build order (TRAPP2-FIRM STATUS §1r entry 10): #19 lock the trade tables, #4 the keep-forever check
--  (§1r entry 3: "never delete a call, theses unless done so by admin ... it should live in a repo or supabase forever").
--
--  1. WRITE GRANTS. Row-level security already stops every browser (anon) write except the app's own analytics_kv
--     rows (z223) and a signed-in owner's portfolio (z226). The grants underneath still let anon / authenticated
--     insert, update, delete and TRUNCATE every table (RLS does not cover TRUNCATE). Now no table grants anon /
--     authenticated any write except: analytics_kv insert + update for authenticated (the app's probability:, call:,
--     calls: rows, limited to app_owners by the z318 policies in theses_owner_only.sql; until z318 anon held them too)
--     and portfolio_positions insert / update / delete for authenticated (limited to app_owners by the z226 policy). Tables that postgres creates from now on give anon /
--     authenticated read only; a table that must take browser writes needs its own grant AND its own policy.
--     The pipelines write with the service key, which has its own grants and bypasses RLS - unchanged.
--
--  2. KEPT ROWS. public.kept_rows keeps the old version of a row whenever it is overwritten or deleted:
--     - analytics_kv, probability:<TICKER> (one row per ticker): another thesis replacing it, the thesis edited,
--       its probTimeline / snapshots made shorter, or the row deleted or renamed. Appending to the timeline is not
--       kept (the new row holds everything the old one did).
--     - analytics_kv, call:<id>: the call itself changed or deleted - not its live score (entry, live, rawPct,
--       retPct, alpha, win, days), which moves with the price on every push.
--     - calls:leaderboard:* is rebuilt from the calls, so it is not kept.
--     - portfolio_positions: any row deleted (an owner removal, the app's reconcile or duplicate purge) or renamed,
--       and any change to a transaction row (txn:* rows are immutable).
--     kept_rows is append-only for everyone, the service key included: update / delete / truncate raise unless an
--     admin erases on purpose in the SQL editor:
--       begin; set local valuatio.admin_erase = 'on'; delete from public.kept_rows where ...; commit;
--     Who may read it: the signed-in owner (app_owners) and the service key. Nobody else.
--
--  2b. z244 - NO STALE THESIS (migration keep_forever_z244 re-applies this whole file). At 0747 ET 12-22, a minute after 2.
--     went live, a browser that restored the theses from the public XTRAPP copy pushed probability:NVDA with 13 of its 14
--     timeline points and 18 of its 21 snapshots: every browser gets the public anon key (z143), and a visitor's app pushed
--     what it restored. kept_rows had kept the full version; it was put back at 0752 ET. Now a write that would leave the SAME
--     thesis (same id) with a shorter probTimeline or fewer snapshots is refused - the stored row stays - and the refused copy
--     is recorded in kept_rows (reason 'refused: …'; for these rows old_row holds the copy that was NOT written). An admin
--     shortens one on purpose with set local valuatio.admin_erase = 'on'.
--
--  z246 - ANALYST RECORDS (supabase/analyst_records.sql: firms, analysts, analyst_firm_tenure, analyst_calls; migration
--     analyst_records_z246 applies that file and this one). Those four tables take the signed-in owner's inserts and
--     updates (their own policies: app_owners only), so 1. grants them back when it is re-run, and 3. knows their
--     policies, grants and keep-forever triggers. Nobody deletes them - not the service key - and the self-check says so
--     if that changes.
--
--  z318 - HIS THESES AND HIS OWN CALLS ARE PRIVATE (supabase/theses_owner_only.sql; migration theses_owner_only_z318
--     applied that file and section 3 of this one, 12-26 1443 ET). 1. no longer gives anon any write on analytics_kv, and 3. no longer allows the z223 anon
--     write policies and also watches the READ side of the three tables that hold his own rows (analytics_kv,
--     portfolio_positions, kept_rows): a read policy for the browser that isn't on the list, or that is open to every
--     row, is a problem. Apply this file only together with, or after, theses_owner_only.sql.
--
--  3. SELF-CHECK. public.integrity_selfcheck() (service key only) lists anything that undoes 1-2: a table without
--     RLS, an anon / authenticated write grant or write policy outside the allow-list, a storage write policy for
--     them, a SECURITY DEFINER function they can call, a view that runs as its owner and that anon can read, a
--     keep-forever trigger missing or switched off. pipeline/data_health.py calls it every 30 minutes (row
--     "Supabase integrity"); a problem shows on the Home card and becomes an error in the Market Wrap's Review.
-- ============================================================

-- 1. write grants -------------------------------------------------------------------------------------------------
do $$
declare t record;
begin
  for t in select c.relname from pg_catalog.pg_class c
           where c.relnamespace = 'public'::regnamespace and c.relkind in ('r', 'p') loop
    execute format('revoke insert, update, delete, truncate, references, trigger on table public.%I from anon, authenticated', t.relname);
  end loop;
end $$;
grant insert, update on table public.analytics_kv to authenticated;                    -- z318 policies: app_owners only
grant insert, update, delete on table public.portfolio_positions to authenticated;      -- z226 policy: app_owners only
do $$                                                                                   -- z246: the analyst records
declare t text;
begin
  foreach t in array array['firms', 'analysts', 'analyst_firm_tenure', 'analyst_calls'] loop
    if to_regclass('public.' || t) is not null then
      execute format('grant insert, update on table public.%I to authenticated', t);   -- their policies: app_owners only
    end if;
  end loop;
end $$;
alter default privileges for role postgres in schema public
  revoke insert, update, delete, truncate, references, trigger on tables from anon, authenticated;

-- 2. kept rows ----------------------------------------------------------------------------------------------------
create table if not exists public.kept_rows (
  id        bigint generated always as identity primary key,
  kept_at   timestamptz not null default now(),
  tbl       text not null,
  op        text not null check (op in ('UPDATE', 'DELETE')),
  row_key   text not null,
  reason    text not null,
  old_row   jsonb not null,
  by_role   text
);
comment on table public.kept_rows is
  'z241 keep-forever: the old version of every overwritten or deleted thesis, call and portfolio row. Append-only; '
  'an admin erases on purpose with set local valuatio.admin_erase = ''on''. See TRAPP2-ANALYTICS supabase/keep_forever.sql.';
create index if not exists kept_rows_key_idx on public.kept_rows (tbl, row_key, kept_at desc);
alter table public.kept_rows enable row level security;
revoke all on table public.kept_rows from anon, authenticated;
grant select on table public.kept_rows to authenticated;
drop policy if exists kept_rows_owner_read on public.kept_rows;
create policy kept_rows_owner_read on public.kept_rows for select to authenticated
  using (exists (select 1 from public.app_owners o where o.user_id = (select auth.uid())));

-- who made the change: the API role of the request (anon / authenticated / service_role), else the database user
create or replace function public.kept_rows_actor() returns text
language sql stable set search_path = '' as $$
  select coalesce(nullif(current_setting('request.jwt.claims', true), '')::jsonb ->> 'role', session_user::text)
$$;

create or replace function public.kept_rows_append_only() returns trigger
language plpgsql set search_path = '' as $$
begin
  if coalesce(current_setting('valuatio.admin_erase', true), '') = 'on' then
    if tg_level = 'STATEMENT' then return null; end if;
    if tg_op = 'DELETE' then return old; end if;
    return new;
  end if;
  raise exception 'kept_rows is append-only (z241 keep-forever); an admin erases on purpose with: set local valuatio.admin_erase = ''on'''
    using errcode = 'insufficient_privilege';
end $$;
drop trigger if exists kept_rows_no_edit on public.kept_rows;
create trigger kept_rows_no_edit before update or delete on public.kept_rows
  for each row execute function public.kept_rows_append_only();
drop trigger if exists kept_rows_no_truncate on public.kept_rows;
create trigger kept_rows_no_truncate before truncate on public.kept_rows
  for each statement execute function public.kept_rows_append_only();

create or replace function public.keep_forever_kv() returns trigger
language plpgsql security definer set search_path = '' as $$
declare
  pfx text := split_part(old.key, ':', 1);
  live_score constant text[] := array['entry', 'live', 'rawPct', 'retPct', 'alpha', 'win', 'days'];
  hist constant text[] := array['probTimeline', 'snapshots'];
  why text;
begin
  if tg_op = 'DELETE' then
    why := 'deleted';
  elsif old.key is distinct from new.key then
    why := 'renamed to ' || new.key;
  elsif old.value is not distinct from new.value then
    why := null;
  elsif coalesce(jsonb_typeof(old.value), '') <> 'object' or coalesce(jsonb_typeof(new.value), '') <> 'object' then
    why := 'replaced';
  elsif pfx = 'call' then
    if (old.value - live_score) is distinct from (new.value - live_score) then why := 'call changed'; end if;
  elsif pfx = 'probability' then
    if (old.value ->> 'id') is distinct from (new.value ->> 'id') then
      why := 'replaced by another thesis on the same ticker';
    elsif (old.value - hist) is distinct from (new.value - hist) then
      why := 'thesis changed';
    elsif (case when jsonb_typeof(old.value -> 'probTimeline') = 'array' then jsonb_array_length(old.value -> 'probTimeline') else 0 end)
        > (case when jsonb_typeof(new.value -> 'probTimeline') = 'array' then jsonb_array_length(new.value -> 'probTimeline') else 0 end)
       or (case when jsonb_typeof(old.value -> 'snapshots') = 'array' then jsonb_array_length(old.value -> 'snapshots') else 0 end)
        > (case when jsonb_typeof(new.value -> 'snapshots') = 'array' then jsonb_array_length(new.value -> 'snapshots') else 0 end) then
      why := 'thesis history shortened';
    end if;
  end if;
  if why is not null then
    insert into public.kept_rows (tbl, op, row_key, reason, old_row, by_role)
    values ('analytics_kv', tg_op, old.key, why, to_jsonb(old), public.kept_rows_actor());
  end if;
  return null;
end $$;
drop trigger if exists analytics_kv_keep_forever on public.analytics_kv;
create trigger analytics_kv_keep_forever after update or delete on public.analytics_kv
  for each row when (split_part(old.key, ':', 1) in ('probability', 'call'))
  execute function public.keep_forever_kv();

-- 2b. z244: a shorter copy of the same thesis is refused (see the header)
create or replace function public.keep_forever_no_stale() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  if coalesce(current_setting('valuatio.admin_erase', true), '') = 'on' then
    return new;
  end if;
  if old.key = new.key and jsonb_typeof(old.value) = 'object' and jsonb_typeof(new.value) = 'object'
     and (old.value ->> 'id') is not distinct from (new.value ->> 'id')
     and ((case when jsonb_typeof(new.value -> 'probTimeline') = 'array' then jsonb_array_length(new.value -> 'probTimeline') else 0 end)
            < (case when jsonb_typeof(old.value -> 'probTimeline') = 'array' then jsonb_array_length(old.value -> 'probTimeline') else 0 end)
       or (case when jsonb_typeof(new.value -> 'snapshots') = 'array' then jsonb_array_length(new.value -> 'snapshots') else 0 end)
            < (case when jsonb_typeof(old.value -> 'snapshots') = 'array' then jsonb_array_length(old.value -> 'snapshots') else 0 end)) then
    insert into public.kept_rows (tbl, op, row_key, reason, old_row, by_role)
    values ('analytics_kv', 'UPDATE', new.key, 'refused: a shorter copy of the same thesis (a stale device) - the stored one stays',
            to_jsonb(new), public.kept_rows_actor());
    return old;
  end if;
  return new;
end $$;
drop trigger if exists analytics_kv_no_stale_thesis on public.analytics_kv;
create trigger analytics_kv_no_stale_thesis before update on public.analytics_kv
  for each row when (split_part(old.key, ':', 1) = 'probability')
  execute function public.keep_forever_no_stale();

create or replace function public.keep_forever_port() returns trigger
language plpgsql security definer set search_path = '' as $$
declare why text;
begin
  if tg_op = 'DELETE' then
    why := 'deleted';
  elsif old.id is distinct from new.id then
    why := 'renamed to ' || new.id;
  elsif old.id like 'txn:%' and old.position is distinct from new.position then
    why := 'transaction changed (transactions are immutable)';
  end if;
  if why is not null then
    insert into public.kept_rows (tbl, op, row_key, reason, old_row, by_role)
    values ('portfolio_positions', tg_op, old.id, why, to_jsonb(old), public.kept_rows_actor());
  end if;
  return null;
end $$;
drop trigger if exists portfolio_positions_keep_forever on public.portfolio_positions;
create trigger portfolio_positions_keep_forever after update or delete on public.portfolio_positions
  for each row execute function public.keep_forever_port();

revoke all on function public.kept_rows_actor() from public, anon, authenticated;
revoke all on function public.kept_rows_append_only() from public, anon, authenticated;
revoke all on function public.keep_forever_kv() from public, anon, authenticated;
revoke all on function public.keep_forever_port() from public, anon, authenticated;
revoke all on function public.keep_forever_no_stale() from public, anon, authenticated;

-- 3. self-check ---------------------------------------------------------------------------------------------------
create or replace function public.integrity_selfcheck() returns jsonb
language plpgsql stable set search_path = '' as $$
declare
  probs text[] := array[]::text[];
  r record;
  w text;
  p text;
  kept bigint;
  kept_last timestamptz;
  allow_grant constant text[] := array[
    'analytics_kv/authenticated/INSERT', 'analytics_kv/authenticated/UPDATE',
    'portfolio_positions/authenticated/INSERT', 'portfolio_positions/authenticated/UPDATE',
    'portfolio_positions/authenticated/DELETE',
    'firms/authenticated/INSERT', 'firms/authenticated/UPDATE', 'analysts/authenticated/INSERT', 'analysts/authenticated/UPDATE',
    'analyst_firm_tenure/authenticated/INSERT', 'analyst_firm_tenure/authenticated/UPDATE',
    'analyst_calls/authenticated/INSERT', 'analyst_calls/authenticated/UPDATE',
    'admin_feedback/authenticated/INSERT'];                                               -- z348: his change notes (admin_feedback.sql)
  allow_policy constant text[] := array[
    'analytics_kv/analytics_kv_owner_insert', 'analytics_kv/analytics_kv_owner_update',   -- z318
    'portfolio_positions/portfolio_positions_owner_all',
    'firms/firms_owner_insert', 'firms/firms_owner_update', 'analysts/analysts_owner_insert', 'analysts/analysts_owner_update',
    'analyst_firm_tenure/analyst_firm_tenure_owner_insert', 'analyst_firm_tenure/analyst_firm_tenure_owner_update',
    'analyst_calls/analyst_calls_owner_insert', 'analyst_calls/analyst_calls_owner_update',
    'admin_feedback/admin_feedback_owner_insert'];                                        -- z348
  -- z318: who may read the tables that hold his own rows (theses, calls, portfolio, their kept versions)
  private_tbl constant text[] := array['analytics_kv', 'portfolio_positions', 'kept_rows', 'admin_feedback'];
  allow_read constant text[] := array[
    'analytics_kv/analytics_kv_anon_read', 'analytics_kv/analytics_kv_owner_read',
    'portfolio_positions/portfolio_positions_owner_all', 'kept_rows/kept_rows_owner_read',
    'admin_feedback/admin_feedback_owner_read'];                                          -- z348
  want_trig constant text[] := array[
    'analytics_kv/analytics_kv_keep_forever', 'portfolio_positions/portfolio_positions_keep_forever',
    'kept_rows/kept_rows_no_edit', 'kept_rows/kept_rows_no_truncate', 'analytics_kv/analytics_kv_no_stale_thesis'];
  analyst_tbl constant text[] := array['firms', 'analysts', 'analyst_firm_tenure', 'analyst_calls'];   -- z246, once applied
begin
  for r in select c.oid, c.relname, c.relrowsecurity from pg_catalog.pg_class c
           where c.relnamespace = 'public'::regnamespace and c.relkind in ('r', 'p') order by c.relname loop
    if not r.relrowsecurity then
      probs := probs || format('RLS off: %s', r.relname);
    end if;
    foreach w in array array['anon', 'authenticated'] loop
      foreach p in array array['INSERT', 'UPDATE', 'DELETE', 'TRUNCATE'] loop
        if has_table_privilege(w, r.oid, p) and not (format('%s/%s/%s', r.relname, w, p) = any (allow_grant)) then
          probs := probs || format('%s may %s %s', w, p, r.relname);
        end if;
      end loop;
    end loop;
  end loop;
  for r in select pol.tablename, pol.policyname, pol.cmd from pg_catalog.pg_policies pol
           where pol.schemaname = 'public' and pol.cmd in ('INSERT', 'UPDATE', 'DELETE', 'ALL')
             and pol.roles && array['anon', 'authenticated', 'public']::name[] order by 1, 2 loop
    if not (format('%s/%s', r.tablename, r.policyname) = any (allow_policy)) then
      probs := probs || format('write policy %s on %s (%s)', r.policyname, r.tablename, r.cmd);
    end if;
  end loop;
  for r in select pol.tablename, pol.policyname, coalesce(btrim(pol.qual, '() '), 'true') as qual from pg_catalog.pg_policies pol
           where pol.schemaname = 'public' and pol.tablename = any (private_tbl) and pol.cmd in ('SELECT', 'ALL')
             and pol.roles && array['anon', 'authenticated', 'public']::name[] order by 1, 2 loop
    if r.qual = 'true' or not (format('%s/%s', r.tablename, r.policyname) = any (allow_read)) then
      probs := probs || format('read policy %s on %s may show his own rows to visitors', r.policyname, r.tablename);
    end if;
  end loop;
  for r in select pol.tablename, pol.policyname, pol.cmd from pg_catalog.pg_policies pol
           where pol.schemaname = 'storage' and pol.cmd in ('INSERT', 'UPDATE', 'DELETE', 'ALL')
             and pol.roles && array['anon', 'authenticated', 'public']::name[] order by 1, 2 loop
    probs := probs || format('storage write policy %s on %s (%s)', r.policyname, r.tablename, r.cmd);
  end loop;
  for r in select f.proname from pg_catalog.pg_proc f
           where f.pronamespace = 'public'::regnamespace and f.prosecdef
             and (has_function_privilege('anon', f.oid, 'execute') or has_function_privilege('authenticated', f.oid, 'execute'))
           order by 1 loop
    probs := probs || format('SECURITY DEFINER function %s callable by anon / authenticated', r.proname);
  end loop;
  for r in select c.relname from pg_catalog.pg_class c
           where c.relnamespace = 'public'::regnamespace and c.relkind in ('v', 'm')
             and not coalesce(c.reloptions && array['security_invoker=true', 'security_invoker=on', 'security_invoker=1'], false)
             and has_table_privilege('anon', c.oid, 'SELECT') order by 1 loop
    probs := probs || format('view %s runs as its owner and anon can read it', r.relname);
  end loop;
  foreach w in array want_trig loop
    if not exists (select 1 from pg_catalog.pg_trigger t join pg_catalog.pg_class c on c.oid = t.tgrelid
                   where c.relnamespace = 'public'::regnamespace and c.relname = split_part(w, '/', 1)
                     and t.tgname = split_part(w, '/', 2) and t.tgenabled <> 'D') then
      probs := probs || format('keep-forever trigger missing or off: %s', w);
    end if;
  end loop;
  foreach w in array analyst_tbl loop
    if to_regclass('public.' || w) is not null then
      foreach p in array array['_stamp', '_kept_as_made', '_no_truncate', '_keep_forever'] loop
        if not exists (select 1 from pg_catalog.pg_trigger t join pg_catalog.pg_class c on c.oid = t.tgrelid
                       where c.relnamespace = 'public'::regnamespace and c.relname = w
                         and t.tgname = w || p and t.tgenabled <> 'D') then
          probs := probs || format('keep-forever trigger missing or off: %s/%s', w, w || p);
        end if;
      end loop;
      if has_table_privilege('service_role', ('public.' || w)::regclass, 'DELETE')
         or has_table_privilege('service_role', ('public.' || w)::regclass, 'TRUNCATE') then
        probs := probs || format('service_role may delete %s (analyst records are kept forever)', w);
      end if;
    end if;
  end loop;
  if to_regclass('public.kept_rows') is null then
    probs := probs || 'kept_rows missing'::text;
  else
    if has_table_privilege('anon', 'public.kept_rows', 'SELECT') then
      probs := probs || 'anon may read kept_rows'::text;
    end if;
    select count(*), max(k.kept_at) into kept, kept_last from public.kept_rows k;
  end if;
  return jsonb_build_object('ok', cardinality(probs) = 0, 'problems', to_jsonb(probs), 'kept', kept,
                            'keptLast', kept_last, 'build', 'z318', 'checkedAt', now());
end $$;
revoke all on function public.integrity_selfcheck() from public, anon, authenticated;
grant execute on function public.integrity_selfcheck() to service_role;
