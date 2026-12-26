-- z223 (12-18): the public anon key (it ships in the browser) could insert, update and delete the pipeline's analytics.
-- Now: research_grades and regime_snapshots are read-only to anon (the pipelines write them with the service key, which
-- bypasses RLS); analytics_kv lets anon write only the app's own rows (probability:, call:, calls:) and delete nothing.
-- portfolio_positions (PORT) and bot_trades (BOT project) keep anon write: the app writes them from the browser with no
-- sign-in, so locking them needs auth in the app first.
-- z318: the three analytics_kv policies below are replaced by theses_owner_only.sql (his theses and own calls are his alone).
--   Don't run this file on its own again: it would open them back up. A re-run stops at the first "create policy".
-- Applied to gixshznhazbnsnwzmyrr 2026-12-18 after TRAPP2-Frontend z223 stopped the app pushing grades/regime/regime:*.

drop policy if exists research_grades_anon_rw on public.research_grades;
create policy research_grades_anon_read on public.research_grades for select to anon, authenticated using (true);

drop policy if exists regime_snapshots_anon_rw on public.regime_snapshots;
create policy regime_snapshots_anon_read on public.regime_snapshots for select to anon, authenticated using (true);

drop policy if exists analytics_kv_anon_rw on public.analytics_kv;
create policy analytics_kv_anon_read on public.analytics_kv for select to anon, authenticated using (true);
create policy analytics_kv_anon_insert_app on public.analytics_kv for insert to anon, authenticated
  with check (split_part(key, ':', 1) in ('probability', 'call', 'calls'));
create policy analytics_kv_anon_update_app on public.analytics_kv for update to anon, authenticated
  using (split_part(key, ':', 1) in ('probability', 'call', 'calls'))
  with check (split_part(key, ':', 1) in ('probability', 'call', 'calls'));
