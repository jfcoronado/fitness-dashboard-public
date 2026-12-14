"""Dashboard page data: weekly metrics (with the previous week for comparison), the weight
goal, the coach summary and trend series."""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query

from api.deps import current_user
from api.weeks import current_week_start, num as _num, select_week
from src.coach import weekly_summary
from src.config import CALORIE_TARGET, STARTING_WEIGHT_LB, TARGET_WEIGHT_LB
from src.database import read_table
from src.metrics import (
    average_protein_7d,
    estimated_deficit,
    hrv_average_7d,
    latest_value,
    progress_to_goal,
    rhr_average_7d,
    weekly_average_weight,
    weekly_sum,
    weight_change_7d,
)
from src.strava import RIDE_TYPES, RUN_TYPES
from src.weeks import filter_through_week, filter_week, week_options

router = APIRouter(prefix="/api", tags=["dashboard"])
TREND_WEEKS = 12


@dataclass
class UserData:
    body: pd.DataFrame
    recovery: pd.DataFrame
    nutrition: pd.DataFrame
    activities: pd.DataFrame
    gym: pd.DataFrame
    planned: pd.DataFrame

    @classmethod
    def load(cls, username: str) -> UserData:
        return cls(
            body=read_table("body_metrics", username),
            recovery=read_table("ultrahuman_daily", username),
            nutrition=read_table("nutrition_daily", username),
            activities=read_table("strava_activities", username),
            gym=read_table("gym_sessions", username),
            planned=read_table("planned_rides", username),
        )

    def weeks_with_data(self) -> list[pd.Timestamp]:
        return week_options(
            (self.body, "date"), (self.recovery, "date"), (self.nutrition, "date"), (self.activities, "start_date"), (self.gym, "date")
        )


def _sum(df: pd.DataFrame, column: str) -> float | None:
    if df.empty or column not in df.columns or not df[column].notna().any():
        return None
    return float(df[column].sum())


def _of_type(df: pd.DataFrame, types: tuple[str, ...]) -> pd.DataFrame:
    if df.empty or "type" not in df.columns:
        return df.iloc[0:0]
    return df[df["type"].isin(types)]


def _bmr(weight: float | None, lean_mass: float | None, apple_bmr: float | None) -> float | None:
    if apple_bmr is not None:
        return apple_bmr
    if lean_mass is not None:
        return 370 + 21.6 * lean_mass * 0.45359237
    return weight * 10 if weight is not None else None


def _week_values(data: UserData, week: pd.Timestamp) -> dict[str, float | None]:
    """Every dashboard figure for one calendar week, keyed by metric id."""
    body = filter_week(data.body, "date", week)
    recovery = filter_week(data.recovery, "date", week)
    nutrition = filter_week(data.nutrition, "date", week)
    activities = filter_week(data.activities, "start_date", week)
    gym = filter_week(data.gym, "date", week)

    weight = latest_value(body, "weight_lb")
    lean = latest_value(body, "lean_body_mass_lb")
    eaten = _sum(nutrition, "calories_consumed")
    active_kcal = (_sum(activities, "calories") or 0) + (_sum(gym, "calories") or 0) or None
    # The deficit only covers days with food logged: an unlogged day would otherwise count as
    # 0 kcal eaten against a full day's burn.
    food_days = set(nutrition.dropna(subset=["calories_consumed"])["date"].dt.normalize()) if not nutrition.empty else set()
    bmr = _bmr(weight, lean, latest_value(body, "basal_metabolic_rate"))
    burned = None
    if bmr is not None and food_days:

        def on_food_days(df: pd.DataFrame, column: str) -> float:
            if df.empty or "calories" not in df.columns:
                return 0.0
            return float(df[df[column].dt.normalize().isin(food_days)]["calories"].sum())

        burned = bmr * len(food_days) + on_food_days(activities, "start_date") + on_food_days(gym, "date")
    moving_min = _sum(activities, "moving_time_min")

    return {
        "weight": weight,
        "weight_change": weight_change_7d(body),
        "body_fat": latest_value(body, "body_fat_pct"),
        "lean_mass": lean,
        "calories_eaten": eaten,
        "active_calories": active_kcal,
        "deficit": estimated_deficit(burned, eaten),
        "protein": average_protein_7d(nutrition),
        "sleep_score": latest_value(recovery, "sleep_score"),
        "hrv": hrv_average_7d(recovery),
        "resting_hr": rhr_average_7d(recovery),
        "cycling_km": _sum(_of_type(activities, RIDE_TYPES), "distance_km"),
        "running_km": _sum(_of_type(activities, RUN_TYPES), "distance_km"),
        "active_hours": moving_min / 60 if moving_min else None,
        "gym_sets": float(gym["sets"].fillna(1).sum()) if not gym.empty and "sets" in gym.columns else None,
    }


# (id, label, unit, decimals, which direction is good: "up", "down" or None when it depends)
SECTIONS = [
    ("Body", [
        ("weight", "Weight", "lb", 1, "down"),
        ("weight_change", "Week change", "lb", 1, "down"),
        ("body_fat", "Body fat", "%", 1, "down"),
        ("lean_mass", "Lean mass", "lb", 1, "up"),
    ]),
    ("Energy", [
        ("calories_eaten", "Calories eaten", "kcal", 0, None),
        ("active_calories", "Active calories", "kcal", 0, "up"),
        ("deficit", "Est. deficit", "kcal", 0, None),
        ("protein", "Avg protein", "g", 0, "up"),
    ]),
    ("Recovery", [
        ("sleep_score", "Sleep score", "", 0, "up"),
        ("hrv", "HRV", "ms", 0, "up"),
        ("resting_hr", "Resting HR", "bpm", 0, "down"),
    ]),
    ("Training", [
        ("cycling_km", "Cycling", "km", 1, "up"),
        ("running_km", "Running", "km", 1, "up"),
        ("active_hours", "Active time", "h", 1, "up"),
        ("gym_sets", "Gym sets", "", 0, "up"),
    ]),
]


# Cards that only show up when the week or the week before has a value, as on Cardio: someone
# who doesn't run shouldn't see an empty Running card every week.
OPTIONAL_CARDS = {"running_km"}


def _sections(current: dict, previous: dict) -> list[dict]:
    return [
        {
            "title": title,
            "metrics": [
                {
                    "id": key,
                    "label": label,
                    "value": _num(current[key]),
                    "previous": _num(previous[key]),
                    "unit": unit,
                    "decimals": decimals,
                    "goodWhen": good,
                }
                for key, label, unit, decimals, good in metrics
                if key not in OPTIONAL_CARDS or current[key] is not None or previous[key] is not None
            ],
        }
        for title, metrics in SECTIONS
    ]


def _weekly_series(weekly: pd.DataFrame, column: str, week_start: pd.Timestamp, fill: float | None) -> list[dict]:
    """The TREND_WEEKS weeks ending with week_start, oldest first, including empty weeks."""
    index = pd.DatetimeIndex([week_start - pd.Timedelta(weeks=n) for n in range(TREND_WEEKS - 1, -1, -1)])
    values = weekly.set_index("week")[column].reindex(index) if not weekly.empty else pd.Series(index=index, dtype=float)
    if fill is not None:
        values = values.fillna(fill)
    return [{"label": f"{week:%b %d}", "value": _num(value)} for week, value in values.items()]


def _goal(body_through: pd.DataFrame) -> dict:
    """Progress to the weight goal from the latest weigh-in up to the end of the week."""
    weighed = body_through.dropna(subset=["weight_lb"]) if not body_through.empty and "weight_lb" in body_through.columns else body_through
    latest = weighed.sort_values("date").iloc[-1] if not weighed.empty else None
    weight = _num(latest["weight_lb"]) if latest is not None else None
    return {
        "start": STARTING_WEIGHT_LB,
        "target": TARGET_WEIGHT_LB,
        "weight": weight,
        "date": f"{latest['date']:%Y-%m-%d}" if latest is not None else None,
        "progress": _num(progress_to_goal(weight)),
        "toGo": _num(weight - TARGET_WEIGHT_LB) if weight is not None else None,
    }


@router.get("/dashboard")
def dashboard(
    week: str | None = Query(default=None, description="Week start (a Monday), YYYY-MM-DD"),
    username: str = Depends(current_user),
) -> dict:
    data = UserData.load(username)
    selected, week_fields = select_week(week, current_week_start(), data.weeks_with_data())
    has_data = week_fields["hasData"]

    current = _week_values(data, selected)
    previous = _week_values(data, selected - pd.Timedelta(weeks=1))

    body_through = filter_through_week(data.body, "date", selected)
    rides_through = _of_type(filter_through_week(data.activities, "start_date", selected), RIDE_TYPES)
    nutrition = filter_week(data.nutrition, "date", selected)
    days = pd.date_range(selected, periods=7)
    daily_kcal = (
        nutrition.assign(day=nutrition["date"].dt.normalize()).groupby("day")["calories_consumed"].sum().reindex(days)
        if not nutrition.empty
        else pd.Series(index=days, dtype=float)
    )

    return {
        "user": username,
        **week_fields,
        "goal": _goal(body_through),
        "coach": weekly_summary(
            body_through,
            filter_through_week(data.recovery, "date", selected),
            filter_through_week(data.nutrition, "date", selected),
            filter_week(data.activities, "start_date", selected),
            data.planned,
            week_start=selected,
        )
        if has_data
        else None,
        "sections": _sections(current, previous),
        "charts": {
            "weight": _weekly_series(weekly_average_weight(body_through), "weight_lb", selected, None),
            "rideKm": _weekly_series(weekly_sum(rides_through, "distance_km", "start_date"), "distance_km", selected, 0.0),
            "calories": [{"label": f"{day:%a}", "value": _num(value)} for day, value in daily_kcal.items()],
            "calorieTarget": list(CALORIE_TARGET),
        },
    }
