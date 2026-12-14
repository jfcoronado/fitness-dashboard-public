"""Read what the Health Auto Export iOS app (REST API automation, JSON) sends and turn it into
the same samples as the Shortcut, so both end up in body_metrics (source `apple_health`).

The app posts (export format "Version 2"; Version 1 has the same metrics shape):

    {"data": {
        "metrics": [
            {"name": "weight_body_mass", "units": "lb",
             "data": [{"date": "2026-12-05 07:31:00 -0600", "qty": 151.2, "source": "Cubitt"}]},
            ...
        ],
        "workouts": [...]
    }}

Dates are `yyyy-MM-dd HH:mm:ss Z`; with "Summarize Data" on, each entry is one time group
(e.g. one day, dated at midnight). Only the body-composition metrics the dashboard stores are
kept; every other metric and the workouts are listed back as ignored, never stored, so turning
on extra metrics in the app cannot duplicate what Strava, Hevy or Ultrahuman already send.
"""
from __future__ import annotations

from collections import Counter

from src import apple_health_ingest
from src.apple_health_ingest import IngestError, ParseResult
from src.utils import clean_column_name

# Health Auto Export metric name -> type understood by apple_health_ingest (its METRIC_ALIASES).
METRICS = {
    "weight_body_mass": "weight",
    "body_fat_percentage": "body_fat",
    "body_mass_index": "bmi",
    "lean_body_mass": "lean_body_mass",
    "basal_energy_burned": "basal_energy",
}
KJ_PER_KCAL = 4.184
# Far more than the Shortcut's limit: with "Summarize Data" off the Watch writes resting energy every few minutes, and the 20 MB body cap still bounds the request.
MAX_SAMPLES = 100_000


def parse_payload(payload: object) -> tuple[ParseResult, int]:
    """Samples to store, plus how many workouts were received (and ignored)."""
    if not isinstance(payload, dict):
        raise IngestError("Expected a JSON object.")
    data = payload.get("data", payload)
    if not isinstance(data, dict):
        raise IngestError('"data" must be an object.')
    metrics = data.get("metrics", [])
    workouts = data.get("workouts", [])
    metrics = [] if metrics is None else metrics
    workouts = [] if workouts is None else workouts
    if not isinstance(metrics, list) or not isinstance(workouts, list):
        raise IngestError('"metrics" and "workouts" must be lists.')

    result = ParseResult()
    raw: list[dict] = []
    skipped: Counter[str] = Counter()
    for metric in metrics:
        if not isinstance(metric, dict):
            result.ignored.append({"type": "", "reason": "metric is not an object"})
            continue
        name = str(metric.get("name") or "")[:64]
        kind = METRICS.get(clean_column_name(name))
        entries = metric.get("data", [])
        entries = [] if entries is None else entries
        if not isinstance(entries, list):
            result.ignored.append({"type": name, "reason": '"data" must be a list'})
            continue
        if not kind:
            skipped[name] += len(entries)
            continue
        units = str(metric.get("units") or "")
        for entry in entries:
            if not isinstance(entry, dict):
                raw.append({"_invalid": entry, "type": name})
                continue
            value, unit = entry.get("qty"), units
            if kind == "basal_energy" and clean_column_name(unit) == "kj":
                number = apple_health_ingest._number(value)
                value, unit = (number / KJ_PER_KCAL if number is not None else value), "kcal"
            raw.append({"type": kind, "value": value, "date": entry.get("date"), "unit": unit, "_name": name})
    if len(raw) > MAX_SAMPLES:
        raise IngestError(f"Too many samples ({len(raw)}); send at most {MAX_SAMPLES} per request.")

    for item in raw:
        sample, reason = (None, "entry is not an object") if "_invalid" in item else apple_health_ingest._parse_sample(item)
        if sample:
            result.samples.append(sample)
        else:
            result.ignored.append({"type": item.get("_name") or item.get("type", ""), "reason": reason})
    for name, count in sorted(skipped.items()):
        result.ignored.append({"type": name, "reason": f"not stored by the dashboard ({count} entries)"})
    return result, len(workouts)
