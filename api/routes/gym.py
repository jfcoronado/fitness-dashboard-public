"""Gym page data (Hevy sets plus exercises entered by hand), and adding or deleting the
hand-entered ones. Hevy stores one row per set; manual entries are one row per exercise
(sets x reps at a weight)."""
from __future__ import annotations

import datetime as dt
import re

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field, field_validator

from api.deps import current_user
from api.history import CardSpec, cards, weekly_points
from api.weeks import current_week_start, num, select_week
from src.config import local_timezone
from src.database import get_connection, read_table
from src.weeks import filter_through_week, filter_week, week_options

router = APIRouter(prefix="/api", tags=["gym"])

MUSCLE_GROUPS = ["Chest", "Back", "Shoulders", "Arms", "Legs", "Glutes", "Core", "Full Body", "Cardio", "Other"]
WORKOUT_TYPES = ["Strength", "Hypertrophy", "Conditioning", "Mobility", "Cardio", "Other"]
# Only these can be deleted from the app; Hevy rows come back on the next sync anyway.
EDITABLE_SOURCES = ("manual", "import")

METRICS: list[CardSpec] = [
    ("sessions", "Sessions", "", 0, "up"),
    ("days", "Training days", "", 0, "up"),
    ("sets", "Working sets", "", 0, "up"),
    ("volume", "Volume", "lb", 0, "up"),
    ("calories", "Calories", "kcal", 0, "up"),
]

WEEKLY = [
    ("volume", "Volume", "lb"),
    ("working_sets", "Working sets", "sets"),
    ("calories", "Calories", "kcal"),
]

_SET_TYPE = re.compile(r"set_type=(\w+)")


def prepare_sets(rows: pd.DataFrame) -> pd.DataFrame:
    """Adds source, set type, working sets, volume and a session key to every row."""
    if rows.empty:
        return rows
    rows = rows.copy()
    rows["source"] = rows["source"].fillna("manual") if "source" in rows.columns else "manual"
    notes = rows["notes"].fillna("").astype(str) if "notes" in rows.columns else pd.Series("", index=rows.index)
    rows["set_type"] = notes.str.extract(_SET_TYPE, expand=False).fillna("normal")
    sets = rows["sets"].fillna(1)
    rows["working_sets"] = sets.where(rows["set_type"] != "warmup", 0)
    rows["volume"] = sets * rows["reps"].fillna(0) * rows["weight_lb"].fillna(0)
    rows["calories"] = pd.to_numeric(rows["calories"], errors="coerce")
    # A Hevy workout has an id; a manual one is that day's workout type.
    fallback = rows["date"].dt.strftime("%Y-%m-%d") + "|" + rows["workout_type"].fillna("").astype(str)
    hevy_ids = rows["hevy_workout_id"].astype("string") if "hevy_workout_id" in rows.columns else pd.Series(pd.NA, index=rows.index, dtype="string")
    rows["session"] = hevy_ids.where(hevy_ids.notna(), fallback)
    return rows


def _week_values(gym: pd.DataFrame, week: pd.Timestamp) -> dict[str, float | None]:
    rows = filter_week(gym, "date", week)
    if rows.empty:
        return {key: None for key, *_ in METRICS}
    return {
        "sessions": float(rows["session"].nunique()),
        "days": float(rows["date"].dt.normalize().nunique()),
        "sets": float(rows["working_sets"].sum()),
        "volume": float(rows["volume"].sum()),
        "calories": float(rows["calories"].sum()) if rows["calories"].notna().any() else None,
    }


def _set_label(row) -> str:
    reps = int(row.reps) if pd.notna(row.reps) else None
    weight = num(row.weight_lb)
    count = int(row.sets) if pd.notna(row.sets) and row.sets > 1 else None
    text = f"{reps}" if reps is not None else "—"
    if count:  # a manual entry: "3 × 10 @ 135 lb"
        text = f"{count} × {text}" + (f" @ {weight:g} lb" if weight else "")
    elif weight:  # one Hevy set: "8 × 135 lb"
        text += f" × {weight:g} lb"
    return f"{text} (warm-up)" if row.set_type == "warmup" else text


def _sessions(rows: pd.DataFrame) -> list[dict]:
    """The week's sessions, newest first, each with its exercises in the order done."""
    sessions = []
    for key, session in rows.sort_values(["date", "id"]).groupby("session", sort=False):
        exercises = []
        for name, sets in session.groupby(session["exercise"].fillna("Exercise"), sort=False):
            first = sets.iloc[0]
            editable = first.source in EDITABLE_SOURCES
            exercises.append(
                {
                    "name": name,
                    "muscleGroup": first.muscle_group if isinstance(first.muscle_group, str) else None,
                    "sets": [_set_label(row) for row in sets.itertuples()],
                    "workingSets": num(sets["working_sets"].sum()),
                    "topWeight": num(sets["weight_lb"].max()),
                    "volume": num(sets["volume"].sum()),
                    # Manual entries can be deleted one by one.
                    "ids": [int(i) for i in sets["id"]] if editable else [],
                }
            )
        first = session.iloc[0]
        sessions.append(
            {
                "key": str(key),
                "date": f"{first.date:%Y-%m-%d}",
                "title": first.workout_type if isinstance(first.workout_type, str) else "Workout",
                "source": first.source,
                "volume": num(session["volume"].sum()),
                "workingSets": num(session["working_sets"].sum()),
                "calories": num(session["calories"].sum()) if session["calories"].notna().any() else None,
                "exercises": exercises,
            }
        )
    return sorted(sessions, key=lambda s: s["date"], reverse=True)


def _progress(history: pd.DataFrame) -> list[dict]:
    """Heaviest working weight per day for every exercise, most recently trained first."""
    data = history[(history["weight_lb"].fillna(0) > 0) & (history["set_type"] != "warmup")].dropna(subset=["exercise"]) if not history.empty else history
    if data.empty:
        return []
    daily = data.groupby([data["exercise"], data["date"].dt.normalize()])["weight_lb"].max().reset_index()
    order = daily.groupby("exercise")["date"].max().sort_values(ascending=False).index
    return [
        {"exercise": name, "points": [{"date": f"{row.date:%Y-%m-%d}", "value": num(row.weight_lb)} for row in daily[daily["exercise"] == name].itertuples()]}
        for name in order
    ]


@router.get("/gym")
def gym(
    week: str | None = Query(default=None, description="Week start (a Monday), YYYY-MM-DD"),
    username: str = Depends(current_user),
) -> dict:
    rows = prepare_sets(read_table("gym_sessions", username))
    selected, week_fields = select_week(week, current_week_start(), week_options((rows, "date")))
    history = filter_through_week(rows, "date", selected)
    week_rows = filter_week(rows, "date", selected)
    start = history["date"].min().to_period("W").start_time if not history.empty else None
    by_group = (
        week_rows.groupby(week_rows["muscle_group"].fillna("Other"))["volume"].sum().sort_values(ascending=False)
        if not week_rows.empty
        else pd.Series(dtype=float)
    )
    return {
        **week_fields,
        "metrics": cards(METRICS, _week_values(rows, selected), _week_values(rows, selected - pd.Timedelta(weeks=1))),
        "sessions": _sessions(week_rows) if not week_rows.empty else [],
        "muscleGroups": [{"name": name, "volume": num(volume)} for name, volume in by_group.items()],
        "weekly": [
            {"id": key, "title": title, "unit": unit, "points": weekly_points(history, key, "date", selected, start) if start is not None else []}
            for key, title, unit in WEEKLY
        ],
        "progress": _progress(history),
        "options": {"muscleGroups": MUSCLE_GROUPS, "workoutTypes": WORKOUT_TYPES},
    }


# --- Manual entries ------------------------------------------------------------------------


class GymEntry(BaseModel):
    date: dt.date
    workoutType: str = Field(max_length=40)
    muscleGroup: str = Field(max_length=40)
    exercise: str = Field(min_length=1, max_length=100)
    sets: int = Field(ge=1, le=20)
    reps: int = Field(ge=1, le=100)
    weightLb: float = Field(default=0, ge=0, le=1000)
    calories: float | None = Field(default=None, ge=0, le=3000)
    notes: str | None = Field(default=None, max_length=500)

    @field_validator("exercise", "notes")
    @classmethod
    def _strip(cls, value: str | None) -> str | None:
        return value.strip() if isinstance(value, str) else value


@router.post("/gym/entries", status_code=status.HTTP_201_CREATED)
def add_entry(entry: GymEntry, username: str = Depends(current_user)) -> dict:
    if not entry.exercise:
        raise HTTPException(status_code=422, detail="Enter the exercise name.")
    if entry.date > pd.Timestamp.now(tz=local_timezone()).date():
        raise HTTPException(status_code=422, detail="The date cannot be in the future.")
    if entry.muscleGroup not in MUSCLE_GROUPS or entry.workoutType not in WORKOUT_TYPES:
        raise HTTPException(status_code=422, detail="Unknown workout type or muscle group.")
    with get_connection() as conn:
        cursor = conn.execute(
            "INSERT INTO gym_sessions (username, date, workout_type, muscle_group, exercise, sets, reps, weight_lb, calories, notes, source)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'manual')",
            (
                username,
                entry.date.isoformat(),
                entry.workoutType,
                entry.muscleGroup,
                entry.exercise,
                entry.sets,
                entry.reps,
                entry.weightLb,
                entry.calories or None,
                entry.notes or None,
            ),
        )
        conn.commit()
    return {"id": cursor.lastrowid, "week": f"{pd.Timestamp(entry.date) - pd.Timedelta(days=entry.date.weekday()):%Y-%m-%d}"}


@router.delete("/gym/entries/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_entry(entry_id: int, username: str = Depends(current_user)) -> None:
    with get_connection() as conn:
        deleted = conn.execute(
            "DELETE FROM gym_sessions WHERE id = ? AND username = ? AND COALESCE(source, 'manual') IN (?, ?)",
            (entry_id, username, *EDITABLE_SOURCES),
        ).rowcount
        conn.commit()
    if not deleted:
        raise HTTPException(status_code=404, detail="No manual entry with that id.")
