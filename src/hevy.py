from __future__ import annotations


import pandas as pd
import requests

from src.accounts import active_username
from src.config import STARTING_WEIGHT_LB, env, local_timezone
from src.database import get_connection, get_user_credential, init_db, set_user_credential


BASE_URL = "https://api.hevyapp.com"
KG_TO_LB = 2.2046226218
MUSCLE_GROUPS = {
    "abdominals": "Core",
    "abductors": "Legs",
    "adductors": "Legs",
    "back": "Back",
    "biceps": "Arms",
    "calves": "Legs",
    "cardio": "Cardio",
    "chest": "Chest",
    "forearms": "Arms",
    "full_body": "Full Body",
    "glutes": "Glutes",
    "hamstrings": "Legs",
    "lats": "Back",
    "lower_back": "Back",
    "neck": "Other",
    "quadriceps": "Legs",
    "shoulders": "Shoulders",
    "traps": "Back",
    "triceps": "Arms",
    "upper_back": "Back",
}


def credentials_ready() -> bool:
    return bool(_api_key())


def fetch_workouts(page: int = 1, page_size: int = 10) -> dict:
    api_key = _api_key()
    if not api_key:
        raise RuntimeError("Missing HEVY_API_KEY in .env.")
    response = requests.get(
        f"{BASE_URL}/v1/workouts",
        headers={"api-key": api_key},
        params={"page": page, "pageSize": min(page_size, 10)},
        timeout=30,
    )
    response.raise_for_status()
    return response.json()


def fetch_exercise_templates(page: int = 1, page_size: int = 100) -> dict:
    api_key = _api_key()
    if not api_key:
        raise RuntimeError("Missing HEVY_API_KEY in .env.")
    response = requests.get(
        f"{BASE_URL}/v1/exercise_templates",
        headers={"api-key": api_key},
        params={"page": page, "pageSize": min(page_size, 100)},
        timeout=30,
    )
    response.raise_for_status()
    return response.json()


def sync_workouts(max_pages: int = 5, page_size: int = 10) -> int:
    init_db()
    username = active_username()
    body_weight_lb = _latest_body_weight_lb()

    workouts: list[dict] = []
    for page in range(1, max_pages + 1):
        payload = fetch_workouts(page=page, page_size=page_size)
        workouts.extend(payload.get("workouts") or [])
        page_count = int(payload.get("page_count") or page)
        if page >= page_count:
            break

    templates = fetch_templates_for_workouts(workouts)
    rows = _workouts_to_rows(workouts, templates, body_weight_lb)
    if not rows:
        return 0

    workout_ids = sorted({row["hevy_workout_id"] for row in rows if row.get("hevy_workout_id")})
    columns = [
        "date",
        "workout_type",
        "muscle_group",
        "exercise",
        "sets",
        "reps",
        "weight_lb",
        "calories",
        "notes",
        "hevy_workout_id",
        "hevy_exercise_index",
        "hevy_set_index",
        "source",
    ]
    with get_connection() as conn:
        if workout_ids:
            placeholders = ", ".join(["?"] * len(workout_ids))
            conn.execute(
                f"DELETE FROM gym_sessions WHERE username = ? AND source = 'hevy' AND hevy_workout_id IN ({placeholders})",
                [username, *workout_ids],
            )
        data = pd.DataFrame(rows)[columns].copy()
        data.insert(0, "username", username)
        data.to_sql("gym_sessions", conn, if_exists="append", index=False)
        conn.commit()
    return len(rows)


def fetch_templates_for_workouts(workouts: list[dict]) -> dict[str, dict]:
    template_ids = {
        exercise.get("exercise_template_id")
        for workout in workouts
        for exercise in (workout.get("exercises") or [])
        if exercise.get("exercise_template_id")
    }
    if not template_ids:
        return {}

    templates: dict[str, dict] = {}
    page = 1
    while True:
        payload = fetch_exercise_templates(page=page, page_size=100)
        for template in payload.get("exercise_templates") or []:
            template_id = template.get("id")
            if template_id in template_ids:
                templates[template_id] = template
        page_count = int(payload.get("page_count") or page)
        if page >= page_count or template_ids.issubset(templates.keys()):
            break
        page += 1
    return templates


def save_env_value(name: str, value: str) -> None:
    # Only the per-user API key can be saved; nothing is written to .env.
    if name != "HEVY_API_KEY":
        raise ValueError(f"{name} is not a per-user Hevy credential.")
    set_user_credential("hevy", "api_key", value)


def _api_key() -> str | None:
    return get_user_credential("hevy", "api_key", "HEVY_API_KEY")


def _workouts_to_rows(
    workouts: list[dict],
    templates: dict[str, dict] | None = None,
    body_weight_lb: float | None = None,
) -> list[dict]:
    templates = templates or {}
    rows = []
    for workout in workouts:
        workout_id = workout.get("id")
        # Hevy timestamps are UTC; convert so a late workout keeps its local calendar day.
        workout_date = pd.to_datetime(workout.get("start_time"), errors="coerce", utc=True)
        if pd.isna(workout_date):
            continue
        workout_date = workout_date.tz_convert(local_timezone())
        workout_sets = [
            set_data
            for exercise in workout.get("exercises") or []
            for set_data in exercise.get("sets") or []
        ]
        estimated_calories = _estimated_workout_calories(workout, templates, body_weight_lb, len(workout_sets))
        calories_per_set = estimated_calories / len(workout_sets) if estimated_calories and workout_sets else None
        for exercise in workout.get("exercises") or []:
            exercise_index = exercise.get("index")
            template = templates.get(exercise.get("exercise_template_id")) or {}
            for set_data in exercise.get("sets") or []:
                calories = _first_present(set_data, workout, names=("calories", "calories_kcal"))
                rows.append(
                    {
                        "date": workout_date.date().isoformat(),
                        "workout_type": workout.get("title") or "Strength",
                        "muscle_group": _muscle_group(template),
                        "exercise": exercise.get("title"),
                        "sets": 1,
                        "reps": set_data.get("reps"),
                        "weight_lb": _weight_lb(set_data.get("weight_kg")),
                        "calories": calories if calories is not None else calories_per_set,
                        "notes": _notes(workout, exercise, set_data, estimated=calories is None and calories_per_set is not None),
                        "hevy_workout_id": workout_id,
                        "hevy_exercise_index": exercise_index,
                        "hevy_set_index": set_data.get("index"),
                        "source": "hevy",
                    }
                )
    return [row for row in rows if row.get("exercise")]


def _muscle_group(template: dict) -> str:
    primary = template.get("primary_muscle_group")
    if not primary:
        return "Other"
    return MUSCLE_GROUPS.get(str(primary), str(primary).replace("_", " ").title())


def _weight_lb(weight_kg) -> float | None:
    if weight_kg is None:
        return None
    return float(weight_kg) * KG_TO_LB


def _latest_body_weight_lb() -> float | None:
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT weight_lb
            FROM body_metrics
            WHERE username = ? AND weight_lb IS NOT NULL
            ORDER BY date DESC
            LIMIT 1
            """,
            (active_username(),),
        ).fetchone()
    if row and row["weight_lb"] is not None:
        return float(row["weight_lb"])
    return STARTING_WEIGHT_LB


def _estimated_workout_calories(
    workout: dict,
    templates: dict[str, dict],
    body_weight_lb: float | None,
    set_count: int,
) -> float | None:
    body_weight_kg = _lb_to_kg(body_weight_lb)
    duration_min = _workout_duration_minutes(workout)
    if not duration_min or not body_weight_kg:
        return None

    met = _estimated_met(workout, templates)
    calories = met * 3.5 * body_weight_kg * duration_min / 200
    return max(calories, set_count * 2.0)


def _workout_duration_minutes(workout: dict) -> float | None:
    start = pd.to_datetime(workout.get("start_time"), errors="coerce")
    end = pd.to_datetime(workout.get("end_time"), errors="coerce")
    if pd.notna(start) and pd.notna(end) and end > start:
        minutes = (end - start).total_seconds() / 60
        if 5 <= minutes <= 300:
            return float(minutes)
    duration_seconds = 0
    for exercise in workout.get("exercises") or []:
        for set_data in exercise.get("sets") or []:
            duration_seconds += int(set_data.get("duration_seconds") or 0)
    return duration_seconds / 60 if duration_seconds else None


def _estimated_met(workout: dict, templates: dict[str, dict]) -> float:
    title = str(workout.get("title") or "").lower()
    muscle_groups = {
        _muscle_group(templates.get(exercise.get("exercise_template_id")) or {})
        for exercise in workout.get("exercises") or []
    }
    if "cardio" in title or "Cardio" in muscle_groups:
        return 7.0
    if any(word in title for word in ("conditioning", "hiit", "circuit", "metcon")):
        return 6.0
    if any(word in title for word in ("mobility", "stretch", "recovery")):
        return 2.5
    return 4.5


def _lb_to_kg(weight_lb: float | None) -> float | None:
    if weight_lb is None:
        return None
    return float(weight_lb) / KG_TO_LB


def _first_present(*objects: dict, names: tuple[str, ...]):
    for obj in objects:
        for name in names:
            if obj.get(name) is not None:
                return obj[name]
    return None


def _notes(workout: dict, exercise: dict, set_data: dict, estimated: bool = False) -> str | None:
    notes = []
    for value in (workout.get("description"), exercise.get("notes")):
        if value:
            notes.append(str(value))
    if estimated:
        notes.append("calories_estimated")
    if set_data.get("type") and set_data.get("type") != "normal":
        notes.append(f"set_type={set_data['type']}")
    if set_data.get("rpe") is not None:
        notes.append(f"rpe={set_data['rpe']}")
    if set_data.get("duration_seconds") is not None:
        notes.append(f"duration_seconds={set_data['duration_seconds']}")
    if set_data.get("distance_meters") is not None:
        notes.append(f"distance_meters={set_data['distance_meters']}")
    return " | ".join(notes) or None
