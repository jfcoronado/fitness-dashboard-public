from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd

from src.database import upsert_dataframe
from src.utils import coerce_numeric, first_existing_column, map_columns, read_csv_or_json


MAPPING = {
    "date": ["date", "day", "calendar date", "summary date", "activity date"],
    "sleep_score": ["sleep_score", "sleep score", "overall sleep score", "sleep quality score"],
    "sleep_duration_hours": [
        "sleep_duration_hours",
        "sleep duration hours",
        "sleep hours",
        "total sleep hours",
        "sleep duration",
        "total sleep",
        "total sleep duration",
    ],
    "recovery_score": [
        "recovery_score",
        "recovery score",
        "body battery",
        "body battery score",
        "training readiness",
        "training readiness score",
    ],
    "hrv_ms": [
        "hrv_ms",
        "hrv",
        "hrv ms",
        "average hrv",
        "nightly average hrv",
        "overnight average hrv",
        "heart rate variability",
    ],
    "resting_heart_rate": ["resting_heart_rate", "resting heart rate", "rhr", "resting hr"],
    "steps": ["steps", "step count", "total steps"],
    "total_calories": ["total_calories", "total calories", "calories burned", "calories"],
    "active_calories": ["active_calories", "active calories", "active kcal"],
    "activity_minutes": ["activity_minutes", "activity minutes", "active minutes", "intensity minutes"],
    "stress_score": ["stress_score", "stress score", "average stress", "stress"],
}


def import_file(path: str) -> int:
    raw = read_csv_or_json(path)
    df = map_columns(raw, MAPPING)
    df["date"] = pd.to_datetime(df["date"], errors="coerce").dt.date.astype("string")
    df = df.dropna(subset=["date"])
    _normalize_sleep_duration(raw, df)
    numeric = [col for col in df.columns if col != "date"]
    df = coerce_numeric(df, numeric)
    df["source"] = "garmin"
    return upsert_dataframe(df, "ultrahuman_daily", ["date"])


def _normalize_sleep_duration(raw: pd.DataFrame, mapped: pd.DataFrame) -> None:
    source = first_existing_column(raw, MAPPING["sleep_duration_hours"])
    if not source or mapped["sleep_duration_hours"].isna().all():
        return
    values = pd.to_numeric(mapped["sleep_duration_hours"], errors="coerce")
    source_name = str(source).lower()
    if "minute" in source_name or values.dropna().median() > 24:
        mapped["sleep_duration_hours"] = values / 60


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Import Garmin recovery CSV or JSON export.")
    parser.add_argument("path")
    args = parser.parse_args()
    rows = import_file(args.path)
    print(f"Imported {rows} Garmin recovery rows.")
