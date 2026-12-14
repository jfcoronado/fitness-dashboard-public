"""Body page data: the week's body composition (with the week before for comparison) and the
daily history of every measurement up to the end of that week."""
from __future__ import annotations

import pandas as pd
from fastapi import APIRouter, Depends, Query

from api.deps import current_user
from api.history import CardSpec, SeriesSpec, cards, series
from api.weeks import current_week_start, num, select_week
from src.config import TARGET_WEIGHT_LB
from src.database import read_table
from src.metrics import estimated_body_fat_lb, estimated_lean_mass_lb, latest_value, weekly_average_weight, weight_change_7d
from src.weeks import filter_through_week, filter_week, week_options

router = APIRouter(prefix="/api", tags=["body"])

METRICS: list[CardSpec] = [
    ("weight", "Weight", "lb", 1, "down"),
    ("week_change", "7-day change", "lb", 1, "down"),
    ("month_change", "30-day change", "lb", 1, "down"),
    ("body_fat", "Body fat", "%", 1, "down"),
    ("fat_mass", "Fat mass", "lb", 1, "down"),
    ("lean_mass", "Lean mass", "lb", 1, "up"),
]

# The first ALWAYS_SHOWN are always charted, the rest only once the scale sends them.
SERIES: list[SeriesSpec] = [
    ("weight_lb", "Weight", "lb", 1),
    ("body_fat_pct", "Body fat", "%", 1),
    ("lean_body_mass_lb", "Lean body mass", "lb", 1),
    ("bmi", "BMI", "", 1),
    ("body_water_pct", "Body water", "%", 1),
    ("visceral_fat", "Visceral fat", "", 0),
    ("muscle_mass_lb", "Muscle mass", "lb", 1),
    ("basal_metabolic_rate", "Basal metabolic rate", "kcal", 0),
]
ALWAYS_SHOWN = 4


def _change_through(all_body: pd.DataFrame, week: pd.Timestamp, days: int) -> float | None:
    """Weight change over the `days` days ending on the week's Sunday (first to last weigh-in)."""
    end = week + pd.Timedelta(days=7)
    if all_body.empty or "weight_lb" not in all_body.columns:
        return None
    window = all_body[(all_body["date"] >= end - pd.Timedelta(days=days)) & (all_body["date"] < end)].dropna(subset=["weight_lb"])
    if len(window) < 2:
        return None
    window = window.sort_values("date")
    return float(window.iloc[-1]["weight_lb"] - window.iloc[0]["weight_lb"])


def _week_values(all_body: pd.DataFrame, week: pd.Timestamp) -> dict[str, float | None]:
    body = filter_week(all_body, "date", week)
    weight = latest_value(body, "weight_lb")
    body_fat = latest_value(body, "body_fat_pct")
    # A measured lean mass (from the scale) wins over the estimate from weight and body fat.
    lean = latest_value(body, "lean_body_mass_lb")
    return {
        "weight": weight,
        "week_change": weight_change_7d(body),
        # Anchored to the selected week, not to the last weigh-in (which may be months older).
        "month_change": _change_through(all_body, week, 30),
        "body_fat": body_fat,
        "fat_mass": estimated_body_fat_lb(weight, body_fat),
        "lean_mass": lean if lean is not None else estimated_lean_mass_lb(weight, body_fat),
    }


@router.get("/body")
def body(
    week: str | None = Query(default=None, description="Week start (a Monday), YYYY-MM-DD"),
    username: str = Depends(current_user),
) -> dict:
    all_body = read_table("body_metrics", username)
    selected, week_fields = select_week(week, current_week_start(), week_options((all_body, "date")))
    current = _week_values(all_body, selected)
    previous = _week_values(all_body, selected - pd.Timedelta(weeks=1))
    history = filter_through_week(all_body, "date", selected)

    weekly = weekly_average_weight(history)
    return {
        **week_fields,
        "target": TARGET_WEIGHT_LB,
        "metrics": cards(METRICS, current, previous),
        **series(history, all_body, SERIES, ALWAYS_SHOWN),
        "weeklyWeight": [{"date": f"{row.week:%Y-%m-%d}", "value": num(row.weight_lb)} for row in weekly.itertuples()],
    }
