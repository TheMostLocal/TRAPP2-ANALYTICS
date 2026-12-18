-- z226 (2026-12-18): portfolio_positions is owner-only. Applied as migration
-- portfolio_owner_only_z226 on the PORT + ANALYTICS project.
-- The app signs in with Supabase Auth (Data Sources -> Portfolio). Only a
-- signed-in user listed in app_owners can read or change portfolio_positions.
-- Pipelines use the service key, which bypasses RLS. To add the owner after
-- they sign up, run (service role / SQL editor):
--   insert into public.app_owners(user_id, note)
--   select id, 'owner' from auth.users where email = '<owner email>';
create table if not exists public.app_owners (
  user_id uuid primary key references auth.users(id) on delete cascade,
  note text,
  added_at timestamptz not null default now()
);
alter table public.app_owners enable row level security;
drop policy if exists app_owners_self_read on public.app_owners;
create policy app_owners_self_read on public.app_owners for select to authenticated using (user_id = (select auth.uid()));
revoke insert, update, delete on public.app_owners from anon, authenticated;

drop policy if exists portfolio_positions_anon_rw on public.portfolio_positions;
drop policy if exists portfolio_positions_owner_all on public.portfolio_positions;
create policy portfolio_positions_owner_all on public.portfolio_positions for all to authenticated
  using (exists (select 1 from public.app_owners o where o.user_id = (select auth.uid())))
  with check (exists (select 1 from public.app_owners o where o.user_id = (select auth.uid())));
