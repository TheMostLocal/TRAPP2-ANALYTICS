-- ============================================================
--  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
--  >>> FILE PATH:   supabase/management_schema.sql   (Supabase project TRAPP2-PORT+ANALYTICS)
--  z228 - THE MANAGEMENT SCORE (owner 12-17: "Good management should be followed, bad management shown"; 12-18 1542 ET:
--  "Please start on the management scores now"). One row per company: the 0-100 score, its label, and every reason with
--  its filing link (pipeline/management_score.py -> data/sec/management.json). Written after each SEC run by the
--  pipeline with the service key; readable by anyone with the anon key (anon cannot write - z223's anon write lock).
--  Idempotent.
-- ============================================================
create table if not exists public.management_scores (
  ticker      text primary key,
  score       smallint check (score between 0 and 100),      -- null = not scored (too few filings read yet)
  label       text not null,                                 -- strong / steady / watch / weak / poor / not scored
  points      smallint,                                      -- the sum of the reasons' points (score = 60 + points, clamped)
  evidence    integer,                                       -- filings looked at (8-K events, 5.02 changes, Form 4 trades)
  reasons     jsonb not null default '[]'::jsonb,            -- [{pts, kind, text, date, url}] - the SEC filing for each
  "window"    jsonb not null default '{}'::jsonb,            -- what was read: k502 read?, events, form4, form144, plans, from, to
  why_not     text,                                          -- why a company is not scored
  version     smallint,
  as_of       timestamptz,
  updated_at  timestamptz not null default now()
);
create index if not exists management_scores_label_idx on public.management_scores (label);
create index if not exists management_scores_score_idx on public.management_scores (score);

alter table public.management_scores enable row level security;
do $$
begin
  if not exists (select 1 from pg_policies where schemaname = 'public' and tablename = 'management_scores' and policyname = 'management_scores_anon_read') then
    create policy management_scores_anon_read on public.management_scores for select to anon, authenticated using (true);
  end if;
end $$;
revoke insert, update, delete on public.management_scores from anon, authenticated;
grant select on public.management_scores to anon, authenticated;
