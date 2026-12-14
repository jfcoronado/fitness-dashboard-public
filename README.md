# Fitness Dashboard

Personal dashboard for tracking body composition, recovery, cycling, running, nutrition, and
gym training. A FastAPI API (`api/`) serves a React web app (`web/`) from one origin, with the
data in SQLite. It syncs Strava, FatSecret, Hevy and Ultrahuman, receives Apple Health data
from an iOS Shortcut, and imports CSV/JSON exports.

## Run it locally

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python scripts/init_db.py
.venv/bin/uvicorn api.main:app --host 127.0.0.1 --port 8000
cd web && npm install && npm run dev     # http://localhost:5173, proxies /api to :8000
```

`npm run build` writes `web/dist`, which FastAPI serves at `/` (so `uvicorn` alone serves the
whole app once it is built).

Tests: `.venv/bin/python -m unittest discover -s tests -t .`

Or with Docker (one container, the web app compiled in a Node build stage):

```bash
docker compose up --build
```

### Server

The production copy runs on a VPS with Docker Compose: one `api` service on port 8000, bound
to `127.0.0.1` and reached through Cloudflare Tunnel over HTTPS. With an SSH host alias
`fitness` in `~/.ssh/config`, update it with:

```bash
scripts/deploy.sh          # code only; the server's database and data/ are never touched
scripts/deploy.sh --env    # also copy the local .env (it replaces the server's)
```

A systemd timer on the server syncs every user's services at 9:00 and 21:00; install it with
the unit files in `deploy/systemd/` (instructions inside).

## Configuration

Edit `.env` with your credentials when you want to enable API integrations. Do not commit
real secrets to the repository. `.env.example` lists every variable with notes; the main ones:

```env
STRAVA_CLIENT_ID=
STRAVA_CLIENT_SECRET=
# Food Diary sync uses OAuth 1.0: use the Consumer Key / Shared Secret from your
# FatSecret app page. The OAuth 2.0 Client ID/Secret do not work for this flow.
FATSECRET_CONSUMER_KEY=
FATSECRET_CONSUMER_SECRET=
DATABASE_URL=sqlite:///db/fitness.db
TARGET_WEIGHT_LB=180
STARTING_WEIGHT_LB=200
DASHBOARD_USERS=
AUTH_SESSION_DAYS=14
TIMEZONE=America/Mexico_City
PUBLIC_URL=https://fitness.example.com
```

## Login users

The app requires username/password login. Passwords are stored as PBKDF2 hashes in
`DASHBOARD_USERS`, not as plain text. Add users to `.env`:

```bash
python scripts/hash_password.py --username your_username --save
python scripts/hash_password.py --username spouse_username --save
```

The script creates or updates the `DASHBOARD_USERS` line:

```env
DASHBOARD_USERS='your_username:pbkdf2_sha256$260000$...,spouse_username:pbkdf2_sha256$260000$...'
```

Sessions last until sign-out or `AUTH_SESSION_DAYS` (14 by default), in an HttpOnly cookie,
never in the URL. After 5 failed sign-ins within 15 minutes, that username is locked for 15
minutes.

## Multi-user data

Data is scoped by login username. Existing rows were assigned to `jfcoronado` during the
database migration. New users start with empty pages and connect their own sources in
Settings.

Per-user credentials are stored in SQLite in `user_credentials` (Strava refresh token,
FatSecret access token, Hevy API key, Ultrahuman token). App-level credentials such as the
Strava Client ID/Secret and the FatSecret consumer key stay in `.env` because they belong to
the app, not a user.

## Data sources

Everything is set up in the app's **Settings** page:

- **Strava and FatSecret**: Connect signs in on their sites. A Strava API app has one
  Authorization Callback Domain; set it to this app's domain, or, if it belongs to another
  site, set `STRAVA_CONNECT=paste` and finish by pasting the localhost address Strava sends
  you to.
- **Hevy and Ultrahuman**: paste the API key or token.
- **Sync now** per service, plus the automatic syncs twice a day. Each sync's result or error
  shows in Settings.
- **Apple Health Shortcut token**: create, rotate or revoke the token the iPhone Shortcut uses.
- **Import a file**: Apple Health, Garmin recovery, Ultrahuman or gym log, as CSV or JSON.

The command-line scripts in `scripts/` do the same for the default user (e.g.
`python scripts/strava_sync.py`, `python scripts/import_apple_health.py file.csv`,
`python scripts/sync_all.py`, `python scripts/weekly_summary.py`).

## Pages

- **Dashboard**: the week at a glance, weight goal, coach summary and 12-week trends.
- **Overview**: long-term weekly trends for every metric.
- **Body**: weight, body fat, fat and lean mass, BMI and the other scale measurements.
- **Recovery**: sleep, HRV, resting heart rate, recovery score and steps.
- **Cardio**: rides and runs from Strava, weekly totals, weight vs speed and power, and
  planned rides (the coach suggests extra carbs before a long one).
- **Nutrition**: calories and macros per day against the targets (higher on long-ride days).
- **Gym**: workouts from Hevy plus exercises added by hand, volume by muscle group and
  progress per exercise.
- **Settings**: connections, syncs, the Shortcut token and file imports.

Every page shows one calendar week (with arrows to move between weeks) and compares it with
the week before; charts share a 1M/3M/6M/1Y/All range.

## Apple Health, automatically

Body composition can arrive without manual exports. The recommended way is the **Health Auto
Export** iOS app with a REST API automation posting to `POST /api/ingest/health-auto-export`
(setup guide, in Spanish: `docs/health-auto-export.md`). It keeps weight, body fat, BMI, lean
mass and resting energy; other metrics and workouts are ignored so Strava, Hevy and Ultrahuman
data is not duplicated. Re-sending the same days updates them in place.

The older alternative is an iOS Shortcut posting
Apple Health samples to the API:

1. Create a token in **Settings → Apple Health** (shown once; a new one revokes the old).
2. Send samples to `POST /api/ingest/apple-health` with `Authorization: Bearer <token>`:

   ```json
   {"weight":   {"values": "82.4\n82.1", "dates": "2026-11-24T07:10:00-06:00\n2026-11-25T07:05:00-06:00", "unit": "kg"},
    "body_fat": {"values": "22.9\n22.7", "dates": "2026-11-24T07:10:00-06:00\n2026-11-25T07:05:00-06:00"}}
   ```

   Values and dates can be lists or newline-separated text (what a Shortcut produces).
   A `{"samples": [{"type", "value", "unit", "date"}]}` list works too. Types: weight,
   body_fat, bmi, lean_body_mass, resting_energy (HealthKit names are accepted as well).
   Mass needs a `unit` (kg or lb); dates must be ISO 8601. Each day keeps its latest
   value, resending is harmless, and a metric left out of a request is never erased.
   The response lists which days were saved and any samples that were ignored, with why.

## Using it on iPhone

The layout adapts to phones: two metric cards per row, a bottom tab bar (Home, Body, Cardio,
Food, More) and charts sized for touch. To install it as a home-screen app, open it in Safari
over HTTPS, sign in, and tap **Share → Add to Home Screen**. Icons and the web app manifest
live in `web/public/`.

## Notes

- The app does not fail when a data source is missing; it shows `—` or "No data".
- Importers tolerate missing columns and leave missing values as `NULL`.
- Hevy does not expose workout calories through its public API, so the app estimates them
  from duration and body weight.
