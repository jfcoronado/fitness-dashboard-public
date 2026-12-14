"""Nutrition page data (from FatSecret): the week's daily averages compared with the week
before, each day against its targets (higher on long-ride days) and the daily history."""
from __future__ import annotations

import pandas as pd
from fastapi import APIRouter, Depends, Query

from api.deps import current_user
from api.history import CardSpec, SeriesSpec, cards, series, week_mean
from api.weeks import current_week_start, num, select_week
from src.coach import LONG_RIDE_MINUTES
from src.config import CALORIE_TARGET, LONG_RIDE_CALORIE_TARGET, PROTEIN_TARGET_G, local_timezone
from src.database import read_table
from src.strava import RIDE_TYPES
from src.weeks import filter_through_week, filter_week, week_options

router = APIRouter(prefix="/api", tags=["nutrition"])

# Averages are per logged day: a day without a food log is missing, not a day of fasting.
METRICS: list[CardSpec] = [
    ("calories", "Avg calories", "kcal", 0, None),
    ("protein", "Avg protein", "g", 0, "up"),
    ("protein_days", "Protein target days", "", 0, "up"),
    ("carbs", "Avg carbs", "g", 0, None),
    ("fat", "Avg fat", "g", 0, None),
    ("days_logged", "Days logged", "", 0, "up"),
]

SERIES: list[SeriesSpec] = [
    ("calories_consumed", "Calories", "kcal", 0),
    ("protein_g", "Protein", "g", 0),
    ("carbs_g", "Carbs", "g", 0),
    ("fat_g", "Fat", "g", 0),
    ("fiber_g", "Fiber", "g", 0),
    ("sugar_g", "Sugar", "g", 0),
    ("sodium_mg", "Sodium", "mg", 0),
]
ALWAYS_SHOWN = 4


def _logged(rows: pd.DataFrame) -> pd.DataFrame:
    return rows.dropna(subset=["calories_consumed"]) if not rows.empty and "calories_consumed" in rows.columns else rows.iloc[0:0]


def _week_values(nutrition: pd.DataFrame, week: pd.Timestamp) -> dict[str, float | None]:
    logged = _logged(filter_week(nutrition, "date", week))
    return {
        "calories": week_mean(logged, "calories_consumed"),
        "protein": week_mean(logged, "protein_g"),
        "protein_days": float((logged["protein_g"] >= PROTEIN_TARGET_G).sum()) if not logged.empty else None,
        "carbs": week_mean(logged, "carbs_g"),
        "fat": week_mean(logged, "fat_g"),
        "days_logged": float(len(logged)) if not logged.empty else None,
    }


def _long_ride_days(activities: pd.DataFrame) -> set[pd.Timestamp]:
    """Local calendar days with a ride longer than LONG_RIDE_MINUTES (start times are UTC)."""
    if activities.empty or not {"type", "moving_time_min", "start_date"} <= set(activities.columns):
        return set()
    rides = activities[activities["type"].isin(RIDE_TYPES) & (activities["moving_time_min"] > LONG_RIDE_MINUTES)].dropna(subset=["start_date"])
    local = rides["start_date"].dt.tz_localize("UTC").dt.tz_convert(local_timezone()).dt.tz_localize(None).dt.normalize()
    return set(local)


def _days(nutrition: pd.DataFrame, long_rides: set[pd.Timestamp], week: pd.Timestamp) -> list[dict]:
    rows = filter_week(nutrition, "date", week)
    by_day = rows.set_index(rows["date"].dt.normalize()) if not rows.empty else rows
    days = []
    for day in pd.date_range(week, periods=7):
        row = by_day.loc[day] if day in by_day.index else None
        if isinstance(row, pd.DataFrame):  # never expected (one row per day), but stay safe
            row = row.iloc[-1]
        long_ride = day in long_rides
        days.append(
            {
                "date": f"{day:%Y-%m-%d}",
                "longRide": long_ride,
                "target": list(LONG_RIDE_CALORIE_TARGET if long_ride else CALORIE_TARGET),
                **{key: num(row[column]) if row is not None else None for key, column in (
                    ("calories", "calories_consumed"), ("protein", "protein_g"), ("carbs", "carbs_g"), ("fat", "fat_g"), ("fiber", "fiber_g"),
                )},
            }
        )
    return days


@router.get("/nutrition")
def nutrition(
    week: str | None = Query(default=None, description="Week start (a Monday), YYYY-MM-DD"),
    username: str = Depends(current_user),
) -> dict:
    rows = read_table("nutrition_daily", username)
    selected, week_fields = select_week(week, current_week_start(), week_options((rows, "date")))
    history = filter_through_week(rows, "date", selected)
    return {
        **week_fields,
        "targets": {"calories": list(CALORIE_TARGET), "longRideCalories": list(LONG_RIDE_CALORIE_TARGET), "protein": PROTEIN_TARGET_G, "longRideMinutes": LONG_RIDE_MINUTES},
        "metrics": cards(METRICS, _week_values(rows, selected), _week_values(rows, selected - pd.Timedelta(weeks=1))),
        "days": _days(rows, _long_ride_days(read_table("strava_activities", username)), selected),
        **series(history, rows, SERIES, ALWAYS_SHOWN),
    }
