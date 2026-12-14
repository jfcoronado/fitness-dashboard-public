from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd

from src.accounts import active_username
from src.database import get_connection, init_db
from src.utils import clean_column_name, coerce_numeric, map_columns, read_csv_or_json


MAPPING = {
    "date": ["date", "day", "start time", "created at", "workout date"],
    "workout_type": ["workout_type", "workout type", "type", "workout title", "title", "routine title"],
    "muscle_group": ["muscle_group", "muscle group", "body part", "muscle group name"],
    "exercise": ["exercise", "movement", "exercise title", "exercise name"],
    "sets": ["sets", "set", "set order", "set number"],
    "reps": ["reps", "repetitions"],
    "weight_lb": ["weight_lb", "weight lb", "weight_lbs", "weightlbs"],
    "calories": ["calories", "calories burned", "active calories", "kcal", "calories_kcal"],
    "notes": ["notes", "note", "workout notes", "exercise notes", "set notes"],
}

EXPECTED_COLUMNS = ["date", "workout_type", "muscle_group", "exercise", "sets", "reps", "weight_lb", "calories", "notes"]
DB_COLUMNS = EXPECTED_COLUMNS + ["source"]


def import_file(path: str, username: str | None = None) -> int:
    raw = read_csv_or_json(path)
    df = normalize_gym_export(raw)
    if df.empty:
        return 0
    user = username or active_username()
    df.insert(0, "username", user)
    dates = sorted(df["date"].unique())
    placeholders = ", ".join(["?"] * len(dates))
    init_db()
    with get_connection() as conn:
        # gym_sessions has no natural key, so a re-import replaces this user's earlier
        # imported rows for the same dates instead of appending duplicates.
        conn.execute(
            f"DELETE FROM gym_sessions WHERE username = ? AND source = 'import' AND date IN ({placeholders})",
            [user, *dates],
        )
        df.to_sql("gym_sessions", conn, if_exists="append", index=False)
        conn.commit()
    return len(df)


def normalize_gym_export(raw: pd.DataFrame) -> pd.DataFrame:
    df = map_columns(raw, MAPPING)
    df["weight_lb"] = _weight_lb(raw, df)
    df["date"] = pd.to_datetime(df["date"], errors="coerce").dt.date.astype("string")
    df = df.dropna(subset=["date", "exercise"])
    df = coerce_numeric(df, ["sets", "reps", "weight_lb", "calories"])
    df["sets"] = df["sets"].fillna(1)
    df["workout_type"] = df["workout_type"].fillna("Strength")
    df["muscle_group"] = df["muscle_group"].fillna("Other")
    df["notes"] = df["notes"].where(df["notes"].notna(), None)
    df["source"] = "import"
    return df[DB_COLUMNS]


def _weight_lb(raw: pd.DataFrame, mapped: pd.DataFrame) -> pd.Series:
    normalized = {clean_column_name(col): col for col in raw.columns}
    kg_col = _first(normalized, ["weight_kg", "weight kg", "weightkgs"])
    if kg_col:
        return pd.to_numeric(raw[kg_col], errors="coerce") * 2.2046226218

    unit_col = _first(normalized, ["weight unit", "unit"])
    generic_col = _first(normalized, ["weight", "load"])
    if generic_col and unit_col:
        weight = pd.to_numeric(raw[generic_col], errors="coerce")
        unit = raw[unit_col].astype(str).str.lower()
        return weight.where(~unit.str.contains("kg", na=False), weight * 2.2046226218)

    generic = mapped["weight_lb"]
    if generic is not None:
        return pd.to_numeric(generic, errors="coerce")
    return pd.Series([None] * len(raw))


def _first(normalized: dict[str, str], candidates: list[str]) -> str | None:
    for candidate in candidates:
        key = clean_column_name(candidate)
        if key in normalized:
            return normalized[key]
    return None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Import gym log CSV.")
    parser.add_argument("path")
    parser.add_argument("--username", help="Dashboard user to import for (defaults to DEFAULT_DATA_USERNAME).")
    args = parser.parse_args()
    rows = import_file(args.path, args.username)
    print(f"Imported {rows} gym rows.")
