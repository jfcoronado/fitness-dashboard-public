from __future__ import annotations

import pandas as pd

from src.config import local_timezone
from src.metrics import weekly_average_weight
from src.strava import RIDE_TYPES


LONG_RIDE_MINUTES = 90

# Every figure is anchored to a calendar week (the selected one, or the current one) rather
# than to the newest row in the data, so a stale source reads "no data" instead of passing
# off an old week as "this week".


def build_recommendation(
    body: pd.DataFrame,
    recovery: pd.DataFrame,
    nutrition: pd.DataFrame,
    activities: pd.DataFrame,
    planned_rides: pd.DataFrame | None = None,
    week_start: pd.Timestamp | None = None,
) -> str:
    tips = recommendations(body, recovery, nutrition, activities, planned_rides, week_start)
    return "Recommendation: " + " ".join(tips)


def recommendations(
    body: pd.DataFrame,
    recovery: pd.DataFrame,
    nutrition: pd.DataFrame,
    activities: pd.DataFrame,
    planned_rides: pd.DataFrame | None = None,
    week_start: pd.Timestamp | None = None,
) -> list[str]:
    """Each recommendation is a lowercase sentence fragment ending with a period."""
    week_start = _week_start(week_start)
    week_end = _week_end(week_start)
    rolling_end = _rolling_end(week_end)
    recommendations: list[str] = []
    weights = _weekly_weights(body, week_start, weeks=4)
    protein_avg = _mean_between(nutrition, "protein_g", week_start, week_end)
    sleep_avg = _mean_between(recovery, "sleep_duration_hours", rolling_end - pd.Timedelta(days=7), rolling_end)

    if weights.iloc[[0, 3]].notna().all():
        last_three_change = weights.iloc[3] - weights.iloc[0]
        if last_three_change > -0.5 and _calorie_adherence_good(nutrition, rolling_end):
            recommendations.append("reduce intake by 100 kcal per day and review the weekly weight average.")

    if weights.iloc[1:].notna().all():
        weekly_loss_1 = weights.iloc[2] - weights.iloc[3]
        weekly_loss_2 = weights.iloc[1] - weights.iloc[2]
        if weekly_loss_1 > 1.5 and weekly_loss_2 > 1.5:
            recommendations.append("increase intake by 100-150 kcal or reduce intensity to protect recovery.")

    if _hrv_down_rhr_up(recovery, rolling_end):
        recommendations.append("reduce intensity for 1-2 days because HRV is down and resting HR is up.")

    if protein_avg is not None and protein_avg < 160:
        recommendations.append("prioritize protein until you are closer to 180 g per day.")

    if _has_long_ride_tomorrow(planned_rides):
        recommendations.append("increase carbs the night before the long ride.")

    if sleep_avg is not None and sleep_avg < 7:
        recommendations.append("prioritize sleep before reducing calories further.")

    if not recommendations:
        recommendations.append("keep current calories, protein, and training load.")

    return recommendations


def weekly_summary(
    body: pd.DataFrame,
    recovery: pd.DataFrame,
    nutrition: pd.DataFrame,
    activities: pd.DataFrame,
    planned_rides: pd.DataFrame | None = None,
    week_start: pd.Timestamp | None = None,
) -> dict:
    """The coach summary as parts: {"label", "facts": [sentence], "recommendations": [sentence]}.

    Facts without data are left out rather than written as "no data".
    """
    week_start = _week_start(week_start)
    week_end = _week_end(week_start)
    weights = _weekly_weights(body, week_start, weeks=2)
    weight_delta = weights.iloc[1] - weights.iloc[0] if weights.notna().all() else None
    protein_avg = _mean_between(nutrition, "protein_g", week_start, week_end)
    hrv_delta = _recent_pct_change(recovery, "hrv_ms", _rolling_end(week_end))
    km_week = _sum_between(_rides(activities), "distance_km", week_start, week_end, "start_date")

    facts = []
    if weight_delta is not None:
        facts.append(f"Your weekly average weight changed {_format_delta(weight_delta, 'lb')}.")
    if protein_avg is not None:
        facts.append(f"You averaged {protein_avg:.0f} g of protein a day.")
    if hrv_delta is not None:
        facts.append(f"Your HRV changed {hrv_delta:+.1f}%.")
    if km_week is not None:
        facts.append(f"You rode {km_week:.1f} km.")
    tips = recommendations(body, recovery, nutrition, activities, planned_rides, week_start)
    return {
        "label": "This week" if week_start == _week_start(None) else f"The week of {week_start:%b %d}",
        "facts": facts,
        "recommendations": [tip[0].upper() + tip[1:] for tip in tips],
    }


def weekly_summary_text(
    body: pd.DataFrame,
    recovery: pd.DataFrame,
    nutrition: pd.DataFrame,
    activities: pd.DataFrame,
    planned_rides: pd.DataFrame | None = None,
    week_start: pd.Timestamp | None = None,
) -> str:
    summary = weekly_summary(body, recovery, nutrition, activities, planned_rides, week_start)
    facts = " ".join(summary["facts"]) if summary["facts"] else "Not enough data yet to compare."
    return f"{summary['label']}: {facts} Recommendation: " + " ".join(r[0].lower() + r[1:] for r in summary["recommendations"])


def _today() -> pd.Timestamp:
    return pd.Timestamp.now(tz=local_timezone()).tz_localize(None).normalize()


def _week_start(week_start: pd.Timestamp | None) -> pd.Timestamp:
    day = _today() if week_start is None else pd.Timestamp(week_start)
    return day.to_period("W").start_time


def _week_end(week_start: pd.Timestamp) -> pd.Timestamp:
    return week_start + pd.Timedelta(days=7) - pd.Timedelta(seconds=1)


def _rolling_end(week_end: pd.Timestamp) -> pd.Timestamp:
    """End of the 7-day rolling windows: the week's end, or today for the current week."""
    return min(week_end, _today() + pd.Timedelta(days=1) - pd.Timedelta(seconds=1))


def _between(df: pd.DataFrame, column: str, start: pd.Timestamp, end: pd.Timestamp, date_col: str = "date") -> pd.Series:
    if df.empty or column not in df.columns or date_col not in df.columns:
        return pd.Series(dtype=float)
    dates = _naive_datetime(df[date_col])
    return pd.to_numeric(df.loc[dates.between(start, end), column], errors="coerce").dropna()


def _mean_between(df: pd.DataFrame, column: str, start: pd.Timestamp, end: pd.Timestamp, date_col: str = "date") -> float | None:
    values = _between(df, column, start, end, date_col)
    return float(values.mean()) if not values.empty else None


def _sum_between(df: pd.DataFrame, column: str, start: pd.Timestamp, end: pd.Timestamp, date_col: str = "date") -> float | None:
    values = _between(df, column, start, end, date_col)
    return float(values.sum()) if not values.empty else None


def _weekly_weights(body: pd.DataFrame, week_start: pd.Timestamp, weeks: int) -> pd.Series:
    """Average weight for each of the `weeks` consecutive weeks ending with week_start (NaN where none)."""
    index = pd.DatetimeIndex([week_start - pd.Timedelta(weeks=offset) for offset in range(weeks - 1, -1, -1)])
    weekly = weekly_average_weight(body)
    if weekly.empty:
        return pd.Series(float("nan"), index=index)
    return weekly.set_index("week")["weight_lb"].reindex(index)


def _calorie_adherence_good(nutrition: pd.DataFrame, end: pd.Timestamp) -> bool:
    recent = _between(nutrition, "calories_consumed", end - pd.Timedelta(days=14), end)
    if recent.empty:
        return False
    return recent.between(1900, 2400).mean() >= 0.7


def _hrv_down_rhr_up(recovery: pd.DataFrame, end: pd.Timestamp) -> bool:
    hrv = _recent_pct_change(recovery, "hrv_ms", end)
    rhr = _recent_abs_change(recovery, "resting_heart_rate", end)
    return hrv is not None and rhr is not None and hrv < -10 and rhr > 5


def _has_long_ride_tomorrow(planned_rides: pd.DataFrame | None) -> bool:
    # Strava only has finished activities, so this reads rides planned on the Cycling page.
    if planned_rides is None or planned_rides.empty or not {"date", "duration_min"} <= set(planned_rides.columns):
        return False
    tomorrow = _today() + pd.Timedelta(days=1)
    ride_dates = _naive_datetime(planned_rides["date"]).dt.normalize()
    return bool(((ride_dates == tomorrow) & (planned_rides["duration_min"] > LONG_RIDE_MINUTES)).any())


def _rides(activities: pd.DataFrame) -> pd.DataFrame:
    if activities.empty or "type" not in activities.columns:
        return activities.iloc[0:0]
    return activities[activities["type"].isin(RIDE_TYPES)]


def _recent_and_previous(df: pd.DataFrame, column: str, end: pd.Timestamp) -> tuple[float | None, float | None]:
    """Means over the 7 days ending at `end` and the 7 days before that, by date rather than by row."""
    recent_start = end - pd.Timedelta(days=7)
    recent = _mean_between(df, column, recent_start + pd.Timedelta(seconds=1), end)
    previous = _mean_between(df, column, recent_start - pd.Timedelta(days=7) + pd.Timedelta(seconds=1), recent_start)
    return recent, previous


def _recent_pct_change(df: pd.DataFrame, column: str, end: pd.Timestamp) -> float | None:
    recent, previous = _recent_and_previous(df, column, end)
    if recent is None or previous is None or previous == 0:
        return None
    return (recent - previous) / previous * 100


def _recent_abs_change(df: pd.DataFrame, column: str, end: pd.Timestamp) -> float | None:
    recent, previous = _recent_and_previous(df, column, end)
    if recent is None or previous is None:
        return None
    return recent - previous


def _naive_datetime(values: pd.Series) -> pd.Series:
    return pd.to_datetime(values, errors="coerce", utc=True).dt.tz_convert(None)


def _format_delta(value: float | None, unit: str) -> str:
    if value is None:
        return "no data"
    if abs(value) < 0.05:
        return f"0.0 {unit}"  # avoid "-0.0"
    return f"{value:+.1f} {unit}"
