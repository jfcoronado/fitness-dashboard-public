from __future__ import annotations

import pandas as pd

from src.config import STARTING_WEIGHT_LB, TARGET_WEIGHT_LB


def latest_value(df: pd.DataFrame, column: str):
    if df.empty or column not in df.columns:
        return None
    valid = df.dropna(subset=[column])
    if valid.empty:
        return None
    date_col = "date" if "date" in valid.columns else "start_date"
    return valid.sort_values(date_col).iloc[-1][column]


def filter_last_days(df: pd.DataFrame, days: int, date_col: str = "date") -> pd.DataFrame:
    if df.empty or date_col not in df.columns:
        return df
    end = df[date_col].max()
    if pd.isna(end):
        return df.iloc[0:0]
    start = end - pd.Timedelta(days=days - 1)
    return df[df[date_col].between(start, end)]


def weight_change_7d(body: pd.DataFrame) -> float | None:
    return _change_over_days(body, "weight_lb", 7)


def weight_change_30d(body: pd.DataFrame) -> float | None:
    return _change_over_days(body, "weight_lb", 30)


def weekly_average_weight(body: pd.DataFrame) -> pd.DataFrame:
    return weekly_average(body, "weight_lb", "date")


def progress_to_goal(current_weight: float | None) -> float | None:
    if current_weight is None:
        return None
    total = STARTING_WEIGHT_LB - TARGET_WEIGHT_LB
    if total <= 0:
        return None
    return max(0.0, min(100.0, ((STARTING_WEIGHT_LB - current_weight) / total) * 100))


def estimated_body_fat_lb(weight_lb: float | None, body_fat_pct: float | None) -> float | None:
    if weight_lb is None or body_fat_pct is None:
        return None
    return weight_lb * body_fat_pct / 100


def estimated_lean_mass_lb(weight_lb: float | None, body_fat_pct: float | None) -> float | None:
    fat = estimated_body_fat_lb(weight_lb, body_fat_pct)
    if fat is None or weight_lb is None:
        return None
    return weight_lb - fat


def average_calories_7d(nutrition: pd.DataFrame) -> float | None:
    return _mean_last_days(nutrition, "calories_consumed", 7)


def average_protein_7d(nutrition: pd.DataFrame) -> float | None:
    return _mean_last_days(nutrition, "protein_g", 7)


def estimated_deficit(calories_burned: float | None, calories_consumed: float | None) -> float | None:
    if calories_burned is None or calories_consumed is None:
        return None
    return calories_burned - calories_consumed


def protein_compliance_pct(avg_protein_g: float | None, target_g: float = 180) -> float | None:
    if avg_protein_g is None or target_g <= 0:
        return None
    return min(100.0, (avg_protein_g / target_g) * 100)


def sleep_average_7d(recovery: pd.DataFrame) -> float | None:
    return _mean_last_days(recovery, "sleep_duration_hours", 7)


def hrv_average_7d(recovery: pd.DataFrame) -> float | None:
    return _mean_last_days(recovery, "hrv_ms", 7)


def rhr_average_7d(recovery: pd.DataFrame) -> float | None:
    return _mean_last_days(recovery, "resting_heart_rate", 7)


def recovery_trend(recovery: pd.DataFrame) -> float | None:
    return _compare_recent_vs_previous(recovery, "recovery_score", 7)


def weekly_distance_km(activities: pd.DataFrame) -> pd.DataFrame:
    return weekly_sum(activities, "distance_km", "start_date")


def weekly_moving_time_hours(activities: pd.DataFrame) -> pd.DataFrame:
    weekly = weekly_sum(activities.assign(moving_time_hours=activities.get("moving_time_min", 0) / 60), "moving_time_hours", "start_date")
    return weekly


def weekly_elevation_gain_m(activities: pd.DataFrame) -> pd.DataFrame:
    return weekly_sum(activities, "elevation_gain_m", "start_date")


def average_speed_kmh(activities: pd.DataFrame) -> float | None:
    return _mean_last_days(activities, "average_speed_kmh", 7, "start_date")


def average_power_watts(activities: pd.DataFrame) -> float | None:
    return _mean_last_days(activities, "average_watts", 7, "start_date")


def weekly_average(df: pd.DataFrame, value_col: str, date_col: str = "date") -> pd.DataFrame:
    if df.empty or value_col not in df.columns or date_col not in df.columns:
        return pd.DataFrame(columns=["week", value_col])
    data = df.dropna(subset=[date_col, value_col]).copy()
    if data.empty:
        return pd.DataFrame(columns=["week", value_col])
    data["week"] = data[date_col].dt.to_period("W").apply(lambda p: p.start_time)
    return data.groupby("week", as_index=False)[value_col].mean()


def weekly_sum(df: pd.DataFrame, value_col: str, date_col: str = "date") -> pd.DataFrame:
    if df.empty or value_col not in df.columns or date_col not in df.columns:
        return pd.DataFrame(columns=["week", value_col])
    data = df.dropna(subset=[date_col]).copy()
    if data.empty:
        return pd.DataFrame(columns=["week", value_col])
    data["week"] = data[date_col].dt.to_period("W").apply(lambda p: p.start_time)
    return data.groupby("week", as_index=False)[value_col].sum()


def _mean_last_days(df: pd.DataFrame, column: str, days: int, date_col: str = "date") -> float | None:
    if df.empty or column not in df.columns:
        return None
    data = filter_last_days(df, days, date_col).dropna(subset=[column])
    if data.empty:
        return None
    return float(data[column].mean())


def _change_over_days(df: pd.DataFrame, column: str, days: int) -> float | None:
    if df.empty or column not in df.columns or "date" not in df.columns:
        return None
    data = filter_last_days(df, days).dropna(subset=[column]).sort_values("date")
    if len(data) < 2:
        return None
    return float(data.iloc[-1][column] - data.iloc[0][column])


def _compare_recent_vs_previous(df: pd.DataFrame, column: str, days: int) -> float | None:
    if df.empty or column not in df.columns or "date" not in df.columns:
        return None
    data = df.dropna(subset=["date", column]).sort_values("date")
    if data.empty:
        return None
    end = data["date"].max()
    recent_start = end - pd.Timedelta(days=days - 1)
    previous_start = recent_start - pd.Timedelta(days=days)
    recent = data[data["date"].between(recent_start, end)][column].mean()
    previous = data[data["date"].between(previous_start, recent_start - pd.Timedelta(days=1))][column].mean()
    if pd.isna(recent) or pd.isna(previous) or previous == 0:
        return None
    return float(((recent - previous) / previous) * 100)
