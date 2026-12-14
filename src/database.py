from __future__ import annotations

import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Iterator

import pandas as pd

from src.accounts import active_username
from src.config import DB_DIR, SCHEMA_PATH, database_path


USER_SCOPED_TABLES = {
    "body_metrics": ["date", "source"],
    "ultrahuman_daily": ["date"],
    "strava_activities": ["strava_id"],
    "nutrition_daily": ["date"],
    "gym_sessions": [],
    "planned_rides": ["date"],
}
DEFAULT_USERNAME = "jfcoronado"


_initialized_paths: set[Path] = set()
_init_lock = threading.Lock()


@contextmanager
def get_connection() -> Iterator[sqlite3.Connection]:
    """Commit on success, roll back on error, and always close (sqlite3's own `with` never closes)."""
    DB_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(database_path())
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init_db() -> None:
    # Callers invoke this before nearly every query; only the first call per database file
    # (or after the file disappears) needs to run the schema script and migrations.
    path = database_path()
    if path in _initialized_paths and path.exists():
        return
    with _init_lock:
        if path in _initialized_paths and path.exists():
            return
        DB_DIR.mkdir(parents=True, exist_ok=True)
        with get_connection() as conn:
            conn.executescript(SCHEMA_PATH.read_text())
            _ensure_schema_migrations(conn)
        _restrict_permissions(path)
        _initialized_paths.add(path)


def _restrict_permissions(path: Path) -> None:
    # The database holds per-user API tokens (stored as-is: the app must send them back to
    # each service) and health data, so keep it readable by the owner only. SQLite creates its
    # journal files with the database file's permissions.
    try:
        if path.stat().st_mode & 0o077:
            os.chmod(path, 0o600)
    except OSError:
        pass


ULTRAHUMAN_ADDED_COLUMNS = ("vo2_max", "deep_sleep_hours", "rem_sleep_hours", "sleep_efficiency", "skin_temp_c", "temp_deviation_c")


def _ensure_schema_migrations(conn: sqlite3.Connection) -> None:
    _migrate_user_scoped_tables(conn)
    _revoke_url_era_sessions(conn)
    ultrahuman_columns = {row["name"] for row in conn.execute("PRAGMA table_info(ultrahuman_daily)").fetchall()}
    for column in ULTRAHUMAN_ADDED_COLUMNS:
        if column not in ultrahuman_columns:
            conn.execute(f"ALTER TABLE ultrahuman_daily ADD COLUMN {column} REAL")
    gym_columns = {row["name"] for row in conn.execute("PRAGMA table_info(gym_sessions)").fetchall()}
    additions = {
        "calories": "REAL",
        "hevy_workout_id": "TEXT",
        "hevy_exercise_index": "INTEGER",
        "hevy_set_index": "INTEGER",
        "source": "TEXT DEFAULT 'manual'",
    }
    for column, definition in additions.items():
        if column not in gym_columns:
            conn.execute(f"ALTER TABLE gym_sessions ADD COLUMN {column} {definition}")


def _revoke_url_era_sessions(conn: sqlite3.Connection) -> None:
    # Sessions used to travel in the URL (?auth=...), so tokens issued before the switch to
    # a cookie may have leaked via history or shared links. Revoke them once (user_version 1).
    if conn.execute("PRAGMA user_version").fetchone()[0] >= 1:
        return
    conn.execute(
        "UPDATE user_sessions SET revoked_at = ? WHERE revoked_at IS NULL",
        (datetime.now(timezone.utc).isoformat(),),
    )
    conn.execute("PRAGMA user_version = 1")


def _migrate_user_scoped_tables(conn: sqlite3.Connection) -> None:
    migrations = {
        "body_metrics": """
            CREATE TABLE body_metrics_new (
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
            )
        """,
        "ultrahuman_daily": """
            CREATE TABLE ultrahuman_daily_new (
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
                source TEXT DEFAULT 'ultrahuman',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(username, date)
            )
        """,
        "strava_activities": """
            CREATE TABLE strava_activities_new (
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
            )
        """,
        "nutrition_daily": """
            CREATE TABLE nutrition_daily_new (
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
            )
        """,
        "gym_sessions": """
            CREATE TABLE gym_sessions_new (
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
            )
        """,
    }
    for table, create_sql in migrations.items():
        columns = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        if "username" in columns:
            conn.execute(f"DROP TABLE IF EXISTS {table}_new")
            continue
        conn.execute(f"DROP TABLE IF EXISTS {table}_new")
        conn.execute(create_sql)
        new_columns = [row["name"] for row in conn.execute(f"PRAGMA table_info({table}_new)").fetchall()]
        copy_columns = [column for column in new_columns if column != "username" and column in columns]
        source_columns = ", ".join(copy_columns)
        target_columns = ", ".join(["username", *copy_columns])
        conn.execute(
            f"INSERT OR IGNORE INTO {table}_new ({target_columns}) "
            f"SELECT ?, {source_columns} FROM {table}",
            (DEFAULT_USERNAME,),
        )
        conn.execute(f"DROP TABLE {table}")
        conn.execute(f"ALTER TABLE {table}_new RENAME TO {table}")


def read_table(table: str, username: str | None = None) -> pd.DataFrame:
    init_db()
    with get_connection() as conn:
        try:
            if table in USER_SCOPED_TABLES:
                df = pd.read_sql_query(f"SELECT * FROM {table} WHERE username = ?", conn, params=[username or active_username()])
            else:
                df = pd.read_sql_query(f"SELECT * FROM {table}", conn)
        except pd.errors.DatabaseError:
            return pd.DataFrame()
    return normalize_dates(df)


def query_df(sql: str, params: Iterable | None = None) -> pd.DataFrame:
    init_db()
    with get_connection() as conn:
        df = pd.read_sql_query(sql, conn, params=params or [])
    return normalize_dates(df)


def normalize_dates(df: pd.DataFrame) -> pd.DataFrame:
    for column in ("date", "start_date", "created_at"):
        if column in df.columns:
            df[column] = pd.to_datetime(df[column], errors="coerce", utc=True).dt.tz_localize(None)
    return df


def upsert_dataframe(df: pd.DataFrame, table: str, unique_columns: list[str], overwrite_nulls: bool = False) -> int:
    """Insert rows, or update the existing row on a unique-key conflict.

    By default an empty (NULL) incoming value keeps what is already stored, because several
    sources share a row (e.g. Ultrahuman API, Ultrahuman CSV and Garmin all write
    ultrahuman_daily) and each one only knows some of the columns. Pass overwrite_nulls=True
    when the incoming row is the whole truth and NULL should clear a value (e.g. a form edit).
    """
    if df.empty:
        return 0
    init_db()
    if table in USER_SCOPED_TABLES:
        df = df.copy()
        if "username" not in df.columns:
            df["username"] = active_username()
        if "username" not in unique_columns:
            unique_columns = ["username", *unique_columns]
    columns = list(df.columns)
    placeholders = ", ".join(["?"] * len(columns))
    column_sql = ", ".join(columns)
    update_columns = [c for c in columns if c not in unique_columns and c != "id"]
    if overwrite_nulls:
        update_sql = ", ".join([f"{c}=excluded.{c}" for c in update_columns])
    else:
        update_sql = ", ".join([f"{c}=COALESCE(excluded.{c}, {table}.{c})" for c in update_columns])
    conflict_sql = ", ".join(unique_columns)
    conflict_action = f"DO UPDATE SET {update_sql}" if update_sql else "DO NOTHING"
    sql = (
        f"INSERT INTO {table} ({column_sql}) VALUES ({placeholders}) "
        f"ON CONFLICT({conflict_sql}) {conflict_action}"
    )
    rows = [tuple(None if pd.isna(value) else value for value in row) for row in df.to_numpy()]
    with get_connection() as conn:
        conn.executemany(sql, rows)
        conn.commit()
    return len(rows)


def get_user_credential(service: str, key: str, fallback_env: str | None = None, username: str | None = None) -> str | None:
    init_db()
    user = username or active_username()
    with get_connection() as conn:
        row = conn.execute(
            "SELECT value FROM user_credentials WHERE username = ? AND service = ? AND key = ?",
            (user, service, key),
        ).fetchone()
    if row and row["value"]:
        return str(row["value"])
    if fallback_env and user == DEFAULT_USERNAME:
        from src.config import env

        return env(fallback_env)
    return None


def set_user_credential(service: str, key: str, value: str, username: str | None = None) -> None:
    init_db()
    user = username or active_username()
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO user_credentials (username, service, key, value)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(username, service, key)
            DO UPDATE SET value = excluded.value, updated_at = CURRENT_TIMESTAMP
            """,
            (user, service, key, value),
        )
        conn.commit()


def delete_user_credentials(service: str, username: str | None = None) -> int:
    """Forget every stored credential of one service for a user (e.g. "Disconnect")."""
    init_db()
    user = username or active_username()
    with get_connection() as conn:
        deleted = conn.execute("DELETE FROM user_credentials WHERE username = ? AND service = ?", (user, service)).rowcount
        conn.commit()
    return deleted


def ensure_directories() -> None:
    for path in (Path("data/raw"), Path("data/processed"), Path("data/imports"), DB_DIR):
        (Path(__file__).resolve().parent.parent / path).mkdir(parents=True, exist_ok=True)
