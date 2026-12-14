from __future__ import annotations

from urllib.parse import urlencode

import requests

from src.config import env
from src.accounts import active_username
from src.database import get_connection, get_user_credential, init_db, set_user_credential


TOKEN_URL = "https://www.strava.com/oauth/token"
AUTHORIZE_URL = "https://www.strava.com/oauth/authorize"
ACTIVITIES_URL = "https://www.strava.com/api/v3/athlete/activities"
ACTIVITY_URL = "https://www.strava.com/api/v3/activities/{activity_id}"
DEFAULT_REDIRECT_URI = "http://localhost"
DEFAULT_SCOPE = "read,activity:read_all"


def credentials_ready(include_refresh_token: bool = True) -> bool:
    app_ready = bool(env("STRAVA_CLIENT_ID") and env("STRAVA_CLIENT_SECRET"))
    if not include_refresh_token:
        return app_ready
    return app_ready and bool(_refresh_token())


def authorization_url(redirect_uri: str = DEFAULT_REDIRECT_URI, scope: str = DEFAULT_SCOPE) -> str:
    client_id = env("STRAVA_CLIENT_ID")
    if not client_id:
        raise RuntimeError("Missing STRAVA_CLIENT_ID in .env.")
    params = urlencode(
        {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "approval_prompt": "force",
            "scope": scope,
        }
    )
    return f"{AUTHORIZE_URL}?{params}"


def exchange_code_for_token(code: str) -> dict:
    payload = {
        "client_id": env("STRAVA_CLIENT_ID"),
        "client_secret": env("STRAVA_CLIENT_SECRET"),
        "code": code.strip(),
        "grant_type": "authorization_code",
    }
    if not all(payload.values()):
        raise RuntimeError("Missing Strava client credentials or authorization code.")
    response = requests.post(TOKEN_URL, data=payload, timeout=30)
    response.raise_for_status()
    return response.json()


def refresh_access_token() -> str:
    payload = {
        "client_id": env("STRAVA_CLIENT_ID"),
        "client_secret": env("STRAVA_CLIENT_SECRET"),
        "refresh_token": _refresh_token(),
        "grant_type": "refresh_token",
    }
    if not all(payload.values()):
        raise RuntimeError("Missing Strava credentials in .env.")
    response = requests.post(TOKEN_URL, data=payload, timeout=30)
    response.raise_for_status()
    token = response.json()
    refresh_token = token.get("refresh_token")
    if refresh_token:
        save_env_value("STRAVA_REFRESH_TOKEN", refresh_token)
    return token["access_token"]


def fetch_activities(per_page: int = 100, pages: int = 2, token: str | None = None) -> list[dict]:
    access_token = token or refresh_access_token()
    activities: list[dict] = []
    for page in range(1, pages + 1):
        response = requests.get(
            ACTIVITIES_URL,
            headers={"Authorization": f"Bearer {access_token}"},
            params={"per_page": per_page, "page": page},
            timeout=30,
        )
        response.raise_for_status()
        batch = response.json()
        if not batch:
            break
        activities.extend(batch)
        if len(batch) < per_page:
            break
    return activities


def fetch_activity_detail(activity_id: str | int, token: str | None = None) -> dict:
    access_token = token or refresh_access_token()
    response = requests.get(
        ACTIVITY_URL.format(activity_id=activity_id),
        headers={"Authorization": f"Bearer {access_token}"},
        params={"include_all_efforts": "false"},
        timeout=30,
    )
    response.raise_for_status()
    return response.json()


DEFAULT_ACTIVITY_TYPES = ("Ride", "VirtualRide", "Run", "VirtualRun")
RIDE_TYPES = ("Ride", "VirtualRide")
RUN_TYPES = ("Run", "VirtualRun")


def sync(per_page: int = 100, pages: int = 2, activity_types: tuple[str, ...] = DEFAULT_ACTIVITY_TYPES) -> int:
    import pandas as pd

    from src.database import upsert_dataframe

    init_db()
    token = refresh_access_token()
    activities = [
        activity
        for activity in fetch_activities(per_page, pages, token)
        if activity.get("type") in activity_types
    ]
    existing_ids = _existing_activity_ids()
    # Activities synced before start_date switched to local time were stored in UTC. The
    # summary list already carries start_date_local, so fix those dates without detail calls.
    local_dates = [
        {"strava_id": str(activity.get("id")), "start_date": activity.get("start_date_local")}
        for activity in activities
        if str(activity.get("id")) in existing_ids and activity.get("start_date_local")
    ]
    upsert_dataframe(pd.DataFrame(local_dates), "strava_activities", ["strava_id"])
    new_activities = [activity for activity in activities if str(activity.get("id")) not in existing_ids]
    rows: list[dict] = []
    try:
        for activity in new_activities:
            rows.append(_map_activity(_activity_with_detail(activity, token)))
    finally:
        # Each new activity costs a detail request, so a large backlog can hit Strava's
        # rate limit mid-sync. Save what was fetched; the next sync skips those ids.
        upsert_dataframe(pd.DataFrame(rows), "strava_activities", ["strava_id"])
    return len(rows)


def save_env_value(name: str, value: str) -> None:
    # Only the per-user refresh token can be saved; app-level Strava credentials are set in .env.
    if name != "STRAVA_REFRESH_TOKEN":
        raise ValueError(f"{name} is not a per-user Strava credential.")
    set_user_credential("strava", "refresh_token", value)


def _refresh_token() -> str | None:
    return get_user_credential("strava", "refresh_token", "STRAVA_REFRESH_TOKEN")


def _map_activity(activity: dict) -> dict:
    return {
        "strava_id": str(activity.get("id")),
        "name": activity.get("name"),
        "type": activity.get("type"),
        # Local wall-clock time (Strava suffixes it with "Z" anyway), so an evening ride lands
        # on the day it was ridden rather than the next UTC day.
        "start_date": activity.get("start_date_local") or activity.get("start_date"),
        "distance_km": _divide(activity.get("distance"), 1000),
        "moving_time_min": _divide(activity.get("moving_time"), 60),
        "elapsed_time_min": _divide(activity.get("elapsed_time"), 60),
        "elevation_gain_m": activity.get("total_elevation_gain"),
        "average_speed_kmh": _multiply(activity.get("average_speed"), 3.6),
        "max_speed_kmh": _multiply(activity.get("max_speed"), 3.6),
        "average_watts": activity.get("average_watts"),
        "kilojoules": activity.get("kilojoules"),
        "average_heartrate": activity.get("average_heartrate"),
        "max_heartrate": activity.get("max_heartrate"),
        "suffer_score": activity.get("suffer_score"),
        "calories": activity.get("calories"),
        "source": "strava",
    }


def _activity_with_detail(activity: dict, token: str) -> dict:
    activity_id = activity.get("id")
    if not activity_id:
        return activity
    detail = fetch_activity_detail(activity_id, token)
    return {**activity, **detail}


def _existing_activity_ids() -> set[str]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT strava_id FROM strava_activities WHERE username = ?",
            (active_username(),),
        ).fetchall()
    return {str(row["strava_id"]) for row in rows if row["strava_id"] is not None}


def _divide(value, divisor: float):
    return None if value is None else float(value) / divisor


def _multiply(value, multiplier: float):
    return None if value is None else float(value) * multiplier
