-- NEPSE Recommender: additive tables only (prefix nb_). Existing tables (daily_prices, adjusted_daily_prices, stocks, nepse_index,
-- quarterly_reports, recommendation_*, strategy_*) are NOT altered by this migration. Safe to run more than once.

create table if not exists public.nb_stock_meta (
  symbol text primary key, name text, sector text, instrument_type text);                      -- classification from the open NEPSE data repo

create table if not exists public.nb_recommendations (
  rec_date date not null, symbol text not null, kind text not null,                            -- BUY | AVOID | LONGTERM | PA | SPEC_A | SPEC_B | SPEC_C
  score numeric, price numeric, stop numeric, t1 numeric, confidence text, note text,
  primary key (rec_date, symbol, kind));

create table if not exists public.nb_rec_outcomes (                                           -- each recommendation graded against what NEPSE really did
  rec_date date not null, symbol text not null, kind text not null, checked_on date,
  status text, ret numeric, days integer, vs_index numeric,
  primary key (rec_date, symbol, kind));

create table if not exists public.nb_model_params (id text primary key, params text, updated date, note text);   -- active strategy settings (weekly re-tune)
create table if not exists public.nb_backtest_runs (run_date date not null, name text not null, metrics text, primary key (run_date, name));
create table if not exists public.nb_snapshots (                                              -- the dashboard document served to the frontend/API
  kind text not null, snapshot_date date not null, payload text not null, generated_at timestamptz default now(),
  primary key (kind, snapshot_date));
create index if not exists nb_recommendations_date_idx on public.nb_recommendations (rec_date desc);
create index if not exists nb_snapshots_latest_idx on public.nb_snapshots (kind, snapshot_date desc);

-- Row level security ON with no policies: the browser/anon key can read nothing; only the server-side service-role key (which bypasses RLS) can.
alter table public.nb_stock_meta enable row level security;
alter table public.nb_recommendations enable row level security;
alter table public.nb_rec_outcomes enable row level security;
alter table public.nb_model_params enable row level security;
alter table public.nb_backtest_runs enable row level security;
alter table public.nb_snapshots enable row level security;
