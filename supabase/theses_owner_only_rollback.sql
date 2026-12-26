-- ============================================================
--  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
--  >>> FILE PATH:   supabase/theses_owner_only_rollback.sql
--
--  z318 - THE WAY BACK for theses_owner_only.sql: the policies and grants on public.analytics_kv exactly as they were
--  before it (z223 + z241). It makes his theses and calls readable, and changeable, by any visitor again, so run it only
--  if the lock breaks something he needs, and only on Collin's yes. No row is touched in either direction.
--  The z318 self-check (keep_forever.sql §3) then says so on the Home card, on purpose. To quiet it as well, re-apply
--  keep_forever.sql from before z318 (commit 2386c42).
-- ============================================================

set local lock_timeout = '5s';

drop policy if exists analytics_kv_signed_in_read on public.analytics_kv;
drop policy if exists analytics_kv_owner_insert on public.analytics_kv;
drop policy if exists analytics_kv_owner_update on public.analytics_kv;
drop policy if exists analytics_kv_anon_read on public.analytics_kv;
drop policy if exists analytics_kv_anon_insert_app on public.analytics_kv;
drop policy if exists analytics_kv_anon_update_app on public.analytics_kv;

create policy analytics_kv_anon_read on public.analytics_kv for select to anon, authenticated using (true);
create policy analytics_kv_anon_insert_app on public.analytics_kv for insert to anon, authenticated
  with check (split_part(key, ':', 1) in ('probability', 'call', 'calls'));
create policy analytics_kv_anon_update_app on public.analytics_kv for update to anon, authenticated
  using (split_part(key, ':', 1) in ('probability', 'call', 'calls'))
  with check (split_part(key, ':', 1) in ('probability', 'call', 'calls'));

grant insert, update on table public.analytics_kv to anon, authenticated;
