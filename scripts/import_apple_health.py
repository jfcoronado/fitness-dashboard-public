from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd

from src.database import upsert_dataframe
from src.utils import clean_column_name, coerce_numeric, map_columns, read_csv_or_json


MAPPING = {
    "date": ["date", "date/time", "start date", "end date", "recorded date"],
    "weight_lb": ["weight_lb", "weight", "weight (kg)", "body mass", "body weight"],
    "body_fat_pct": ["body_fat_pct", "body fat percentage", "body fat %", "body fat percentage (%)"],
    "bmi": ["bmi", "body mass index", "body mass index (count)"],
    "lean_body_mass_lb": ["lean_body_mass_lb", "lean body mass", "lean body mass (kg)"],
    "muscle_mass_lb": ["muscle_mass_lb", "muscle mass"],
    "body_water_pct": ["body_water_pct", "body water percentage", "body water %", "body water percentage (%)"],
    "visceral_fat": ["visceral_fat", "visceral fat"],
    "basal_metabolic_rate": ["basal_metabolic_rate", "basal energy burned", "basal metabolic rate", "bmr"],
}

KG_TO_LB = 2.2046226218


def import_file(path: str) -> int:
    raw = read_csv_or_json(path)
    df = normalize_apple_health_export(raw)
    return upsert_dataframe(df, "body_metrics", ["date", "source"])


def normalize_apple_health_export(raw: pd.DataFrame) -> pd.DataFrame:
    raw = _pivot_long_export(raw)
    df = map_columns(raw, MAPPING)
    df["date"] = pd.to_datetime(df["date"], errors="coerce").dt.date.astype("string")
    df = df.dropna(subset=["date"])
    numeric = [col for col in df.columns if col != "date"]
    df = coerce_numeric(df, numeric)
    df = _convert_weight_units(raw, df)
    df["source"] = "apple_health"
    return df


def _pivot_long_export(raw: pd.DataFrame) -> pd.DataFrame:
    lower_columns = {str(col).strip().lower(): col for col in raw.columns}
    type_col = lower_columns.get("type") or lower_columns.get("name") or lower_columns.get("metric")
    value_col = lower_columns.get("value") or lower_columns.get("qty") or lower_columns.get("quantity")
    date_col = lower_columns.get("date") or lower_columns.get("start date") or lower_columns.get("startdate")
    if not type_col or not value_col or not date_col:
        return raw

    unit_col = lower_columns.get("unit") or lower_columns.get("units")
    long = raw[[date_col, type_col, value_col]].copy()
    long["date"] = pd.to_datetime(long[date_col], errors="coerce").dt.date
    # Exact names only: substring matching let "Lean Body Mass" and "Body Mass Index"
    # count as "Body Mass" and get averaged into weight.
    long["metric"] = long[type_col].map(_metric_key)
    long["value"] = pd.to_numeric(long[value_col], errors="coerce")
    if unit_col:
        is_kg = raw[unit_col].astype(str).str.strip().str.lower().isin({"kg", "kgs", "kilogram", "kilograms"})
        mass_metric = long["metric"].isin(_LONG_METRIC_NAMES["weight"] | _LONG_METRIC_NAMES["lean_body_mass_lb"])
        long.loc[is_kg & mass_metric, "value"] *= KG_TO_LB
    long = long.dropna(subset=["date", "metric"])
    if long.empty:
        return raw

    rows = pd.DataFrame({"date": sorted(long["date"].dropna().unique())})
    for output_col, names in _LONG_METRIC_NAMES.items():
        metric_values = (
            long[long["metric"].isin(names)].groupby("date", as_index=False)["value"].mean().rename(columns={"value": output_col})
        )
        rows = rows.merge(metric_values, on="date", how="left")
    return rows


# Metric names seen in long-format exports (Apple Health XML-to-CSV, Health Auto Export),
# compared after _metric_key normalization.
_LONG_METRIC_NAMES = {
    "weight": {"weight", "body_mass", "bodymass", "weight_body_mass", "hkquantitytypeidentifierbodymass"},
    "body_fat_pct": {"body_fat_percentage", "body_fat", "bodyfatpercentage", "hkquantitytypeidentifierbodyfatpercentage"},
    "bmi": {"bmi", "body_mass_index", "bodymassindex", "hkquantitytypeidentifierbodymassindex"},
    "lean_body_mass_lb": {"lean_body_mass", "leanbodymass", "hkquantitytypeidentifierleanbodymass"},
    "body_water_pct": {"body_water_percentage", "body_water", "bodywaterpercentage"},
    "basal_metabolic_rate": {
        "basal_energy_burned",
        "basal_metabolic_rate",
        "bmr",
        "basalenergyburned",
        "hkquantitytypeidentifierbasalenergyburned",
    },
}


def _metric_key(value) -> str | None:
    if pd.isna(value):
        return None
    return clean_column_name(value) or None


def _convert_weight_units(raw: pd.DataFrame, df: pd.DataFrame) -> pd.DataFrame:
    lower_columns = {str(col).strip().lower(): col for col in raw.columns}
    if "weight (kg)" in lower_columns:
        df["weight_lb"] = pd.to_numeric(df["weight_lb"], errors="coerce") * KG_TO_LB
    if "lean body mass (kg)" in lower_columns:
        df["lean_body_mass_lb"] = pd.to_numeric(df["lean_body_mass_lb"], errors="coerce") * KG_TO_LB
    return df


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Import Apple Health / Health Auto Export CSV or JSON.")
    parser.add_argument("path")
    args = parser.parse_args()
    rows = import_file(args.path)
    print(f"Imported {rows} body metric rows.")
