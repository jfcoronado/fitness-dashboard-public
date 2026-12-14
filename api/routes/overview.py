"""Overview page data: long-term weekly trends for every source, from the first week with
any data to the current week (the page picks how far back to show)."""
from __future__ import annotations

import pandas as pd
from fastapi import APIRouter, Depends

from api.deps import current_user
from api.history import weekly_mean_points, weekly_points
from api.routes.gym import prepare_sets
from api.weeks import current_week_start
from src.config import CALORIE_TARGET, PROTEIN_TARGET_G, TARGET_WEIGHT_LB
from src.database import read_table
from src.strava import RIDE_TYPES, RUN_TYPES

router = APIRouter(prefix="/api", tags=["overview"])


def _of_type(df: pd.DataFrame, types: tuple[str, ...]) -> pd.DataFrame:
    if df.empty or "type" not in df.columns:
        return df.iloc[0:0]
    return df[df["type"].isin(types)]


def _first_week(*frames: tuple[pd.DataFrame, str]) -> pd.Timestamp | None:
    dates = [df[col].min() for df, col in frames if not df.empty and col in df.columns and df[col].notna().any()]
    return min(dates).to_period("W").start_time if dates else None


@router.get("/overview")
def overview(username: str = Depends(current_user)) -> dict:
    body = read_table("body_metrics", username)
    recovery = read_table("ultrahuman_daily", username)
    nutrition = read_table("nutrition_daily", username)
    activities = read_table("strava_activities", username)
    gym = prepare_sets(read_table("gym_sessions", username))
    this_week = current_week_start()
    start = _first_week((body, "date"), (recovery, "date"), (nutrition, "date"), (activities, "start_date"), (gym, "date"))
    if not activities.empty and "moving_time_min" in activities.columns:
        activities = activities.assign(moving_time_hours=activities["moving_time_min"] / 60)

    def mean(df: pd.DataFrame, column: str, date_col: str = "date") -> list[dict]:
        return weekly_mean_points(df, column, date_col, start, this_week) if start is not None else []

    def total(df: pd.DataFrame, column: str, date_col: str = "date") -> list[dict]:
        return weekly_points(df, column, date_col, this_week, start) if start is not None else []

    # (section, id, title, unit, decimals, chart kind, which way is good, points, extra)
    charts = [
        ("Body", "weight", "Weight", "lb", 1, "line", "down", mean(body, "weight_lb"), {"goal": TARGET_WEIGHT_LB}),
        ("Body", "body_fat", "Body fat", "%", 1, "line", "down", mean(body, "body_fat_pct"), {}),
        ("Nutrition", "calories", "Calories per logged day", "kcal", 0, "line", None, mean(nutrition, "calories_consumed"), {"band": list(CALORIE_TARGET)}),
        ("Nutrition", "protein", "Protein per logged day", "g", 0, "line", "up", mean(nutrition, "protein_g"), {"goal": PROTEIN_TARGET_G}),
        ("Recovery", "sleep_score", "Sleep score", "", 0, "line", "up", mean(recovery, "sleep_score"), {}),
        ("Recovery", "hrv", "HRV", "ms", 0, "line", "up", mean(recovery, "hrv_ms"), {}),
        ("Recovery", "resting_hr", "Resting heart rate", "bpm", 0, "line", "down", mean(recovery, "resting_heart_rate"), {}),
        ("Recovery", "steps", "Daily steps", "", 0, "line", "up", mean(recovery, "steps"), {}),
        ("Training", "ride_km", "Cycling", "km", 1, "bars", "up", total(_of_type(activities, RIDE_TYPES), "distance_km", "start_date"), {}),
        ("Training", "run_km", "Running", "km", 1, "bars", "up", total(_of_type(activities, RUN_TYPES), "distance_km", "start_date"), {}),
        ("Training", "active_hours", "Cardio time", "h", 1, "bars", "up", total(activities, "moving_time_hours", "start_date"), {}),
        ("Training", "gym_sets", "Gym working sets", "sets", 0, "bars", "up", total(gym, "working_sets"), {}),
    ]
    return {
        "currentWeek": f"{this_week:%Y-%m-%d}",
        "firstWeek": f"{start:%Y-%m-%d}" if start is not None else None,
        "charts": [
            {"section": section, "id": key, "title": title, "unit": unit, "decimals": decimals, "kind": kind, "goodWhen": good, "points": points, **extra}
            for section, key, title, unit, decimals, kind, good, points, extra in charts
        ],
    }
