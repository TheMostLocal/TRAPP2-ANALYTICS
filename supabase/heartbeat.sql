-- ============================================================
--  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
--  >>> FILE PATH:   supabase/heartbeat.sql
--  THE HEARTBEAT (z161, z163, z172, z217, z217.1): starts the loops from Supabase when GitHub's scheduler doesn't.
--  GitHub created only a few of the scheduled runs on 10-26..10-30; since z168 every loop keeps itself alive
--  Monday-Friday once started - this makes sure each one STARTS (Monday mornings, or after any break).
--  pg_cron (Supabase's built-in scheduler) calls GitHub's "run workflow" API through pg_net; a start while a loop
--  is already running just queues behind it (never two at once).
--
--  Run in the PORT+ANALYTICS Supabase project -> SQL Editor, in two steps:
--   1. once, with your token (fine-grained PAT; resource owner TheMostLocal; repositories TRAPP2, TRAPP2-1, TRAPP2-2,
--      TRAPP2-3, TRAPP2-4, TRAPP2-5, TRAPP2-6, TRAPP2-BOT, TRAPP2-OPTIONS, TRAPP2-ANALYTICS, TRAPP2-QUANT; permission Actions: Read and write):
--        select vault.create_secret('github_pat_...', 'gh_dispatch_token');
--      (to replace it later: select vault.update_secret((select id from vault.secrets where name = 'gh_dispatch_token'), 'github_pat_...');)
--   2. this whole file (safe to re-run: it replaces the jobs by name).
--  Check:  select * from public.heartbeat_books;                 (z217: one row per book - in the job? GitHub's last answer)
--          select jobname, schedule from cron.job order by 1;     (7 valuatio-* jobs since z217.1)
--          select * from public.heartbeat_recent;                (what GitHub answered each kick; 204 = started)
--  Stop:   select cron.unschedule(jobname) from cron.job where jobname like 'valuatio-%';
--
--  z217: TRAPP2-4 got no Monday start on 11-16, 11-30, 12-07 or 12-14 while TRAPP2-3 started at 08:07:30 UTC each
--  time - the kick never reached it. Most likely the live valuatio-intraday job is still the pre-z178 one (cron.schedule
--  only changes when this file is run again); else the token can't reach TRAPP2-4. heartbeat_books tells the two apart
--  (in_job, then GitHub's answer), and the kick at the end of this file tests the token on TRAPP2-4 right away.
--
--  z217.1: TRAPP2-1 is off GitHub (repository access blocked since 11-24; it runs on the local runner), so the
--  heartbeat no longer kicks it: out of valuatio-intraday and heartbeat_books, and valuatio-fx-crypto (which only
--  kicked TRAPP2-1's fx-crypto-refresh.yml) is unscheduled. Nothing TRAPP2-1's local runner writes is touched.
--  If GitHub restores the repo, put 'TRAPP2-1' back in both lists and the valuatio-fx-crypto job.
--
--  z377: TRAPP2-4 split over TRAPP2-4, TRAPP2-5 and TRAPP2-6. Add the two new repos to the token's repository list on GitHub
--  (the token itself stays the same), then run this whole file again: both are kicked once at the end, and heartbeat_books
--  shows GitHub's answer for each within a minute. A repo that doesn't exist yet only logs 'not found'.
-- ============================================================

create extension if not exists pg_cron;
create extension if not exists pg_net;

-- z172: every kick is logged, so heartbeat_recent can show GitHub's answer next to it (RLS on, no policy: the API's
-- anon / authenticated roles see nothing; the SQL editor does)
create table if not exists public.heartbeat_log (
  id          bigserial primary key,
  at          timestamptz not null default now(),
  repo        text,
  workflow    text,
  request_id  bigint
);
alter table public.heartbeat_log enable row level security;
revoke all on table public.heartbeat_log from anon, authenticated;

create or replace function public.kick_workflow(repo text, workflow text)
returns bigint
language plpgsql
security definer
set search_path = public, extensions, vault, net
as $$
declare
  tok text;
  req bigint;
begin
  select decrypted_secret into tok from vault.decrypted_secrets where name = 'gh_dispatch_token' limit 1;
  if tok is null then
    raise notice 'gh_dispatch_token is not in the vault - see the top of supabase/heartbeat.sql';
    insert into public.heartbeat_log (repo, workflow, request_id) values (repo, workflow, null);
    return null;
  end if;
  select net.http_post(
    url     := format('https://api.github.com/repos/TheMostLocal/%s/actions/workflows/%s/dispatches', repo, workflow),
    body    := jsonb_build_object('ref', 'main'),
    headers := jsonb_build_object('Authorization', 'Bearer ' || tok, 'Accept', 'application/vnd.github+json',
                                  'X-GitHub-Api-Version', '2022-11-28', 'User-Agent', 'valuatio-heartbeat',
                                  'Content-Type', 'application/json'),
    timeout_milliseconds := 10000
  ) into req;
  insert into public.heartbeat_log (repo, workflow, request_id) values (repo, workflow, req);
  return req;
end;
$$;
revoke all on function public.kick_workflow(text, text) from public, anon, authenticated;

-- z217: GitHub's answer in words - one place, used by both views below
create or replace function public.heartbeat_meaning(request_id bigint, reply_id bigint, status_code int, error_msg text, content text)
returns text
language sql
immutable
set search_path = ''          -- z217.1: Supabase advisor 0011 (it reads no tables)
as $$
  select case when request_id is null then 'no token in the vault (step 1)'
              when reply_id is null then 'no reply yet (or older than ~6 h - pg_net keeps replies that long)'
              when status_code = 204 then 'started (or queued behind the running job)'
              when status_code = 401 then 'token rejected - expired or mistyped: make a new one, then vault.update_secret'
              when status_code = 403 then 'token lacks Actions: Read and write on this repo'
              when status_code = 404 then 'not found - is this repo in the token? is the workflow file named so?'
              when status_code = 422 then 'the workflow has no manual (workflow_dispatch) trigger'
              else coalesce(error_msg, left(content, 160)) end
$$;
revoke all on function public.heartbeat_meaning(bigint, bigint, int, text, text) from public, anon, authenticated;

-- what each kick got back, newest first (pg_net keeps replies about 6 hours)
create or replace view public.heartbeat_recent with (security_invoker = true) as
  select l.at, l.repo, l.workflow, r.status_code,
         public.heartbeat_meaning(l.request_id, r.id, r.status_code, r.error_msg, r.content::text) as meaning
    from public.heartbeat_log l
    left join net._http_response r on r.id = l.request_id
   order by l.at desc
   limit 60;
revoke all on public.heartbeat_recent from anon, authenticated;

-- z217: one row per book - is it in the live valuatio-intraday job, and what did GitHub answer its latest intraday kick.
-- in_job reads the job as it runs now (cron.job), not this file, so a job scheduled from an older copy shows up here.
create or replace view public.heartbeat_books with (security_invoker = true) as
  with books(repo) as (values ('TRAPP2'), ('TRAPP2-2'), ('TRAPP2-3'), ('TRAPP2-4'), ('TRAPP2-5'), ('TRAPP2-6')),   -- z377: + -5, -6 · z217.1: - TRAPP2-1 (local runner)
       latest as (
         select distinct on (l.repo) l.repo, l.at, l.request_id, r.id as reply_id, r.status_code, r.error_msg, r.content::text as content
           from public.heartbeat_log l
           left join net._http_response r on r.id = l.request_id
          where l.workflow = 'intraday.yml'
          order by l.repo, l.at desc)
  select b.repo,
         coalesce((select bool_or(position(quote_literal(b.repo) in j.command) > 0)
                     from cron.job j where j.jobname = 'valuatio-intraday'), false) as in_job,
         k.at as last_kick,
         k.status_code,
         case when not coalesce((select bool_or(position(quote_literal(b.repo) in j.command) > 0)
                                   from cron.job j where j.jobname = 'valuatio-intraday'), false)
                then 'NOT in valuatio-intraday - run this whole file again'
              when k.at is null then 'in the job, no kick logged in the last 7 days'
              else public.heartbeat_meaning(k.request_id, k.reply_id, k.status_code, k.error_msg, k.content) end as meaning
    from books b
    left join latest k on k.repo = b.repo
   order by b.repo;
revoke all on public.heartbeat_books from anon, authenticated;

-- times are UTC (pg_cron); each covers EDT and EST - the loops keep their own Eastern-time rules.
select cron.schedule('valuatio-intraday', '7 8-23 * * 1-5',
  $$ select public.kick_workflow(r, 'intraday.yml') from unnest(array['TRAPP2', 'TRAPP2-2', 'TRAPP2-3', 'TRAPP2-4', 'TRAPP2-5', 'TRAPP2-6']) as r $$);   -- z377: + -5, -6 · z178: + TRAPP2-4 · z217.1: - TRAPP2-1 (local runner)
-- z217.1: TRAPP2-1's FX / crypto refresh runs on the local runner; GitHub can't run it (repo blocked since 11-24)
select cron.unschedule(jobname) from cron.job where jobname = 'valuatio-fx-crypto';
select cron.schedule('valuatio-bot', '21 12-21 * * 1-5',
  $$ select public.kick_workflow('TRAPP2-BOT', 'bot_loop.yml') $$);
select cron.schedule('valuatio-options', '13 13-20 * * 1-5',
  $$ select public.kick_workflow('TRAPP2-OPTIONS', 'options-loop.yml') $$);
select cron.schedule('valuatio-health', '29,59 * * * *',
  $$ select public.kick_workflow('TRAPP2-ANALYTICS', 'health.yml') $$);
-- z163: the quant engine - 0920 ET either way (it waits inside the job when early)
select cron.schedule('valuatio-quant-engine', '20 13,14 * * 1-5',
  $$ select public.kick_workflow('TRAPP2-QUANT', 'engine.yml') $$);
-- z172: the quant backtest (the gate) every weekday evening - 1845 EST / 1945 EDT
select cron.schedule('valuatio-quant-backtest', '45 23 * * 1-5',
  $$ select public.kick_workflow('TRAPP2-QUANT', 'backtest.yml') $$);
-- z172: keep a week of the log
select cron.schedule('valuatio-heartbeat-prune', '5 4 * * *',
  $$ delete from public.heartbeat_log where at < now() - interval '7 days' $$);

-- z217: kick a book once now, so heartbeat_books has GitHub's answer for it within a minute (a start while its loop
-- runs only queues behind it; outside the session window it does one pass and stops). z377: the two new books
select public.kick_workflow(r, 'intraday.yml') from unnest(array['TRAPP2-5', 'TRAPP2-6']) as r;
