-- ============================================================
--  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
--  >>> FILE PATH:   supabase/theses_owner_only.sql
--
--  z318 (2026-12-26, built by Claude Duet, main channel - Collin's 12-26 1409 ET "Do all five", number 5: "Your theses
--  table: the change that hides it from visitors, ready for your OK"; STATUS §1r entries 22, 112 and 114, ⏰ 77 (c)).
--  Collin's yes, 12-26 1441 ET: "Yeah lock mine but not the ones made by analysts or banks".
--  APPLIED to PORT + ANALYTICS (gixshznhazbnsnwzmyrr) 12-26 1443 ET as migration theses_owner_only_z318: this file and
--  keep_forever.sql's section 3 (its sections 1 and 2 were live already). Safe to re-run, with the whole of
--  keep_forever.sql (z318) after it: every statement is idempotent.
--  Way back: theses_owner_only_rollback.sql.
--
--  Before (z223): public.analytics_kv holds two kinds of rows, and the public anon key - it ships in every browser -
--  could READ all of them and INSERT / UPDATE his:
--    probability:<TICKER>, call:<id>, calls:leaderboard:<window>   his theses, his logged calls and their scores
--    macro:*, regime:*                                             the pipelines' public market data
--  Now:
--    a visitor (anon)                    reads macro: and regime: rows, the calls made by a bank or an analyst and
--                                        their leaderboard; writes nothing
--    another signed-in account           the same as a visitor
--    the owner, signed in (app_owners)   reads every row; adds and changes probability:, call: and calls: rows
--    the pipelines (service key)         unchanged - the service key bypasses row-level security
--  Deleting stays off for every browser, his own included (z223), and keep_forever.sql's triggers are untouched: the
--  database still keeps the old version of a changed thesis or call.
--
--  Whose call it is: the call's source, by the app's own rule (pages/probability.js, the Calls scorecard) - source 'Me' is
--  his, any other name is a bank's or an analyst's. A call with no source counts as his. A leaderboard row holds every
--  source in one list, so it is public while it names banks and analysts only. Every thesis is his: a thesis doesn't
--  record who made it (an import saves the author as 'imported'); a bank's view belongs in Calls.
--  The public kinds are listed, not the private ones: a new kind of row is hidden from visitors until it is added to
--  analytics_kv_anon_read below. The rows carry no user id; ownership is the app_owners list, as for portfolio_positions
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

-- reads: what is public, for everyone; everything, for the owner
drop policy if exists analytics_kv_anon_read on public.analytics_kv;
create policy analytics_kv_anon_read on public.analytics_kv for select to anon, authenticated
  using (case split_part(key, ':', 1)
           when 'macro' then true
           when 'regime' then true
           when 'call' then                                              -- a bank's or an analyst's call, not his own
             coalesce(lower(btrim(value ->> 'source')), '') not in ('', 'me', 'unknown')
           when 'calls' then                                             -- a leaderboard that names no call of his own
             case when jsonb_typeof(value) = 'array' then not exists (
               select 1 from jsonb_array_elements(value) e
               where coalesce(lower(btrim(e ->> 'source')), '') in ('', 'me', 'unknown')) else false end
           else false end);
drop policy if exists analytics_kv_owner_read on public.analytics_kv;
create policy analytics_kv_owner_read on public.analytics_kv for select to authenticated
  using (exists (select 1 from public.app_owners o where o.user_id = (select auth.uid())));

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
