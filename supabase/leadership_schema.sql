-- ============================================================
--  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
--  >>> FILE PATH:   supabase/leadership_schema.sql   (Supabase project TRAPP2-PORT+ANALYTICS)
--  z219 - THE LEADERSHIP DATABASE (owner 12-17: "When a director leaves or gets hired and it's noticed in the 8-K it
--  needs to update the leadership database … If there isn't please make one in supabase to track and follow").
--  Written by pipeline/sec_leadership_sync.py after each SEC run (service key); readable by anyone with the anon key.
--  Sources, in order of authority: 8-K Item 5.02 (who left / was appointed / elected / reinstated, effective when),
--  then Form 4 titles, Form 144 relationships, the 10-Q's 10b5-1 table. A person is one row across companies
--  (person_key = the name key: 'colette-kress'; cik when a form gives it).
--  Applied by Claude through the Supabase connector 2026-12-17 (migration 'z219_leadership'); idempotent.
-- ============================================================
create table if not exists public.leadership_people (
  person_key  text primary key,
  name        text not null,
  cik         bigint,
  updated_at  timestamptz not null default now()
);

create table if not exists public.leadership_roles (
  role_id       text primary key,                  -- ticker|person_key|title|start (or '-')
  ticker        text not null,
  person_key    text not null references public.leadership_people(person_key) on delete cascade,
  title         text not null,                     -- canonical: CEO, CFO, Chair, Director, Interim CEO, EVP …
  kind          text not null,                     -- officer / director
  status        text not null,                     -- current / interim / former / reported (Form 4 / 144, no 8-K)
  start_date    date,
  end_date      date,
  end_inferred  boolean not null default false,    -- ended because a successor was appointed (not stated outright)
  end_note      text,
  source        text not null,                     -- 8-K / Form 4 / Form 144
  acc           text,                              -- the filing that set it
  as_of         date,                              -- Form 4 / 144: the latest filing that reported the title
  updated_at    timestamptz not null default now()
);
create index if not exists leadership_roles_ticker on public.leadership_roles (ticker);
create index if not exists leadership_roles_person on public.leadership_roles (person_key);

create table if not exists public.leadership_events (
  event_id    text primary key,                    -- acc|person_key|action|titles
  ticker      text not null,
  person_key  text not null references public.leadership_people(person_key) on delete cascade,
  name        text not null,
  action      text not null,                       -- appointed / elected / reinstated / resigned / terminated / not standing
  titles      text[] not null default '{}',
  interim     boolean not null default false,
  effective   date,
  filed       date,
  acc         text not null,
  url         text,
  sentence    text,                                -- the 8-K sentence it was read from
  created_at  timestamptz not null default now()
);
create index if not exists leadership_events_ticker on public.leadership_events (ticker, effective desc);
create index if not exists leadership_events_person on public.leadership_events (person_key, effective desc);

create table if not exists public.leadership_review (
  acc         text primary key,                    -- an 8-K Item 5.02 with no change recognised: a person reads it
  ticker      text not null,
  filed       date,
  event_date  date,
  excerpt     text,
  resolved    boolean not null default false,
  created_at  timestamptz not null default now()
);

create table if not exists public.insider_sales_144 (
  acc           text primary key,
  ticker        text not null,
  person_key    text,
  seller        text not null,
  seller_cik    bigint,
  relationship  text[] not null default '{}',
  broker        text,
  shares        numeric,
  value         numeric,
  price         numeric,
  pct_out       numeric,
  sale_date     date,
  filed         date,
  plan_date     date,                              -- Rule 10b5-1 plan adopted
  acquired      jsonb,
  past3m        jsonb,
  remarks       text,
  updated_at    timestamptz not null default now()
);
create index if not exists insider_sales_144_ticker on public.insider_sales_144 (ticker, filed desc);
create index if not exists insider_sales_144_person on public.insider_sales_144 (person_key, filed desc);

create table if not exists public.sec_filing_digest (
  acc         text primary key,                    -- the newest 10-Q / 10-K read per company
  ticker      text not null,
  form        text,
  period      date,
  filed       date,
  url         text,
  digest      jsonb,                               -- quarter / prior / balance / split / concentration / plans / text
  updated_at  timestamptz not null default now()
);
create index if not exists sec_filing_digest_ticker on public.sec_filing_digest (ticker, period desc);

-- who holds what now, per company (8-K first; Form 4 / 144 titles where no 8-K said)
create or replace view public.leadership_current with (security_invoker = true) as
  select r.ticker, r.title, r.kind, r.status, r.start_date, r.source, r.acc, r.as_of, p.person_key, p.name, p.cik
  from public.leadership_roles r join public.leadership_people p using (person_key)
  where r.status in ('current', 'interim', 'reported');

do $$
declare t text;
begin
  foreach t in array array['leadership_people','leadership_roles','leadership_events','leadership_review','insider_sales_144','sec_filing_digest'] loop
    execute format('alter table public.%I enable row level security', t);
    if not exists (select 1 from pg_policies where schemaname = 'public' and tablename = t and policyname = t || '_anon_read') then
      execute format('create policy %I on public.%I for select to anon, authenticated using (true)', t || '_anon_read', t);
    end if;
  end loop;
end $$;
