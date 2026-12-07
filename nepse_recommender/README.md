# NEPSE Recommender

Daily NEPSE stock recommendations with **honest, reproducible backtests**: a sync job that loads open NEPSE data into **Supabase**, a Python **backend** (strategy engine + REST API), and an interactive **frontend** dashboard.

> Research and education only. Not financial advice. The strategies here have only worked in bull phases, and the market gate is closed most days; the dashboard says so.

```
open NEPSE data repo ──daily 17:00 NPT──▶ GitHub Actions ──▶ Supabase (Postgres)
 (menaceXnadin/nepse-historical-         sync + analytics        adjusted_daily_prices, daily_prices, nepse_index,
  market-data-csv, ShareHub candles)            │                 nb_* tables (recommendations, outcomes, snapshots)
                                                ├──▶ nb_snapshots (dashboard JSON)  ──▶ backend API  /api/*  (X-API-Key)
                                                └──▶ frontend/data/dashboard.json   ──▶ static frontend (GitHub Pages / any host)
```

## What's inside
| Path | What |
|---|---|
| `backend/app/sync.py` | open data repo → Supabase (`daily_prices` raw, `adjusted_daily_prices` bonus/right adjusted, `nepse_index`, `nb_stock_meta`) |
| `backend/app/engine.py`, `priceaction.py` | Trend-Leader Compression Breakout + price-action plans (entry, stop, 2 exits) |
| `backend/app/spec_strategy.py`, `spec_report.py` | the PDF spec strategy `NEPSE_TREND_FIB_VOL_BREADTH_V1` (variants A/B/C), its backtest, today's signals and the forward watchlist |
| `backend/app/learn.py` | grades every past recommendation against real prices; weekly re-tune with a promotion rule (only switches if clearly better) |
| `backend/app/snapshot.py`, `jobs.py` | builds the dashboard JSON; CLI (`sync`, `backfill`, `daily`, `snapshot`, `retune`, `health`) |
| `backend/app/api.py` | FastAPI read-only API, protected by `X-API-Key` |
| `frontend/` | static dashboard (overview, buy watchlist, spec strategy, charts, screener, compare, paper portfolio) |
| `supabase/migrations/` | additive SQL (tables prefixed `nb_`; your existing tables are not altered) |

## Setup (about 15 minutes)
1. **Create the tables.** Supabase Dashboard → SQL Editor → paste `supabase/migrations/0001_nepse_recommender_tables.sql` → Run.
2. **Secrets.** `cp .env.example .env` and fill it in (`.env` is git-ignored). You need the **service-role key** (Project Settings → API Keys). Put the same two values in GitHub: *Settings → Secrets and variables → Actions → New repository secret*: `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`. (`bash scripts/publish_to_github.sh` does this from your local `.env`.)
3. **First load.** GitHub → *Actions → daily-sync → Run workflow → command `backfill`* (loads 2019-01-01 to today, then builds the first snapshot).
4. **Daily.** From then on it runs by itself at **17:00 Nepal time, Monday to Friday** (cron `15 11 * * 1-5` UTC) with an 18:30 backup run. All writes are upserts, so repeats are harmless.
5. **Frontend.** Repository variable `DEPLOY_PAGES=true` publishes `frontend/` to GitHub Pages (private-repo Pages needs a paid GitHub plan; otherwise host `frontend/` anywhere, e.g. Netlify/Vercel, using the `dashboard-snapshot` workflow artifact or the API).

Local run: `pip install -r backend/requirements-dev.txt && make test`. Offline demo with no Supabase: with no keys set the code uses a local SQLite file with the same table names.

## Secrets: how they are handled
- Real keys live **only** in `.env` (local) and GitHub Actions secrets. `.env` is in `.gitignore`; `.env.example` has placeholders only.
- `scripts/check_no_secrets.sh` runs in CI and fails the build if a key-shaped string or `.env` is committed.
- The **service-role key bypasses row-level security**: it is used only by the sync job and backend. The frontend never receives it. Every new `nb_*` table has RLS enabled with no policies, so the public/anon key can read none of them.
- `frontend/config.js` is public by nature. In API mode the `apiKey` there is visible to every visitor: use it for a read-only key and rotate it if shared. Static `data/dashboard.json` mode needs no key.

## Data quality notes (found in your Supabase project)
- `daily_prices` is **unadjusted**: bonus/right issues look like price crashes (hundreds of daily moves beyond the 10% limit). All analytics here read **`adjusted_daily_prices`**, which this sync fills.
- `stocks.instrument_type` is empty and `stocks.sector` is `UNKNOWN`. The sync stores a proper classification in `nb_stock_meta`. Set `SYNC_FIX_INSTRUMENT_TYPES=true` for a `backfill` run if you also want `stocks.instrument_type` filled (it only updates that one column).
- Debentures, mutual funds and promoter shares are never written to the price tables by this sync.

## Known limits
- End-of-day data from an unofficial open mirror (itself a scrape of ShareHub Nepal); not live prices. Verify with your broker.
- No order execution. Entries/exits are plans for paper trading. NEPSE has no short selling, so "weak" means avoid/sell.
- Costs modelled: brokerage slabs, SEBON, DP; sensitivity runs add 0.3% slippage per side and 7.5% short-term capital gains tax. Circuit-limit locks are only partly modelled.
