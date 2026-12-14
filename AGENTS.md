# AGENTS.md

Guidance for AI coding agents working in this repository.

## What this is

A personal fitness dashboard (single deployment, multi-user) tracking body
composition, recovery, cycling/running, nutrition, and gym training. A FastAPI
API (`api/`) serves a React app (`web/`) from one origin. Data lives in SQLite
and is synced from Strava, FatSecret, Hevy, and Ultrahuman, sent by the Health Auto Export
app or an iOS Shortcut (Apple Health), or imported from CSV/JSON files (Apple Health, Garmin,
Ultrahuman, gym logs).

It is a git repository; commit only when asked (or as part of an agreed step).

## Setup and run

```bash
source .venv/bin/activate      # venv already exists at .venv/, Python 3.11-ish
pip install -r requirements.txt
python scripts/init_db.py      # creates/migrates db/fitness.db from db/schema.sql
.venv/bin/uvicorn api.main:app --host 127.0.0.1 --port 8000
npm --prefix web install && npm --prefix web run dev   # http://localhost:5173, proxies /api
```

Docker: `docker compose up --build` starts one service, `api` (FastAPI on 127.0.0.1:8000,
also serving the compiled React app from `web/dist` via `api/web_app.py`), from an image with
a Node build stage for `web/`, running as uid 10001, with `.env`, `data/`, `db/` mounted as
volumes. The server copy lives in `/srv/fitness-dashboard` on the VPS (SSH alias `fitness`),
behind Cloudflare Tunnel; `scripts/deploy.sh` pushes code there and never overwrites the
server's database. A systemd timer there runs `scripts/sync_all.py` twice a day
(`deploy/systemd/`). `docs/plan-fastapi-react.md` records how the app got here (it was a
Streamlit app until step 9) and what is left.

Tests: `.venv/bin/python -m unittest discover -s tests -t .` (standard-library `unittest`;
`tests/asgi_client.py` calls the app in-process, so no extra HTTP package is needed). Check
the web app with `npm --prefix web run build` (TypeScript + Vite). There is no
linter/formatter config.

## Architecture

- `api/` — FastAPI app (`api/main.py`), routes in `api/routes/` (one per page, plus
  `settings`, `integrations` for Strava/FatSecret sign-in, `imports`, `ingest` for the
  Shortcut, `auth`); week selection in `api/weeks.py`, metric cards and daily/weekly series
  in `api/history.py`, the `current_user` dependency in `api/deps.py`. Endpoints read data
  with an explicit username, or wrap code that relies on `active_username()` in
  `with as_user(user):`. `api/web_app.py` serves `web/dist` for every other path.
- `src/config.py` — loads `.env` (via `python-dotenv`, with a manual fallback
  parser if the package is missing), exposes `env()` and derived constants
  (`TARGET_WEIGHT_LB`, nutrition targets, `DATABASE_URL` path resolution, etc.).
- `src/database.py` — all SQLite access. Uses raw `sqlite3` + `pandas`
  (`pd.read_sql_query`), not an ORM. `init_db()` runs `db/schema.sql` and then in-place
  migrations — see "Schema changes" below.
- `src/accounts.py` — users, passwords, sessions and lockout. Passwords are
  PBKDF2-SHA256 hashes stored in the `DASHBOARD_USERS` env var (`user:hash,user2:hash2`),
  generated with `scripts/hash_password.py`. `sign_in()` applies the lockout (5 failures in
  15 minutes per username). Sessions are random tokens, stored hashed in `user_sessions` and
  carried in the HttpOnly, SameSite=Strict `dashboard_auth` cookie. Never put the token in a
  URL. `as_user(username)` scopes `active_username()` to a request or a sync.
- `src/syncs.py` — runs one service's sync for one user and records it in `sync_runs`
  (used by Settings' "Sync now", in the background, and by `scripts/sync_all.py`; one running
  sync per user and service).
- `src/oauth_states.py` — one-time `state` values for signing in with Strava/FatSecret
  (`api/routes/integrations.py`): the callback arrives without the SameSite=Strict session
  cookie, so the state says whose sign-in it is. `STRAVA_CONNECT=paste` makes Strava return
  to localhost and the user pastes that address into Settings (for a Strava API app whose
  single callback domain belongs to another site).
- `src/api_tokens.py` — long-lived personal tokens for machine clients (the
  iOS Shortcut), stored hashed in `api_tokens`, created from Settings (or
  `scripts/create_ingest_token.py`). `src/apple_health_ingest.py` parses what the Shortcut
  sends and upserts daily rows into `body_metrics` (source `apple_health`);
  `src/health_auto_export.py` turns the Health Auto Export app's JSON
  (`POST /api/ingest/health-auto-export`, same token) into the same samples.
- `src/strava.py`, `src/fatsecret.py`, `src/hevy.py`, `src/ultrahuman.py` —
  one module per external API (auth/token refresh + fetch + normalize into
  the local schema).
- `src/metrics.py`, `src/coach.py`, `src/weeks.py` — derived stats, the coach-style weekly
  summary shown on the Dashboard, and calendar-week helpers.
- `web/` — the React app (Vite + React 19 + TypeScript + Tailwind v4 + Recharts).
  `src/api.ts` (fetch helpers and response types; a 401 anywhere signs the app out),
  `src/auth.tsx` (session state), `src/router.tsx` (tiny History-API router), `src/nav.ts`
  (pages and Settings), `src/layout.tsx` (sidebar, phone tab bar, `PageHeader`/`PageBody`),
  `src/components.tsx` (week picker, metric cards, `useWeekData`), `src/trends.tsx` (chart
  range picker, trend cards, `SettingsCard`), `src/charts.tsx`, `src/pages/`.
- `scripts/` — standalone CLI entry points (DB init, OAuth flows, syncs,
  importers, password hashing, tokens, weekly summary, deploy). Run with
  `python scripts/<name>.py`. The importers are also used by Settings' file import.

## Multi-user data model

Every user-facing table (`body_metrics`, `ultrahuman_daily`,
`strava_activities`, `nutrition_daily`, `gym_sessions`, `planned_rides`) has a `username`
column and is scoped by it. `src.accounts.active_username()` returns the user set by
`as_user()` (an API request, a sync), falling back to `DEFAULT_DATA_USERNAME`
(`jfcoronado`, the original single-user default) in scripts.
`src.database.USER_SCOPED_TABLES` is the source of truth for which
tables get this treatment; `read_table()`/`upsert_dataframe()` apply the
`username` filter/column automatically based on that dict.

Per-user API credentials (Strava refresh token, FatSecret access token, Hevy
API key, Ultrahuman token) live in the `user_credentials` SQLite table via
`get_user_credential()`/`set_user_credential()`; `.env` values only serve as a fallback for
the default user. App-level OAuth client IDs/secrets (Strava client, FatSecret consumer key)
stay in `.env` since they belong to the app, not a specific user.

## Schema changes

There are no numbered migration files. `db/schema.sql` is the canonical
current schema (`CREATE TABLE IF NOT EXISTS`), and
`src/database._ensure_schema_migrations()` hand-rolls the migration path for
existing databases (adding columns, rebuilding user-scoped tables to add
`username` and backfill it to `'jfcoronado'`). A new table only needs `db/schema.sql`. If you
change a table shape:

1. Update `db/schema.sql` to match the new desired shape.
2. Add corresponding logic in `_ensure_schema_migrations()` /
   `_migrate_user_scoped_tables()` so existing local `db/fitness.db` files
   upgrade cleanly on next `init_db()` call — don't assume a fresh database.

One-time data migrations (not shape changes) are gated on SQLite's
`PRAGMA user_version`: `1` = sessions from the old `?auth=` URL scheme were
revoked. Add the next one as `user_version = 2`.

## Secrets

`.env` holds real credentials locally and is gitignored — never print its
contents or commit it. `.env.example` is the template to update when adding
a new config variable. Don't hardcode credentials in source. The server's `.env` has lines
the local one lacks (`PUBLIC_URL`, `STRAVA_CONNECT=paste`); `scripts/deploy.sh --env` would
overwrite them.

## Conventions

- `from __future__ import annotations` at the top of every module.
- Type hints on function signatures; `dict`/`list`/`X | None` builtin
  generics, not `typing.Dict`/`Optional`.
- Each page endpoint takes `?week=` (a Monday) and returns the shared week fields from
  `api/weeks.select_week()`; the React page loads it with `useWeekData`. Charts get the
  history up to that week and the page filters it with the shared range picker.
- Check new UI at ~375px width too (the app is installed on an iPhone home screen).
- The app should degrade gracefully: missing data sources render "—" or "No data", not
  exceptions. Importers tolerate missing columns.
