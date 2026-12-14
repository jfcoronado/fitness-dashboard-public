"""Cardio page data (rides and runs from Strava) and the planned rides the coach uses."""
from __future__ import annotations

import datetime as dt

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel, Field

from api.deps import current_user
from api.history import CardSpec, cards, weekly_points
from api.weeks import current_week_start, num, select_week
from src.accounts import as_user
from src.coach import LONG_RIDE_MINUTES
from src.config import local_timezone
from src.database import get_connection, read_table, upsert_dataframe
from src.strava import RIDE_TYPES, RUN_TYPES
from src.weeks import filter_through_week, filter_week, week_options

router = APIRouter(prefix="/api", tags=["cardio"])

METRICS: list[CardSpec] = [
    ("ride_km", "Bike distance", "km", 1, "up"),
    ("ride_hours", "Bike time", "h", 1, "up"),
    ("ride_speed", "Bike speed", "km/h", 1, "up"),
    ("ride_watts", "Bike power", "W", 0, "up"),
    ("run_km", "Run distance", "km", 1, "up"),
    ("calories", "Calories", "kcal", 0, "up"),
    ("heartrate", "Average HR", "bpm", 0, None),
    ("suffer_score", "Suffer score", "", 0, None),
]

# Cards that only show up when the week or the week before has a value: running (a cyclist who
# stopped running shouldn't see empty run widgets), average heart rate (only with a heart-rate
# strap) and Strava's suffer score (Relative Effort), which also needs a subscription.
OPTIONAL_CARDS = {"run_km", "heartrate", "suffer_score"}

# (id, title, unit, column, which activities)
WEEKLY = [
    ("ride_km", "Bike distance", "km", "distance_km", RIDE_TYPES),
    ("ride_hours", "Bike time", "h", "moving_time_hours", RIDE_TYPES),
    ("ride_elevation", "Bike elevation gain", "m", "elevation_gain_m", RIDE_TYPES),
    ("ride_calories", "Bike calories", "kcal", "calories", RIDE_TYPES),
    ("run_km", "Running distance", "km", "distance_km", RUN_TYPES),
    ("run_calories", "Running calories", "kcal", "calories", RUN_TYPES),
]


def _of_type(df: pd.DataFrame, types: tuple[str, ...]) -> pd.DataFrame:
    if df.empty or "type" not in df.columns:
        return df.iloc[0:0]
    return df[df["type"].isin(types)]


def _total(df: pd.DataFrame, column: str) -> float | None:
    if df.empty or column not in df.columns or not df[column].notna().any():
        return None
    return float(df[column].sum())


def _time_weighted(df: pd.DataFrame, column: str) -> float | None:
    """Average of a per-activity value weighted by moving time (a 3-hour ride counts more than
    a 20-minute spin); a plain mean when moving times are missing."""
    if df.empty or column not in df.columns:
        return None
    data = df.dropna(subset=[column])
    if data.empty:
        return None
    weights = data["moving_time_min"].fillna(0) if "moving_time_min" in data.columns else pd.Series(0, index=data.index)
    if weights.sum() <= 0:
        return float(data[column].mean())
    return float((data[column] * weights).sum() / weights.sum())


def _week_values(activities: pd.DataFrame, week: pd.Timestamp) -> dict[str, float | None]:
    rows = filter_week(activities, "start_date", week)
    rides = _of_type(rows, RIDE_TYPES)
    ride_km = _total(rides, "distance_km")
    ride_min = _total(rides, "moving_time_min")
    return {
        "ride_km": ride_km,
        "ride_hours": ride_min / 60 if ride_min else None,
        # Distance over time, so long rides weigh more than short ones.
        "ride_speed": ride_km / (ride_min / 60) if ride_km and ride_min else None,
        "ride_watts": _time_weighted(rides, "average_watts"),
        "run_km": _total(_of_type(rows, RUN_TYPES), "distance_km"),
        "calories": _total(rows, "calories"),
        "heartrate": _time_weighted(rows, "average_heartrate"),
        "suffer_score": _total(rows, "suffer_score"),
    }


def _activity(row) -> dict:
    return {
        "id": str(row.strava_id),
        # Stored in UTC; shown in local time.
        "start": f"{row.start_date.tz_localize('UTC').tz_convert(local_timezone()):%Y-%m-%dT%H:%M}",
        "type": row.type,
        "name": row.name if isinstance(row.name, str) else None,
        "distanceKm": num(row.distance_km),
        "movingMin": num(row.moving_time_min),
        "elevationM": num(row.elevation_gain_m),
        "calories": num(row.calories),
        "heartrate": num(row.average_heartrate),
        "speedKmh": num(row.average_speed_kmh),
        "watts": num(row.average_watts),
        "sufferScore": num(row.suffer_score),
    }


def _weight_vs_rides(body: pd.DataFrame, rides: pd.DataFrame) -> list[dict]:
    """Each ride with the latest weigh-in on or before it."""
    if body.empty or rides.empty or "weight_lb" not in body.columns:
        return []
    weights = body.dropna(subset=["date", "weight_lb"]).sort_values("date")[["date", "weight_lb"]]
    rides = rides.dropna(subset=["start_date"]).sort_values("start_date")
    if weights.empty or rides.empty:
        return []
    merged = pd.merge_asof(rides, weights, left_on="start_date", right_on="date", direction="backward").dropna(subset=["weight_lb"])
    return [
        {"date": f"{row.start_date:%Y-%m-%d}", "weight": num(row.weight_lb), "speed": num(row.average_speed_kmh), "watts": num(row.average_watts)}
        for row in merged.itertuples()
    ]


@router.get("/cardio")
def cardio(
    week: str | None = Query(default=None, description="Week start (a Monday), YYYY-MM-DD"),
    username: str = Depends(current_user),
) -> dict:
    activities = read_table("strava_activities", username)
    selected, week_fields = select_week(week, current_week_start(), week_options((activities, "start_date")))
    history = filter_through_week(activities, "start_date", selected)
    if not history.empty and "moving_time_min" in history.columns:
        history = history.assign(moving_time_hours=history["moving_time_min"] / 60)
    start = history["start_date"].min().to_period("W").start_time if not history.empty else None
    week_rows = filter_week(activities, "start_date", selected).sort_values("start_date", ascending=False) if not activities.empty else activities

    return {
        **week_fields,
        "metrics": [
            card
            for card in cards(METRICS, _week_values(activities, selected), _week_values(activities, selected - pd.Timedelta(weeks=1)))
            if card["id"] not in OPTIONAL_CARDS or card["value"] is not None or card["previous"] is not None
        ],
        "weekly": [
            # Every chart starts at the first activity of any kind, so they line up.
            # Run charts are hidden in the browser when the chosen range has no runs.
            {
                "id": key,
                "title": title,
                "unit": unit,
                "hideWhenEmpty": types == RUN_TYPES,
                "points": weekly_points(_of_type(history, types), column, "start_date", selected, start) if start is not None else [],
            }
            for key, title, unit, column, types in WEEKLY
        ],
        "activities": [_activity(row) for row in week_rows.itertuples()],
        "weightVsRides": _weight_vs_rides(filter_through_week(read_table("body_metrics", username), "date", selected), _of_type(history, RIDE_TYPES)),
    }


# --- Planned rides -------------------------------------------------------------------------


def _today() -> dt.date:
    return pd.Timestamp.now(tz=local_timezone()).date()


def _upcoming(username: str) -> dict:
    planned = read_table("planned_rides", username)
    if not planned.empty:
        planned = planned[planned["date"] >= pd.Timestamp(_today())].sort_values("date")
    return {
        "longRideMinutes": LONG_RIDE_MINUTES,
        "rides": [
            {"date": f"{row.date:%Y-%m-%d}", "durationMin": num(row.duration_min), "notes": row.notes if isinstance(row.notes, str) else None}
            for row in planned.itertuples()
        ],
    }


class PlannedRide(BaseModel):
    durationMin: int = Field(ge=10, le=900)
    notes: str | None = Field(default=None, max_length=200)


DatePath = Path(pattern=r"^\d{4}-\d{2}-\d{2}$", description="YYYY-MM-DD")


def _parse_day(day: str) -> dt.date:
    try:
        return dt.date.fromisoformat(day)
    except ValueError:
        raise HTTPException(status_code=422, detail="date must be YYYY-MM-DD.") from None


@router.get("/planned-rides")
def planned_rides(username: str = Depends(current_user)) -> dict:
    return _upcoming(username)


@router.put("/planned-rides/{day}")
def save_planned_ride(ride: PlannedRide, day: str = DatePath, username: str = Depends(current_user)) -> dict:
    """Save the ride planned for a day; a day holds one ride, so this replaces any earlier one."""
    date = _parse_day(day)
    if date < _today():
        raise HTTPException(status_code=422, detail="Plan rides for today or later.")
    notes = (ride.notes or "").strip() or None
    with as_user(username):
        upsert_dataframe(
            pd.DataFrame([{"date": date.isoformat(), "duration_min": float(ride.durationMin), "notes": notes}]),
            "planned_rides",
            ["date"],
            overwrite_nulls=True,  # blank notes clear the old ones
        )
    return _upcoming(username)


@router.delete("/planned-rides/{day}")
def delete_planned_ride(day: str = DatePath, username: str = Depends(current_user)) -> dict:
    date = _parse_day(day)
    with get_connection() as conn:
        conn.execute("DELETE FROM planned_rides WHERE username = ? AND date = ?", (username, date.isoformat()))
        conn.commit()
    return _upcoming(username)
