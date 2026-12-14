from __future__ import annotations

from datetime import date, datetime, timedelta

import pandas as pd
import requests

from src.config import env
from src.database import get_user_credential, set_user_credential, upsert_dataframe


API_URL = "https://api.ultrahuman.com/api/v1/metrics"


def api_token() -> str | None:
    # ULTRAHUMAN_API_KEY is a legacy alias; routing it through get_user_credential
    # keeps the .env fallback limited to the default user.
    return get_user_credential("ultrahuman", "token", "ULTRAHUMAN_TOKEN") or get_user_credential(
        "ultrahuman", "token", "ULTRAHUMAN_API_KEY"
    )


def client_id() -> str | None:
    return env("ULTRAHUMAN_CLIENT_ID") or env("ULTRAHUMAN_CLIEN_ID")


def credentials_ready() -> bool:
    return bool(api_token())


def save_token(value: str) -> None:
    set_user_credential("ultrahuman", "token", value)


def fetch_daily_metrics(day: date | str) -> dict:
    token = api_token()
    if not token:
        raise RuntimeError("Missing ULTRAHUMAN_TOKEN in .env.")
    day_value = _parse_date(day).isoformat()
    response = requests.get(
        API_URL,
        headers={"Authorization": token},
        params={"date": day_value},
        timeout=30,
    )
    response.raise_for_status()
    return response.json()


def sync(start_date: str | None = None, end_date: str | None = None, days: int = 7) -> int:
    if not credentials_ready():
        raise RuntimeError("Missing ULTRAHUMAN_TOKEN in .env. Use import_ultrahuman_csv.py as fallback.")
    dates = _date_range(start_date, end_date, days)
    rows = [_map_daily_payload(day, fetch_daily_metrics(day)) for day in dates]
    df = pd.DataFrame(rows)
    return upsert_dataframe(df.dropna(subset=["date"]), "ultrahuman_daily", ["date"])


def _date_range(start_date: str | None, end_date: str | None, days: int) -> list[date]:
    if start_date or end_date:
        end = _parse_date(end_date) if end_date else date.today()
        start = _parse_date(start_date) if start_date else end
    else:
        end = date.today()
        start = end - timedelta(days=max(days, 1) - 1)
    if start > end:
        start, end = end, start
    total_days = (end - start).days + 1
    return [start + timedelta(days=offset) for offset in range(total_days)]


def _map_daily_payload(day: date, payload: dict) -> dict:
    metrics = payload.get("data", {}).get("metric_data", [])
    by_type = {metric.get("type"): metric.get("object") or {} for metric in metrics}
    sleep = by_type.get("Sleep", {})
    sleep_score = sleep.get("sleep_score") or {}
    total_sleep = sleep.get("total_sleep") or {}
    steps = by_type.get("steps", {})
    recovery = by_type.get("recovery_index", {})
    active_minutes = by_type.get("active_minutes", {})
    sleep_hrv = by_type.get("avg_sleep_hrv", {})
    hrv = by_type.get("hrv", {})
    sleep_rhr = by_type.get("sleep_rhr", {})
    night_rhr = by_type.get("night_rhr", {})
    vo2_max = by_type.get("vo2_max", {})

    return {
        "date": day.isoformat(),
        "sleep_score": _number(sleep_score.get("score")),
        "sleep_duration_hours": _duration_hours(total_sleep),
        "recovery_score": _number(recovery.get("value")),
        "hrv_ms": _number(sleep_hrv.get("value")) or _number(hrv.get("avg")),
        "resting_heart_rate": _number(sleep_rhr.get("value")) or _number(night_rhr.get("avg")),
        "steps": _number(steps.get("total")),
        "total_calories": None,
        "active_calories": None,
        "activity_minutes": _number(active_minutes.get("value")),
        "stress_score": None,
        "vo2_max": _value(vo2_max),
        "deep_sleep_hours": _stage_hours(sleep, "deep_sleep"),
        "rem_sleep_hours": _stage_hours(sleep, "rem_sleep"),
        "sleep_efficiency": _sleep_efficiency(sleep),
        "skin_temp_c": _night_skin_temp(sleep),
        "temp_deviation_c": _value(sleep.get("temperature_deviation")),
        "source": "ultrahuman",
    }


# The API has sent the Sleep object in two shapes: with direct keys (sleep_score, total_sleep,
# deep_sleep, ...) and, in the current docs, with lists (sleep_stages, quick_metrics) and graphs.
# Each reader below tries the direct key first and then the list, and gives None if neither is there.


def _value(value) -> float | None:
    """A number sent bare or as an object ({"value": 44}, {"score": 90}, {"avg": 33.6}, ...)."""
    if isinstance(value, dict):
        for key in ("value", "score", "percentage", "avg", "average"):
            if value.get(key) is not None:
                return _number(value.get(key))
        return None
    return _number(value)


def _stage_hours(sleep: dict, stage: str) -> float | None:
    direct = sleep.get(stage)
    if isinstance(direct, dict):
        hours = _duration_hours(direct)
        if hours is not None:
            return hours
    for item in _items(sleep.get("sleep_stages")):
        if item.get("type") == stage and _number(item.get("stage_time")) is not None:
            return _number(item.get("stage_time")) / 3600
    return None


def _sleep_efficiency(sleep: dict) -> float | None:
    direct = _value(sleep.get("sleep_efficiency"))
    if direct is not None:
        return direct
    for item in _items(sleep.get("quick_metrics")):
        if item.get("type") in ("sleep_efic", "sleep_efficiency"):
            return _number(item.get("value"))
    return None


def _night_skin_temp(sleep: dict) -> float | None:
    """Average skin temperature during sleep, in °C."""
    graph = sleep.get("temp_graph")
    if isinstance(graph, dict):
        average = _value(graph.get("gist_object"))
        if average is not None:
            return average
    return _value(sleep.get("average_body_temperature"))


def _items(value) -> list[dict]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _duration_hours(value: dict) -> float | None:
    if not isinstance(value, dict):
        return None
    if value.get("minutes") is not None:
        return _number(value.get("minutes")) / 60
    for key in ("seconds", "stage_time"):
        if _number(value.get(key)) is not None:
            return _number(value.get(key)) / 3600
    if value.get("hours") is not None:
        hours = _number(value.get("hours"))
        remaining = _number(value.get("remaining_minutes")) or 0
        return hours + remaining / 60
    return None


def _parse_date(value: date | str | None) -> date:
    if isinstance(value, date):
        return value
    if not value:
        return date.today()
    return datetime.strptime(value, "%Y-%m-%d").date()


def _number(value):
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
