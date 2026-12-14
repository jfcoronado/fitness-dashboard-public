from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd

from src.database import upsert_dataframe
from src.utils import coerce_numeric, map_columns, read_csv_or_json


MAPPING = {
    "date": ["date", "day", "recorded date"],
    "sleep_score": ["sleep_score", "sleep score", "sleep index"],
    "sleep_duration_hours": ["sleep_duration_hours", "sleep duration", "sleep hours", "total sleep hours"],
    "recovery_score": ["recovery_score", "recovery score"],
    "hrv_ms": ["hrv_ms", "hrv", "hrv ms", "heart rate variability"],
    "resting_heart_rate": ["resting_heart_rate", "resting heart rate", "rhr"],
    "steps": ["steps", "step count"],
    "total_calories": ["total_calories", "total calories", "calories burned"],
    "active_calories": ["active_calories", "active calories"],
    "activity_minutes": ["activity_minutes", "activity minutes", "active minutes"],
    "stress_score": ["stress_score", "stress score"],
}


def import_file(path: str) -> int:
    raw = read_csv_or_json(path)
    df = map_columns(raw, MAPPING)
    df["date"] = pd.to_datetime(df["date"], errors="coerce").dt.date.astype("string")
    df = df.dropna(subset=["date"])
    numeric = [col for col in df.columns if col != "date"]
    df = coerce_numeric(df, numeric)
    df["source"] = "ultrahuman_csv"
    return upsert_dataframe(df, "ultrahuman_daily", ["date"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Import Ultrahuman CSV or JSON export.")
    parser.add_argument("path")
    args = parser.parse_args()
    rows = import_file(args.path)
    print(f"Imported {rows} Ultrahuman rows.")
