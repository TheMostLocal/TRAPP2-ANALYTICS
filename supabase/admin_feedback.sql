-- ============================================================
--  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
--  >>> FILE PATH:   supabase/admin_feedback.sql
--
--  z335 (Opus, 12-29) - THE ADMIN FEEDBACK LOOP's table (STATUS ⏰ 155 (1), §1r entry 130). Collin 12-29 0841 ET: "an admin
--  feedback loop … where exactly I'm looking on a page … pushed into TRAPP2-FIRM and read by Claude and thrown into
--  STATUS.md … it would eliminate having to use X to relay messages."
--
--  Who can do what (RLS on; the anon key gets nothing at all):
--    a visitor (anon)                         nothing - no read, no write, no truncate
--    another signed-in account               nothing
--    the owner, signed in (public.app_owners) reads his notes; adds a note as himself
--    the pipelines' service key               everything (TRAPP2-FIRM's Feedback intake files notes and reports back)
--  A note is never deleted here: the intake marks it filed / done / dropped.
--
--  Not applied by Claude: Collin applies it (Supabase → SQL editor → run this file), or tells Claude to apply it as the
--  migration admin_feedback_z335. Safe to run twice. Needs public.app_owners (portfolio_owner_only.sql) with him on it.
--  Way back: drop table public.admin_feedback;  (the notes go with it - the FIX files in TRAPP2-FIRM stay)
-- ============================================================

create table if not exists public.admin_feedback (
  id           bigint generated always as identity primary key,
  created_at   timestamptz not null default now(),
  author       uuid not null default auth.uid(),
  page         text not null check (length(page) between 1 and 300),          -- 'Bets › Portfolio' - where he was
  spot         text check (spot is null or length(spot) <= 200),              -- the card or chart he pointed at
  category     text not null default 'change' check (category in ('bug', 'change', 'idea', 'data', 'question')),
  priority     text not null default 'soon' check (priority in ('now', 'soon', 'later')),
  note         text not null check (length(btrim(note)) between 3 and 8000),
  context      jsonb not null default '{}'::jsonb,                            -- app build, ticker on screen, viewport, units
  status       text not null default 'new' check (status in ('new', 'filed', 'in_progress', 'done', 'dropped')),
  filed_at     timestamptz,
  filed_path   text,                                                          -- 'FIX/2026-12-29-7-chart-and-card-differ.md'
  resolution   text,                                                          -- 'z336 - …' (what Claude built)
  resolved_at  timestamptz
);
create index if not exists admin_feedback_status_idx on public.admin_feedback (status, created_at);

alter table public.admin_feedback enable row level security;

revoke all on public.admin_feedback from anon, authenticated;
grant select, insert on public.admin_feedback to authenticated;               -- RLS below keeps it to the owner
grant all on public.admin_feedback to service_role;

drop policy if exists admin_feedback_owner_read on public.admin_feedback;
create policy admin_feedback_owner_read on public.admin_feedback for select to authenticated
  using (exists (select 1 from public.app_owners o where o.user_id = (select auth.uid())));

drop policy if exists admin_feedback_owner_insert on public.admin_feedback;
create policy admin_feedback_owner_insert on public.admin_feedback for insert to authenticated
  with check (author = (select auth.uid())
              and status = 'new' and filed_at is null and filed_path is null and resolution is null and resolved_at is null
              and exists (select 1 from public.app_owners o where o.user_id = (select auth.uid())));

comment on table public.admin_feedback is
  'z335: the owner''s notes from the app (where he was, what to change). TRAPP2-FIRM''s Feedback intake files each one into FIX/ and reports back.';
