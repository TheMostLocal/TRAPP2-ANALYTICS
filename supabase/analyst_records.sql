-- ============================================================
--  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
--  >>> FILE PATH:   supabase/analyst_records.sql
--
--  z246 (2026-12-22) - ANALYST RECORDS for the PORT + ANALYTICS project (gixshznhazbnsnwzmyrr). Build order #3
--  (TRAPP2-FIRM STATUS §1r entries 1, 2, 5, 19; the keep-forever rule, entry 3). Applied as migration
--  analyst_records_z246 together with keep_forever.sql (z246). Safe to re-run: every statement is idempotent.
--  Needs keep_forever.sql first (kept_rows, kept_rows_actor) and app_owners (portfolio_owner_only.sql).
--
--  firms                One row per bank or research firm: the canonical name, his 12-21 tier (bulge bracket,
--                       elite boutique, global bank, middle market; null = not on his list yet), kind (bank,
--                       advisory, research), home country, US ticker, home listing (RY.TO beside RY), and the
--                       nicknames as aliases (BofA, BAML, Merrill Lynch -> Bank of America; Evercore ISI -> Evercore).
--                       Seeded from the app's list (TRAPP2-Frontend analystcalls.js z246, 71 firms); the app adds a
--                       firm the first time one of its calls is saved.
--  analysts             One row per PERSON - never keyed by the name, two people can share one. A generated id, the
--                       name as written, and the source's own analyst id when a feed gives one (benzinga:<id>).
--  analyst_firm_tenure  An analyst's time at a firm: started, ended (open while there). A move closes the old row
--                       with its end date and opens a new one at the new firm; nothing is rewritten.
--  analyst_calls        One row per call. The firm is the firm AS OF THE CALL (a later move never changes it); the
--                       analyst when known - the call is then credited to both. Ticker, day, the move (raise, cut,
--                       upgrade, ... and any other move the same day), rating and target before / after, the earlier
--                       moves that week (history), the source (author, post date), the raw text and the write-up.
--                       A call is kept as made: only analyst_id (an analyst matched later) and superseded_by can be
--                       set, once each. The id is the app's key - firm|ticker|day|target|move - so the same call
--                       pasted twice is one row (the app inserts with ignore-duplicates).
--
--  Who may write: the signed-in owner (app_owners) adds and updates rows from the app; the pipelines with the service
--  key. Nobody deletes or truncates - not the service key either - unless an admin does it on purpose in the SQL editor
--  (begin; set local valuatio.admin_erase = 'on'; ...; commit;), as for kept_rows. Every update or delete keeps the old
--  row in kept_rows. Everyone may read: published bank calls are public research (STATUS §1r entry 22).
--  Not here yet: telling same-name analysts apart is a review step (entry 5: unsure matches go to Review, never merged).
-- ============================================================

-- 1. tables -------------------------------------------------------------------------------------------------------
create table if not exists public.firms (
  id            text primary key check (id ~ '^[a-z0-9][a-z0-9-]*$'),
  name          text not null check (length(btrim(name)) > 0),
  tier          text check (tier in ('bulge bracket', 'elite boutique', 'global bank', 'middle market')),
  kind          text,
  country       text check (country ~ '^[A-Z]{2}$'),
  ticker        text,
  home_listing  text,
  aliases       text[] not null default '{}',
  added_by      text,
  added_at      timestamptz not null default now()
);
comment on table public.firms is
  'z246 analyst records: one row per bank / research firm - his 12-21 tiers, nicknames as aliases. Kept forever. See TRAPP2-ANALYTICS supabase/analyst_records.sql.';

create table if not exists public.analysts (
  id            bigint generated always as identity primary key,
  name          text not null check (length(btrim(name)) > 0),
  source_key    text unique,
  note          text,
  added_by      text,
  added_at      timestamptz not null default now()
);
comment on table public.analysts is
  'z246 analyst records: one row per person (never keyed by the name alone; source_key = the feed''s own id). Kept forever.';

create table if not exists public.analyst_firm_tenure (
  id            bigint generated always as identity primary key,
  analyst_id    bigint not null references public.analysts (id),
  firm_id       text not null references public.firms (id),
  started_on    date,
  ended_on      date,
  source        text,
  added_by      text,
  added_at      timestamptz not null default now(),
  constraint analyst_firm_tenure_dates check (ended_on is null or started_on is null or ended_on >= started_on)
);
comment on table public.analyst_firm_tenure is
  'z246 analyst records: an analyst''s time at a firm. A move closes the row with ended_on and opens a new one. Kept forever.';

create table if not exists public.analyst_calls (
  id                text primary key check (length(id) between 3 and 200),
  firm_id           text not null references public.firms (id),
  analyst_id        bigint references public.analysts (id),
  analyst_name      text,
  ticker            text not null check (ticker ~ '^[A-Z0-9][A-Z0-9.-]{0,14}$'),
  call_date         date,
  action            text check (action in ('upgrade', 'downgrade', 'initiate', 'raise', 'cut', 'reiterate', 'affirm', 'maintain')),
  also              text[] not null default '{}',
  rating            text,
  rating_prior      text,
  target            numeric check (target is null or target > 0),
  target_prior      numeric check (target_prior is null or target_prior > 0),
  direction         text check (direction in ('bullish', 'bearish', 'neutral')),
  source            text,
  source_posted_at  date,
  raw               text,
  writeup           text,
  history           jsonb not null default '[]'::jsonb check (jsonb_typeof(history) = 'array'),
  build             text,
  superseded_by     text references public.analyst_calls (id),
  added_by          text,
  added_at          timestamptz not null default now(),
  constraint analyst_calls_not_self check (superseded_by is null or superseded_by <> id)
);
comment on table public.analyst_calls is
  'z246 analyst records: one row per call, credited to the firm as of the call and to the analyst when known. Kept as made: only analyst_id and superseded_by can be set, once each.';

create index if not exists analyst_calls_ticker_idx on public.analyst_calls (ticker, call_date desc);
create index if not exists analyst_calls_firm_idx on public.analyst_calls (firm_id, call_date desc);
create index if not exists analyst_calls_analyst_idx on public.analyst_calls (analyst_id) where analyst_id is not null;
create index if not exists analyst_calls_superseded_idx on public.analyst_calls (superseded_by) where superseded_by is not null;
create index if not exists analyst_firm_tenure_analyst_idx on public.analyst_firm_tenure (analyst_id, started_on);
create index if not exists analyst_firm_tenure_firm_idx on public.analyst_firm_tenure (firm_id);
create index if not exists analysts_name_idx on public.analysts (lower(name));

-- 2. who may read and write ---------------------------------------------------------------------------------------
alter table public.firms enable row level security;
alter table public.analysts enable row level security;
alter table public.analyst_firm_tenure enable row level security;
alter table public.analyst_calls enable row level security;
revoke all on table public.firms, public.analysts, public.analyst_firm_tenure, public.analyst_calls from anon, authenticated;
grant select on table public.firms, public.analysts, public.analyst_firm_tenure, public.analyst_calls to anon, authenticated;
grant insert, update on table public.firms, public.analysts, public.analyst_firm_tenure, public.analyst_calls to authenticated;
revoke delete, truncate on table public.firms, public.analysts, public.analyst_firm_tenure, public.analyst_calls from service_role;

do $$
declare t text;
begin
  foreach t in array array['firms', 'analysts', 'analyst_firm_tenure', 'analyst_calls'] loop
    execute format('drop policy if exists %I on public.%I', t || '_anon_read', t);
    execute format('create policy %I on public.%I for select to anon, authenticated using (true)', t || '_anon_read', t);
    execute format('drop policy if exists %I on public.%I', t || '_owner_insert', t);
    execute format('create policy %I on public.%I for insert to authenticated with check '
                   '(exists (select 1 from public.app_owners o where o.user_id = (select auth.uid())))', t || '_owner_insert', t);
    execute format('drop policy if exists %I on public.%I', t || '_owner_update', t);
    execute format('create policy %I on public.%I for update to authenticated '
                   'using (exists (select 1 from public.app_owners o where o.user_id = (select auth.uid()))) '
                   'with check (exists (select 1 from public.app_owners o where o.user_id = (select auth.uid())))', t || '_owner_update', t);
  end loop;
end $$;

-- 3. kept as made -------------------------------------------------------------------------------------------------
-- who added a row and when: set by the database, not by the client (a client note is kept in brackets: "authenticated (app z246)")
create or replace function public.analyst_records_stamp() returns trigger
language plpgsql security definer set search_path = '' as $$
declare who text := public.kept_rows_actor();
begin
  new.added_by := who || case when new.added_by is not null and btrim(new.added_by) <> '' and new.added_by <> who
                              then ' (' || left(btrim(new.added_by), 40) || ')' else '' end;
  new.added_at := now();
  return new;
end $$;

-- what may change: firms and analysts (archived when they do) but never their id or who added them; a tenure only gets
-- its end date (once); a call only its analyst_id and superseded_by (once each). Deletes and truncates are refused.
-- An admin does any of it on purpose with set local valuatio.admin_erase = 'on'.
create or replace function public.analyst_records_guard() returns trigger
language plpgsql set search_path = '' as $$
declare
  o jsonb;
  n jsonb;
  free text[];
begin
  if coalesce(current_setting('valuatio.admin_erase', true), '') = 'on' then
    if tg_level = 'STATEMENT' then return null; end if;
    if tg_op = 'DELETE' then return old; end if;
    return new;
  end if;
  if tg_op <> 'UPDATE' then
    raise exception '% is kept forever (z246): % refused; an admin does it on purpose with: set local valuatio.admin_erase = ''on''',
      tg_table_name, lower(tg_op) using errcode = 'insufficient_privilege';
  end if;
  free := case tg_table_name
            when 'firms' then array['name', 'tier', 'kind', 'country', 'ticker', 'home_listing', 'aliases']
            when 'analysts' then array['name', 'source_key', 'note']
            when 'analyst_firm_tenure' then array['ended_on']
            when 'analyst_calls' then array['analyst_id', 'superseded_by']
            else array[]::text[] end;
  o := to_jsonb(old) - free;
  n := to_jsonb(new) - free;
  if n is distinct from o then
    raise exception '% row % is kept as made (z246): only % can change', tg_table_name, old.id, array_to_string(free, ', ')
      using errcode = 'insufficient_privilege';
  end if;
  if tg_table_name in ('analyst_firm_tenure', 'analyst_calls') then
    -- set once: a value already there stays
    if exists (select 1 from jsonb_each(to_jsonb(old)) e
               where e.key = any (free) and e.value <> 'null'::jsonb and e.value is distinct from (to_jsonb(new) -> e.key)) then
      raise exception '% row %: % can be set once, not changed', tg_table_name, old.id, array_to_string(free, ', ')
        using errcode = 'insufficient_privilege';
    end if;
  end if;
  return new;
end $$;

-- the old version of every changed or (admin-)deleted row goes to kept_rows
create or replace function public.keep_forever_analyst() returns trigger
language plpgsql security definer set search_path = '' as $$
declare why text;
begin
  if tg_op = 'UPDATE' then
    if to_jsonb(new) = to_jsonb(old) then return null; end if;
    select 'changed: ' || string_agg(e.key, ', ' order by e.key) into why
      from jsonb_each(to_jsonb(new)) e where e.value is distinct from (to_jsonb(old) -> e.key);
  else
    why := 'deleted';
  end if;
  insert into public.kept_rows (tbl, op, row_key, reason, old_row, by_role)
  values (tg_table_name, tg_op, old.id::text, why, to_jsonb(old), public.kept_rows_actor());
  return null;
end $$;

do $$
declare t text;
begin
  foreach t in array array['firms', 'analysts', 'analyst_firm_tenure', 'analyst_calls'] loop
    execute format('drop trigger if exists %I on public.%I', t || '_stamp', t);
    execute format('create trigger %I before insert on public.%I for each row execute function public.analyst_records_stamp()', t || '_stamp', t);
    execute format('drop trigger if exists %I on public.%I', t || '_kept_as_made', t);
    execute format('create trigger %I before update or delete on public.%I for each row execute function public.analyst_records_guard()', t || '_kept_as_made', t);
    execute format('drop trigger if exists %I on public.%I', t || '_no_truncate', t);
    execute format('create trigger %I before truncate on public.%I for each statement execute function public.analyst_records_guard()', t || '_no_truncate', t);
    execute format('drop trigger if exists %I on public.%I', t || '_keep_forever', t);
    execute format('create trigger %I after update or delete on public.%I for each row execute function public.keep_forever_analyst()', t || '_keep_forever', t);
  end loop;
end $$;
revoke all on function public.analyst_records_stamp() from public, anon, authenticated;
revoke all on function public.analyst_records_guard() from public, anon, authenticated;
revoke all on function public.keep_forever_analyst() from public, anon, authenticated;

-- 4. the firms (TRAPP2-Frontend analystcalls.js z246: his 25 tiered firms + every call-tracker and screenshot firm) ---
insert into public.firms (id, name, tier, kind, country, ticker, home_listing, aliases, added_by) values
  ('jpmorgan', 'J.P. Morgan', 'bulge bracket', 'bank', 'US', 'JPM', null, array['JPMorgan', 'JP Morgan', 'J.P.Morgan', 'JPMorgan Chase', 'JPM', 'J.P. Morgan Securities']::text[], 'seed z246'),
  ('goldman-sachs', 'Goldman Sachs', 'bulge bracket', 'bank', 'US', 'GS', null, array['Goldman', 'GS', 'Goldman Sachs & Co']::text[], 'seed z246'),
  ('morgan-stanley', 'Morgan Stanley', 'bulge bracket', 'bank', 'US', 'MS', null, array['MS', 'Morgan Stanley & Co']::text[], 'seed z246'),
  ('bank-of-america', 'Bank of America', 'bulge bracket', 'bank', 'US', 'BAC', null, array['BofA', 'BOFA', 'BoA', 'BAML', 'BofA Securities', 'BofA Global Research', 'Bank of America Securities', 'Merrill Lynch', 'BofA Merrill Lynch', 'Bank of America Merrill Lynch']::text[], 'seed z246'),
  ('citi', 'Citi', 'bulge bracket', 'bank', 'US', 'C', null, array['Citigroup', 'Citibank', 'Citi Research']::text[], 'seed z246'),
  ('centerview', 'Centerview Partners', 'elite boutique', 'advisory', 'US', null, null, array['Centerview']::text[], 'seed z246'),
  ('evercore', 'Evercore', 'elite boutique', 'advisory', 'US', 'EVR', null, array['Evercore ISI', 'Evercore Partners', 'ISI']::text[], 'seed z246'),
  ('lazard', 'Lazard', 'elite boutique', 'advisory', 'US', 'LAZ', null, array['Lazard Freres', 'Lazard Frères']::text[], 'seed z246'),
  ('moelis', 'Moelis & Company', 'elite boutique', 'advisory', 'US', 'MC', null, array['Moelis', 'Moelis & Co']::text[], 'seed z246'),
  ('pjt', 'PJT Partners', 'elite boutique', 'advisory', 'US', 'PJT', null, array['PJT']::text[], 'seed z246'),
  ('perella-weinberg', 'Perella Weinberg Partners', 'elite boutique', 'advisory', 'US', 'PWP', null, array['Perella Weinberg', 'Perella']::text[], 'seed z246'),
  ('qatalyst', 'Qatalyst Partners', 'elite boutique', 'advisory', 'US', null, null, array['Qatalyst']::text[], 'seed z246'),
  ('wells-fargo', 'Wells Fargo', 'global bank', 'bank', 'US', 'WFC', null, array['Wells', 'Wells Fargo Securities', 'WFS']::text[], 'seed z246'),
  ('rbc', 'RBC', 'global bank', 'bank', 'CA', 'RY', 'RY.TO', array['RBC Capital Markets', 'RBC Capital', 'Royal Bank of Canada']::text[], 'seed z246'),
  ('bnp-paribas', 'BNP Paribas', 'global bank', 'bank', 'FR', 'BNPQY', 'BNP.PA', array['BNP', 'BNP Paribas Exane', 'Exane BNP Paribas', 'Exane']::text[], 'seed z246'),
  ('hsbc', 'HSBC', 'global bank', 'bank', 'GB', 'HSBC', 'HSBA.L', array['HSBC Global Research', 'HSBC Securities']::text[], 'seed z246'),
  ('mizuho', 'Mizuho', 'global bank', 'bank', 'JP', 'MFG', '8411.T', array['Mizuho Securities', 'Mizuho Financial']::text[], 'seed z246'),
  ('mufg', 'MUFG', 'global bank', 'bank', 'JP', 'MUFG', '8306.T', array['Mitsubishi UFJ', 'MUFG Securities', 'Mitsubishi UFJ Financial']::text[], 'seed z246'),
  ('nomura', 'Nomura', 'global bank', 'bank', 'JP', 'NMR', '8604.T', array['Nomura Securities', 'Nomura Instinet', 'Instinet']::text[], 'seed z246'),
  ('jefferies', 'Jefferies', 'middle market', 'bank', 'US', 'JEF', null, array['Jefferies Group', 'Jefferies LLC']::text[], 'seed z246'),
  ('houlihan-lokey', 'Houlihan Lokey', 'middle market', 'advisory', 'US', 'HLI', null, array['Houlihan']::text[], 'seed z246'),
  ('william-blair', 'William Blair', 'middle market', 'bank', 'US', null, null, array['Wm Blair', 'Blair']::text[], 'seed z246'),
  ('piper-sandler', 'Piper Sandler', 'middle market', 'bank', 'US', 'PIPR', null, array['Piper', 'Piper Jaffray']::text[], 'seed z246'),
  ('raymond-james', 'Raymond James', 'middle market', 'bank', 'US', 'RJF', null, array['RayJay', 'Raymond James Financial']::text[], 'seed z246'),
  ('baird', 'Baird', 'middle market', 'bank', 'US', null, null, array['Robert W. Baird', 'RW Baird', 'R.W. Baird']::text[], 'seed z246'),
  ('ubs', 'UBS', null, 'bank', 'CH', 'UBS', null, array['UBS Securities', 'UBS Global Research']::text[], 'seed z246'),
  ('barclays', 'Barclays', null, 'bank', 'GB', 'BCS', null, array['Barclays Capital']::text[], 'seed z246'),
  ('deutsche-bank', 'Deutsche Bank', null, 'bank', 'DE', 'DB', null, array['Deutsche', 'DB Research', 'DBK']::text[], 'seed z246'),
  ('wedbush', 'Wedbush', null, 'research', 'US', null, null, array['Wedbush Securities']::text[], 'seed z246'),
  ('bernstein', 'Bernstein', null, 'research', 'US', null, null, array['Sanford C. Bernstein', 'AllianceBernstein', 'Bernstein Research', 'Societe Generale Bernstein']::text[], 'seed z246'),
  ('rosenblatt', 'Rosenblatt', null, 'research', 'US', null, null, array['Rosenblatt Securities']::text[], 'seed z246'),
  ('susquehanna', 'Susquehanna', null, 'research', 'US', null, null, array['SIG', 'Susquehanna Financial', 'Susquehanna International']::text[], 'seed z246'),
  ('lynx-equity', 'Lynx Equity', null, 'research', 'CA', null, null, array['Lynx Equity Strategies', 'Lynx']::text[], 'seed z246'),
  ('cantor-fitzgerald', 'Cantor Fitzgerald', null, 'bank', 'US', null, null, array['Cantor']::text[], 'seed z246'),
  ('bmo', 'BMO Capital Markets', null, 'bank', 'CA', 'BMO', null, array['BMO Capital', 'BMO', 'Bank of Montreal']::text[], 'seed z246'),
  ('freedom-capital', 'Freedom Capital', null, 'research', 'US', null, null, array['Freedom Capital Markets', 'Freedom Broker']::text[], 'seed z246'),
  ('td-cowen', 'TD Cowen', null, 'bank', 'US', null, null, array['Cowen', 'TD Securities', 'Cowen and Company']::text[], 'seed z246'),
  ('melius', 'Melius Research', null, 'research', 'US', null, null, array['Melius']::text[], 'seed z246'),
  ('needham', 'Needham', null, 'research', 'US', null, null, array['Needham & Company', 'Needham & Co']::text[], 'seed z246'),
  ('keybanc', 'KeyBanc Capital Markets', null, 'bank', 'US', 'KEY', null, array['KeyBanc', 'Key Banc', 'KeyBank']::text[], 'seed z246'),
  ('oppenheimer', 'Oppenheimer', null, 'bank', 'US', 'OPY', null, array['Oppenheimer & Co']::text[], 'seed z246'),
  ('stifel', 'Stifel', null, 'bank', 'US', 'SF', null, array['Stifel Nicolaus', 'Stifel Financial']::text[], 'seed z246'),
  ('truist', 'Truist Securities', null, 'bank', 'US', 'TFC', null, array['Truist']::text[], 'seed z246'),
  ('loop-capital', 'Loop Capital', null, 'research', 'US', null, null, array['Loop Capital Markets', 'Loop']::text[], 'seed z246'),
  ('guggenheim', 'Guggenheim', null, 'bank', 'US', null, null, array['Guggenheim Securities']::text[], 'seed z246'),
  ('macquarie', 'Macquarie', null, 'bank', 'AU', null, null, array['Macquarie Capital', 'Macquarie Research']::text[], 'seed z246'),
  ('morningstar', 'Morningstar', null, 'research', 'US', 'MORN', null, array[]::text[], 'seed z246'),
  ('argus', 'Argus Research', null, 'research', 'US', null, null, array['Argus']::text[], 'seed z246'),
  ('daiwa', 'Daiwa', null, 'bank', 'JP', null, null, array['Daiwa Securities', 'Daiwa Capital Markets']::text[], 'seed z246'),
  ('smbc-nikko', 'SMBC Nikko', null, 'bank', 'JP', null, null, array['SMBC', 'Nikko']::text[], 'seed z246'),
  ('scotiabank', 'Scotiabank', null, 'bank', 'CA', 'BNS', null, array['Scotia', 'Bank of Nova Scotia', 'Scotia Capital']::text[], 'seed z246'),
  ('cibc', 'CIBC', null, 'bank', 'CA', 'CM', null, array['CIBC World Markets', 'CIBC Capital Markets']::text[], 'seed z246'),
  ('canaccord', 'Canaccord Genuity', null, 'bank', 'CA', null, null, array['Canaccord']::text[], 'seed z246'),
  ('btig', 'BTIG', null, 'research', 'US', null, null, array[]::text[], 'seed z246'),
  ('benchmark', 'Benchmark', null, 'research', 'US', null, null, array['The Benchmark Company', 'Benchmark Co']::text[], 'seed z246'),
  ('da-davidson', 'D.A. Davidson', null, 'research', 'US', null, null, array['DA Davidson', 'Davidson']::text[], 'seed z246'),
  ('northland', 'Northland Capital Markets', null, 'research', 'US', null, null, array['Northland']::text[], 'seed z246'),
  ('craig-hallum', 'Craig-Hallum', null, 'research', 'US', null, null, array['Craig Hallum']::text[], 'seed z246'),
  ('roth', 'Roth Capital', null, 'research', 'US', null, null, array['Roth MKM', 'ROTH', 'Roth Capital Partners']::text[], 'seed z246'),
  ('hc-wainwright', 'H.C. Wainwright', null, 'research', 'US', null, null, array['HC Wainwright', 'H.C. Wainwright & Co']::text[], 'seed z246'),
  ('citizens-jmp', 'Citizens JMP', null, 'research', 'US', null, null, array['JMP Securities', 'JMP', 'Citizens']::text[], 'seed z246'),
  ('telsey', 'Telsey Advisory', null, 'research', 'US', null, null, array['Telsey', 'Telsey Advisory Group']::text[], 'seed z246'),
  ('redburn', 'Rothschild & Co Redburn', null, 'research', 'GB', null, null, array['Redburn', 'Redburn Atlantic']::text[], 'seed z246'),
  ('berenberg', 'Berenberg', null, 'bank', 'DE', null, null, array['Joh. Berenberg', 'Berenberg Bank']::text[], 'seed z246'),
  ('societe-generale', 'Societe Generale', null, 'bank', 'FR', null, null, array['SocGen', 'Société Générale']::text[], 'seed z246'),
  ('credit-suisse', 'Credit Suisse', null, 'bank', 'CH', null, null, array['CS', 'Credit-Suisse']::text[], 'seed z246'),
  ('new-street', 'New Street Research', null, 'research', 'GB', null, null, array['New Street']::text[], 'seed z246'),
  ('moffettnathanson', 'MoffettNathanson', null, 'research', 'US', null, null, array['Moffett Nathanson']::text[], 'seed z246'),
  ('seaport', 'Seaport Research Partners', null, 'research', 'US', null, null, array['Seaport', 'Seaport Global']::text[], 'seed z246'),
  ('arete', 'Arete Research', null, 'research', 'GB', null, null, array['Arete']::text[], 'seed z246'),
  ('tigress', 'Tigress Financial', null, 'research', 'US', null, null, array['Tigress Financial Partners']::text[], 'seed z246')
on conflict (id) do nothing;
