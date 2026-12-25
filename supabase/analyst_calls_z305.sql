-- ============================================================
--  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
--  >>> FILE PATH:   supabase/analyst_calls_z305.sql
--
--  z305 (2026-12-25, built by Claude Duet, main channel - Collin's 12-25 1236 ET pick "Analyst calls database").
--  NOT APPLIED. Apply as migration analyst_calls_z305 only on Collin's yes. Safe to re-run: every statement is
--  idempotent. Needs analyst_records.sql (z246) first.
--
--  What it adds to public.analyst_calls (the z297 parser already reads all of these; until now they lived only in the
--  browser):
--    horizon            the day a target is for (an end-of-year target -> the last weekday of that year; "mid-2027"
--                       -> the last weekday of June). Null when the post names none.
--    desk               a bank's own desk or arm as written ("UBS Global Wealth Management" beside "UBS Global
--                       Research") - the two stay two calls (Collin, 12-25 1212 ET "Both yes").
--    target_low / high  a range target as written ("7,400-7,600"); target holds its midpoint (the same 12-25 answer).
--    ticker_as_written  the symbol in the post when the app read it as another (SPY 7,500 -> ^GSPC, the index level).
--  And widens the ticker check so an index (^GSPC) can be saved: the z246 check '^[A-Z0-9][A-Z0-9.-]{0,14}$' refused
--  any S&P 500 target the parser maps to the index, and with it the whole batch it was sent in.
--
--  Nothing is deleted or rewritten. The new columns are set when a call is inserted and are not in the keep-forever
--  trigger's 'free' list, so - like every other column - they stay as made.
-- ============================================================

alter table public.analyst_calls add column if not exists horizon date;
alter table public.analyst_calls add column if not exists desk text;
alter table public.analyst_calls add column if not exists target_low numeric;
alter table public.analyst_calls add column if not exists target_high numeric;
alter table public.analyst_calls add column if not exists ticker_as_written text;

do $$
begin
  if not exists (select 1 from pg_constraint where conname = 'analyst_calls_range_check' and conrelid = 'public.analyst_calls'::regclass) then
    alter table public.analyst_calls add constraint analyst_calls_range_check
      check ((target_low is null or target_low > 0) and (target_high is null or target_high > 0)
             and (target_low is null or target_high is null or target_low <= target_high));
  end if;
  if not exists (select 1 from pg_constraint where conname = 'analyst_calls_desk_check' and conrelid = 'public.analyst_calls'::regclass) then
    alter table public.analyst_calls add constraint analyst_calls_desk_check check (desk is null or length(btrim(desk)) between 1 and 120);
  end if;
end $$;

-- the ticker check: the same symbols as before, plus an index's leading ^ (^GSPC, ^NDX)
alter table public.analyst_calls drop constraint if exists analyst_calls_ticker_check;
alter table public.analyst_calls add constraint analyst_calls_ticker_check
  check (ticker ~ '^\^?[A-Z0-9][A-Z0-9.=-]{0,14}$');

create index if not exists analyst_calls_horizon_idx on public.analyst_calls (ticker, horizon) where horizon is not null;

comment on column public.analyst_calls.horizon is 'z305: the day the target is for (the parser''s horizon); null when the post names none';
comment on column public.analyst_calls.desk is 'z305: the bank''s desk or arm as written; two desks of one bank are two calls';
comment on column public.analyst_calls.target_low is 'z305: a range target''s low end as written (target = the midpoint)';
comment on column public.analyst_calls.target_high is 'z305: a range target''s high end as written (target = the midpoint)';
comment on column public.analyst_calls.ticker_as_written is 'z305: the symbol in the post when the app read it as another (SPY 7,500 -> ^GSPC)';
