"""Calendar-week helpers for the API pages."""
from __future__ import annotations

import pandas as pd


def week_label(week_start: pd.Timestamp) -> str:
    week_end = week_start + pd.Timedelta(days=6)
    return f"{week_start:%b %d} - {week_end:%b %d, %Y}"


def week_options(*frames: tuple[pd.DataFrame, str]) -> list[pd.Timestamp]:
    weeks = []
    for df, date_col in frames:
        if df.empty or date_col not in df.columns:
            continue
        dates = df[date_col].dropna()
        if dates.empty:
            continue
        weeks.extend(dates.dt.to_period("W").apply(lambda period: period.start_time).tolist())
    return sorted(set(weeks), reverse=True)


def _week_end(week_start: pd.Timestamp) -> pd.Timestamp:
    return week_start + pd.Timedelta(days=6, hours=23, minutes=59, seconds=59)


def filter_week(df: pd.DataFrame, date_col: str, week_start: pd.Timestamp | None) -> pd.DataFrame:
    if df.empty or week_start is None or date_col not in df.columns:
        return df.iloc[0:0]
    return df[df[date_col].between(week_start, _week_end(week_start))].copy()


def filter_through_week(df: pd.DataFrame, date_col: str, week_start: pd.Timestamp | None) -> pd.DataFrame:
    """All rows up to the end of the selected week, for trends that compare against earlier periods."""
    if df.empty or week_start is None or date_col not in df.columns:
        return df.iloc[0:0]
    return df[df[date_col] <= _week_end(week_start)].copy()
