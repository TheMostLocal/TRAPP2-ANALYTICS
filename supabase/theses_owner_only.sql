-- ============================================================
--  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
--  >>> FILE PATH:   supabase/theses_owner_only.sql
--
--  z318 (2026-12-26, built by Claude Duet, main channel - Collin's 12-26 1409 ET "Do all five", number 5: "Your theses
--  table: the change that hides it from visitors, ready for your OK"; STATUS §1r entries 22 and 112, ⏰ 77 (c)).
--  NOT APPLIED. Apply to PORT + ANALYTICS (gixshznhazbnsnwzmyrr) as migration theses_owner_only_z318 only on Collin's
--  yes: this file, then keep_forever.sql (z318), as one migration. Safe to re-run: every statement is idempotent.
--  Way back: theses_owner_only_rollback.sql.
--
--  Before (z223): public.analytics_kv holds two kinds of rows, and the public anon key - it ships in every browser -
--  could READ all of them and INSERT / UPDATE his:
--    probability:<TICKER>, call:<id>, calls:leaderboard:<window>   his theses, his logged calls and their scores
--    macro:*, regime:*                                             the pipelines' public market data
--  Now:
--    a visitor (anon)                    reads macro: and regime: rows only, writes nothing
--    another signed-in account           the same as a visitor
--    the owner, signed in (app_owners)   reads every row; adds and changes probability:, call: and calls: rows
--    the pipelines (service key)         unchanged - the service key bypasses row-level security
--  Deleting stays off for every browser, his own included (z223), and keep_forever.sql's triggers are untouched: the
--  database still keeps the old version of a changed thesis or call.
--
--  The public kinds are listed, not the private ones: a new kind of row is hidden from visitors until it is added to
--  BOTH read policies below. The rows carry no user id; ownership is the app_owners list, as for portfolio_positions
--  (z226) and the analyst records (z246).
-- ============================================================

set local lock_timeout = '5s';                  -- a busy table: give up cleanly rather than hold the pipelines up

do $$                                           -- never lock him out: no owner on the list = nothing changes
begin
  if not exists (select 1 from public.app_owners o join auth.users u on u.id = o.user_id) then
    raise exception 'app_owners has no signed-up owner: add him first (portfolio_owner_only.sql), then run this';
  end if;
end $$;

alter table public.analytics_kv enable row level security;

-- reads: one policy per role
drop policy if exists analytics_kv_anon_read on public.analytics_kv;
create policy analytics_kv_anon_read on public.analytics_kv for select to anon
  using (split_part(key, ':', 1) in ('macro', 'regime'));
drop policy if exists analytics_kv_signed_in_read on public.analytics_kv;
create policy analytics_kv_signed_in_read on public.analytics_kv for select to authenticated
  using (split_part(key, ':', 1) in ('macro', 'regime')
         or exists (select 1 from public.app_owners o where o.user_id = (select auth.uid())));

-- writes: the signed-in owner, his own kinds of rows only
drop policy if exists analytics_kv_anon_insert_app on public.analytics_kv;
drop policy if exists analytics_kv_anon_update_app on public.analytics_kv;
drop policy if exists analytics_kv_owner_insert on public.analytics_kv;
create policy analytics_kv_owner_insert on public.analytics_kv for insert to authenticated
  with check (split_part(key, ':', 1) in ('probability', 'call', 'calls')
              and exists (select 1 from public.app_owners o where o.user_id = (select auth.uid())));
drop policy if exists analytics_kv_owner_update on public.analytics_kv;
create policy analytics_kv_owner_update on public.analytics_kv for update to authenticated
  using (split_part(key, ':', 1) in ('probability', 'call', 'calls')
         and exists (select 1 from public.app_owners o where o.user_id = (select auth.uid())))
  with check (split_part(key, ':', 1) in ('probability', 'call', 'calls')
              and exists (select 1 from public.app_owners o where o.user_id = (select auth.uid())));

-- the grants underneath: anon reads (its policy decides which rows) and holds no write at all
revoke insert, update, delete, truncate, references, trigger on table public.analytics_kv from anon;
grant select on table public.analytics_kv to anon, authenticated;
grant insert, update on table public.analytics_kv to authenticated;
