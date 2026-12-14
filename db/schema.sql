CREATE TABLE IF NOT EXISTS body_metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL DEFAULT 'jfcoronado',
    date TEXT NOT NULL,
    weight_lb REAL,
    body_fat_pct REAL,
    bmi REAL,
    lean_body_mass_lb REAL,
    muscle_mass_lb REAL,
    body_water_pct REAL,
    visceral_fat REAL,
    basal_metabolic_rate REAL,
    source TEXT DEFAULT 'apple_health',
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(username, date, source)
);

CREATE TABLE IF NOT EXISTS ultrahuman_daily (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL DEFAULT 'jfcoronado',
    date TEXT NOT NULL,
    sleep_score REAL,
    sleep_duration_hours REAL,
    recovery_score REAL,
    hrv_ms REAL,
    resting_heart_rate REAL,
    steps INTEGER,
    total_calories REAL,
    active_calories REAL,
    activity_minutes REAL,
    stress_score REAL,
    vo2_max REAL,
    deep_sleep_hours REAL,
    rem_sleep_hours REAL,
    sleep_efficiency REAL,
    skin_temp_c REAL,
    temp_deviation_c REAL,
    source TEXT DEFAULT 'ultrahuman',
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(username, date)
);

CREATE TABLE IF NOT EXISTS strava_activities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL DEFAULT 'jfcoronado',
    strava_id TEXT NOT NULL,
    name TEXT,
    type TEXT,
    start_date TEXT,
    distance_km REAL,
    moving_time_min REAL,
    elapsed_time_min REAL,
    elevation_gain_m REAL,
    average_speed_kmh REAL,
    max_speed_kmh REAL,
    average_watts REAL,
    kilojoules REAL,
    average_heartrate REAL,
    max_heartrate REAL,
    suffer_score REAL,
    calories REAL,
    source TEXT DEFAULT 'strava',
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(username, strava_id)
);

CREATE TABLE IF NOT EXISTS nutrition_daily (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL DEFAULT 'jfcoronado',
    date TEXT NOT NULL,
    calories_consumed REAL,
    protein_g REAL,
    carbs_g REAL,
    fat_g REAL,
    fiber_g REAL,
    sugar_g REAL,
    sodium_mg REAL,
    source TEXT DEFAULT 'fatsecret',
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(username, date)
);

CREATE TABLE IF NOT EXISTS gym_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL DEFAULT 'jfcoronado',
    date TEXT NOT NULL,
    workout_type TEXT,
    muscle_group TEXT,
    exercise TEXT,
    sets INTEGER,
    reps INTEGER,
    weight_lb REAL,
    calories REAL,
    notes TEXT,
    hevy_workout_id TEXT,
    hevy_exercise_index INTEGER,
    hevy_set_index INTEGER,
    source TEXT DEFAULT 'manual',
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS user_credentials (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL,
    service TEXT NOT NULL,
    key TEXT NOT NULL,
    value TEXT NOT NULL,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(username, service, key)
);

CREATE TABLE IF NOT EXISTS user_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL,
    token_hash TEXT NOT NULL UNIQUE,
    expires_at TEXT NOT NULL,
    revoked_at TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS login_failures (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL,
    attempted_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_login_failures_username ON login_failures (username, attempted_at);

CREATE TABLE IF NOT EXISTS planned_rides (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL DEFAULT 'jfcoronado',
    date TEXT NOT NULL,
    duration_min REAL,
    notes TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(username, date)
);

-- Long-lived tokens for machine clients (e.g. the iOS Shortcut that sends Apple Health
-- data). Stored as SHA-256 hashes; the plain token is shown once when created.
CREATE TABLE IF NOT EXISTS api_tokens (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL,
    purpose TEXT NOT NULL,
    label TEXT,
    token_hash TEXT NOT NULL UNIQUE,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    last_used_at TEXT,
    revoked_at TEXT
);

-- One row per sync of an external service (from the app's "Sync now" or the scheduled job),
-- so the app can show when each service last synced and why it failed.
CREATE TABLE IF NOT EXISTS sync_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL,
    service TEXT NOT NULL,
    trigger TEXT NOT NULL DEFAULT 'manual',
    status TEXT NOT NULL DEFAULT 'running',
    rows INTEGER,
    error TEXT,
    started_at TEXT NOT NULL,
    finished_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_sync_runs_user_service ON sync_runs (username, service, started_at);

-- Pending sign-ins with an external service (Strava, FatSecret): the random `state` sent along
-- comes back on the callback and says whose sign-in it was. Stored hashed, used once, and
-- only valid for a few minutes. `data` holds what the callback needs (e.g. an OAuth 1 secret).
CREATE TABLE IF NOT EXISTS oauth_states (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    state_hash TEXT NOT NULL UNIQUE,
    username TEXT NOT NULL,
    service TEXT NOT NULL,
    data TEXT,
    created_at TEXT NOT NULL
);
