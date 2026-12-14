"""Week selection shared by the page endpoints: every page shows one calendar week (Monday to
Sunday), offers the current week even before any data arrives, and defaults to it."""
from __future__ import annotations

import math

import pandas as pd
from fastapi import HTTPException

from src.config import local_timezone
from src.weeks import week_label


def current_week_start() -> pd.Timestamp:
    today = pd.Timestamp.now(tz=local_timezone()).tz_localize(None).normalize()
    return today - pd.Timedelta(days=today.weekday())


def select_week(week: str | None, this_week: pd.Timestamp, with_data: list[pd.Timestamp]) -> tuple[pd.Timestamp, dict]:
    """The selected week and the fields every page response carries about weeks.

    Raises 422 for a malformed date and 404 for a week that is neither current nor has data.
    """
    weeks = sorted({this_week, *with_data}, reverse=True)
    try:
        selected = pd.Timestamp(week).normalize() if week else this_week
    except ValueError:
        raise HTTPException(status_code=422, detail="week must be YYYY-MM-DD.") from None
    if selected not in weeks:
        raise HTTPException(status_code=404, detail="No data for that week.")
    return selected, {
        "weeks": [{"value": f"{w:%Y-%m-%d}", "label": week_label(w)} for w in weeks],
        "week": f"{selected:%Y-%m-%d}",
        "currentWeek": f"{this_week:%Y-%m-%d}",
        "hasData": selected in with_data,
        # Where to jump when the selected week is still empty.
        "latestWeekWithData": f"{with_data[0]:%Y-%m-%d}" if with_data else None,
    }


def num(value) -> float | None:
    """A JSON-safe number: None for missing or NaN values, rounded to 2 decimals."""
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(number) else round(number, 2)
