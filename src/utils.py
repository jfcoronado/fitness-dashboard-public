from __future__ import annotations

import re
from pathlib import Path

import pandas as pd


def clean_column_name(name: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "_", str(name).strip().lower())
    return cleaned.strip("_")


def read_csv_or_json(path: str | Path) -> pd.DataFrame:
    path = Path(path)
    if path.suffix.lower() == ".json":
        return pd.read_json(path)
    return pd.read_csv(path)


def coerce_numeric(df: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    for column in columns:
        if column in df.columns:
            df[column] = pd.to_numeric(df[column], errors="coerce")
    return df


def first_existing_column(df: pd.DataFrame, candidates: list[str]) -> str | None:
    normalized = {clean_column_name(col): col for col in df.columns}
    for candidate in candidates:
        key = clean_column_name(candidate)
        if key in normalized:
            return normalized[key]
    return None


def map_columns(df: pd.DataFrame, mapping: dict[str, list[str]]) -> pd.DataFrame:
    output = pd.DataFrame()
    for target, candidates in mapping.items():
        source = first_existing_column(df, candidates)
        output[target] = df[source] if source else None
    return output
