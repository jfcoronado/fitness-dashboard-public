"""Recovery page data: the week's averages (sleep, recovery, HRV, resting heart rate, steps, and
once the ring sends them VO2 max, sleep stages, efficiency and night temperature) compared with
the week before, the daily history up to the end of that week, and a warning when the night
skin temperature runs well above the usual."""
from __future__ import annotations

import pandas as pd
from fastapi import APIRouter, Depends, Query

from api.deps import current_user
from api.history import CardSpec, SeriesSpec, cards, has_values, series, week_mean
from api.weeks import current_week_start, select_week
from src.database import read_table
from src.weeks import filter_through_week, filter_week, week_options

router = APIRouter(prefix="/api", tags=["recovery"])

# Every card is the average of the week's daily values.
METRICS: list[CardSpec] = [
    ("sleep_score", "Sleep score", "", 0, "up"),
    ("sleep_duration_hours", "Sleep", "h", 1, "up"),
    ("recovery_score", "Recovery", "", 0, "up"),
    ("hrv_ms", "HRV", "ms", 0, "up"),
    ("resting_heart_rate", "Resting HR", "bpm", 0, "down"),
    ("steps", "Steps", "", 0, "up"),
]
# Cards shown only once some day has a value (older rows and Garmin imports lack them).
OPTIONAL_METRICS: list[CardSpec] = [
    ("vo2_max", "VO2 max", "", 0, "up"),
    ("deep_sleep_hours", "Deep sleep", "h", 1, "up"),
    ("rem_sleep_hours", "REM sleep", "h", 1, "up"),
    ("sleep_efficiency", "Sleep efficiency", "%", 0, "up"),
    ("temp_deviation_c", "Night temp vs usual", "°C", 1, None),
]

# The first ALWAYS_SHOWN are always charted, the rest only once a source records them.
SERIES: list[SeriesSpec] = [
    ("sleep_score", "Sleep score", "", 0),
    ("sleep_duration_hours", "Sleep duration", "h", 1),
    ("recovery_score", "Recovery score", "", 0),
    ("hrv_ms", "HRV", "ms", 0),
    ("resting_heart_rate", "Resting heart rate", "bpm", 0),
    ("steps", "Daily steps", "", 0),
    ("activity_minutes", "Activity minutes", "min", 0),
    ("stress_score", "Stress", "", 0),
    ("vo2_max", "VO2 max", "", 0),
    ("deep_sleep_hours", "Deep sleep", "h", 1),
    ("rem_sleep_hours", "REM sleep", "h", 1),
    ("sleep_efficiency", "Sleep efficiency", "%", 0),
    ("temp_deviation_c", "Night temperature vs usual", "°C", 1),
]

# A night this much warmer than the usual is worth a warning (illness, heavy training, alcohol).
FEVER_WARNING_C = 0.5
# The usual: the median night skin temperature of the 30 days before, once there are 7 nights.
BASELINE_DAYS = 30
BASELINE_MIN_NIGHTS = 7


def with_temperature_deviation(rows: pd.DataFrame) -> pd.DataFrame:
    """Fill temp_deviation_c where the ring did not send it: that night's skin temperature
    minus the median of the BASELINE_DAYS before it."""
    if rows.empty or "skin_temp_c" not in rows.columns:
        return rows
    rows = rows.sort_values("date").copy()
    if "temp_deviation_c" not in rows.columns:
        rows["temp_deviation_c"] = float("nan")
    temps = rows.dropna(subset=["date", "skin_temp_c"]).set_index("date")["skin_temp_c"].astype(float)
    baseline = temps.rolling(f"{BASELINE_DAYS}D", closed="left", min_periods=BASELINE_MIN_NIGHTS).median()
    computed = rows["date"].map(temps - baseline)
    rows["temp_deviation_c"] = rows["temp_deviation_c"].astype(float).fillna(computed)
    return rows


def temperature_warning(week_rows: pd.DataFrame) -> dict | None:
    """The week's warmest night when it is FEVER_WARNING_C or more above the usual."""
    if not has_values(week_rows, "temp_deviation_c"):
        return None
    warm = week_rows.dropna(subset=["temp_deviation_c"])
    warm = warm[warm["temp_deviation_c"] >= FEVER_WARNING_C]
    if warm.empty:
        return None
    night = warm.loc[warm["temp_deviation_c"].idxmax()]
    return {"date": f"{night['date']:%Y-%m-%d}", "value": round(float(night["temp_deviation_c"]), 1)}
ALWAYS_SHOWN = 6


def _week_values(all_rows: pd.DataFrame, week: pd.Timestamp, specs: list[CardSpec]) -> dict[str, float | None]:
    rows = filter_week(all_rows, "date", week)
    return {key: week_mean(rows, key) for key, *_ in specs}


@router.get("/recovery")
def recovery(
    week: str | None = Query(default=None, description="Week start (a Monday), YYYY-MM-DD"),
    username: str = Depends(current_user),
) -> dict:
    all_rows = with_temperature_deviation(read_table("ultrahuman_daily", username))
    selected, week_fields = select_week(week, current_week_start(), week_options((all_rows, "date")))
    history = filter_through_week(all_rows, "date", selected)
    specs = METRICS + [spec for spec in OPTIONAL_METRICS if has_values(all_rows, spec[0])]
    sources = (
        all_rows["source"].fillna("unknown").value_counts().to_dict() if not all_rows.empty and "source" in all_rows.columns else {}
    )
    return {
        **week_fields,
        "metrics": cards(specs, _week_values(all_rows, selected, specs), _week_values(all_rows, selected - pd.Timedelta(weeks=1), specs)),
        "temperatureWarning": temperature_warning(filter_week(all_rows, "date", selected)),
        **series(history, all_rows, SERIES, ALWAYS_SHOWN),
        # Days recorded per source (Ultrahuman, Garmin import), for a short note under the charts.
        "sources": [{"name": name, "days": int(days)} for name, days in sources.items()],
    }
