-- ============================================================
--  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
--  >>> FILE PATH:   supabase/news_articles.sql
--
--  z336 (Opus, 12-29) - THE NEWS STORE (STATUS ⏰ 155 (2), §1r entry 130). Collin 12-29 0841 ET: "articles should just
--  load… over an hour for the whole book… store it better… the bot should scan and cache them (ticker, summary, headline,
--  author, everything in it - new products, scandals, buzz)… analyst target prices said verbatim…"
--
--  One row per story (id = sha1 of the canonical URL), written ONLY by the pipeline (.github/workflows/news.yml ->
--  pipeline/fetch_news.py --all --supabase, every 2 hours on weekdays): the app reads it in a few requests instead of
--  2,845 browser fetches, and the bot / RAG reads the same rows.
--    a visitor / any account   read (news is public; the app's anon key reads it)
--    the service key           writes (upsert on id; rows published over NEWS_KEEP_DAYS ago - 180 - are pruned)
--  news_buzz: articles per ticker in the last 24 h and 7 days, and 24 h against the 7-day daily pace.
--
--  Not applied by Claude: Collin applies it (Supabase → SQL editor → run this file) or tells Claude to apply it as the
--  migration news_articles_z336. Safe to run twice. Size: about 1 KB a story (the DB is ~102 MB of 500 on 12-29).
--  Way back: drop view public.news_buzz; drop table public.news_articles;  (the app falls back to news/latest.json)
-- ============================================================

create table if not exists public.news_articles (
  id             text primary key,                                  -- sha1(canonical URL), 20 hex
  url            text not null,
  headline       text not null,
  summary        text,
  author         text,                                              -- the byline the text carries (else null: the source)
  source         text,                                              -- the publisher (Reuters, Motley Fool, PR Newswire …)
  ticker         text not null default '',                          -- the ticker it is about ('' = general news / to review)
  tickers        text[] not null default '{}',                      -- every ticker it is about, on evidence only
  topics         text[] not null default '{}',                      -- analyst, earnings, guidance, product, legal, mna, award, …
  targets        jsonb not null default '[]'::jsonb,                -- analyst price targets: value, from, action, rating, firm,
                                                                    --   analyst, by {kind: analyst|firm|consensus|author}, quote
                                                                    --   (the sentence word for word), where, on, ticker
  product        text,
  award_of       text,
  published_at   timestamptz not null,
  time_check     text not null default 'ok' check (time_check in ('ok', 'future', 'estimated', 'old')),
  first_seen_at  timestamptz not null default now(),                -- not in the pipeline's rows: an update keeps it
  fetched_at     timestamptz,
  via            text,
  confident      boolean not null default false,
  suggested      text
);
create index if not exists news_articles_published_idx on public.news_articles (published_at desc);
create index if not exists news_articles_ticker_idx on public.news_articles (ticker, published_at desc);
create index if not exists news_articles_tickers_idx on public.news_articles using gin (tickers);

alter table public.news_articles enable row level security;
revoke all on public.news_articles from anon, authenticated;
grant select on public.news_articles to anon, authenticated;
grant all on public.news_articles to service_role;

drop policy if exists news_articles_read on public.news_articles;
create policy news_articles_read on public.news_articles for select to anon, authenticated using (true);

create or replace view public.news_buzz with (security_invoker = true) as
  select t as ticker,
         count(*) filter (where n.published_at > now() - interval '24 hours') as n24h,
         count(*) as n7d,
         round(count(*) filter (where n.published_at > now() - interval '24 hours')::numeric / greatest(count(*)::numeric / 7, 1), 2) as pace
    from public.news_articles n, unnest(n.tickers) as t
   where n.published_at > now() - interval '7 days'
   group by t;
revoke all on public.news_buzz from anon, authenticated;
grant select on public.news_buzz to anon, authenticated, service_role;

comment on table public.news_articles is
  'z336: the news store - one row per story, written by TRAPP2-ANALYTICS news.yml (fetch_news.py --supabase); the app and the bot read it.';
