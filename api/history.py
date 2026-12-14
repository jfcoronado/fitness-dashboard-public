"""Building blocks for page responses: metric cards compared with the week before, and daily
series for the trend charts (the page picks the range in the browser)."""
from __future__ import annotations

import pandas as pd

from api.weeks import num

# A card: (id, label, unit, decimals, which direction is good: "up", "down" or None)
CardSpec = tuple[str, str, str, int, str | None]
# A chart: (column, title, unit, decimals)
SeriesSpec = tuple[str, str, str, int]


def cards(specs: list[CardSpec], current: dict, previous: dict) -> list[dict]:
    return [
        {"id": key, "label": label, "value": num(current[key]), "previous": num(previous[key]), "unit": unit, "decimals": decimals, "goodWhen": good}
        for key, label, unit, decimals, good in specs
    ]


def has_values(df: pd.DataFrame, column: str) -> bool:
    return not df.empty and column in df.columns and df[column].notna().any()


def week_mean(df: pd.DataFrame, column: str) -> float | None:
    return float(df[column].mean()) if has_values(df, column) else None


def daily_points(df: pd.DataFrame, column: str, date_col: str = "date") -> list[dict]:
    """One point per day (the mean when a day has several rows), oldest first."""
    if not has_values(df, column):
        return []
    data = df.dropna(subset=[column])
    daily = data.groupby(data[date_col].dt.normalize())[column].mean()
    return [{"date": f"{day:%Y-%m-%d}", "value": num(value)} for day, value in daily.items()]


def series(history: pd.DataFrame, all_rows: pd.DataFrame, specs: list[SeriesSpec], always_shown: int) -> dict:
    """Chart series up to the selected week: the first `always_shown` specs always appear, the
    others only with data. `missing` lists the optional ones never recorded at all."""
    return {
        "series": [
            {"id": column, "title": title, "unit": unit, "decimals": decimals, "points": daily_points(history, column)}
            for index, (column, title, unit, decimals) in enumerate(specs)
            if index < always_shown or has_values(history, column)
        ],
        "missing": [title for index, (column, title, _, _) in enumerate(specs) if index >= always_shown and not has_values(all_rows, column)],
    }


def weekly_points(df: pd.DataFrame, column: str, date_col: str, through: pd.Timestamp, start: pd.Timestamp | None = None) -> list[dict]:
    """Weekly totals from `start` (default: the first week with rows) to the week `through`,
    oldest first, with 0 for weeks without rows so bar charts keep their spacing."""
    data = df.dropna(subset=[date_col]) if not df.empty and date_col in df.columns else df.iloc[0:0]
    if start is None:
        if data.empty:
            return []
        start = data[date_col].min().to_period("W").start_time
    weeks = pd.date_range(start, through, freq="7D")
    if data.empty or column not in data.columns:
        totals = pd.Series(0.0, index=weeks)
    else:
        week_of = data[date_col].dt.to_period("W").apply(lambda p: p.start_time)
        totals = data[column].fillna(0).groupby(week_of).sum().reindex(weeks, fill_value=0.0)
    return [{"date": f"{week:%Y-%m-%d}", "value": num(value)} for week, value in totals.items()]


def weekly_mean_points(df: pd.DataFrame, column: str, date_col: str, start: pd.Timestamp, through: pd.Timestamp) -> list[dict]:
    """Weekly averages from `start` to the week `through`, oldest first; None for weeks
    without values (a line chart bridges them instead of dropping to zero)."""
    weeks = pd.date_range(start, through, freq="7D")
    if not has_values(df, column) or date_col not in df.columns:
        means = pd.Series(float("nan"), index=weeks)
    else:
        data = df.dropna(subset=[date_col, column])
        means = data[column].groupby(data[date_col].dt.to_period("W").apply(lambda p: p.start_time)).mean().reindex(weeks)
    return [{"date": f"{week:%Y-%m-%d}", "value": num(value)} for week, value in means.items()]
