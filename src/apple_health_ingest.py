"""Turn Apple Health samples sent by the iOS Shortcut into daily body_metrics rows.

Two payload shapes are accepted (both may be mixed in one request):

1. A list of samples:
   {"samples": [{"type": "weight", "value": 68.4, "unit": "kg", "date": "2026-11-25T07:31:00-06:00"}]}

2. Per metric, values and dates as lists or as newline-separated text. This is what an iOS
   Shortcut produces when a list variable is put into a text field:
   {"weight": {"values": "68.4\\n68.1", "dates": "2026-11-25T07:31:00-06:00\\n...", "unit": "kg"}}

Each day keeps its latest measurement (local date of the sample). Resting energy arrives
either as one daily value (scales) or as many small samples (Apple Watch); see _daily_bmr.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import pandas as pd

from src.database import upsert_dataframe
from src.utils import clean_column_name

KG_TO_LB = 2.2046226218
SOURCE = "apple_health"
MAX_SAMPLES = 5000

# Accepted names (after clean_column_name) for each body_metrics column. HealthKit
# identifiers are included so a Shortcut can send whatever name it has at hand.
METRIC_ALIASES = {
    "weight_lb": {"weight", "weight_body_mass", "body_mass", "bodymass", "peso", "hkquantitytypeidentifierbodymass"},
    "body_fat_pct": {"body_fat", "body_fat_percentage", "bodyfatpercentage", "grasa_corporal", "hkquantitytypeidentifierbodyfatpercentage"},
    "bmi": {"bmi", "body_mass_index", "bodymassindex", "imc", "hkquantitytypeidentifierbodymassindex"},
    "lean_body_mass_lb": {"lean_body_mass", "leanbodymass", "lean_mass", "masa_magra", "hkquantitytypeidentifierleanbodymass"},
    "basal_metabolic_rate": {
        "basal_energy", "basal_energy_burned", "resting_energy", "basal_metabolic_rate", "bmr",
        "energia_en_reposo", "hkquantitytypeidentifierbasalenergyburned",
    },
}
_COLUMN_FOR_NAME = {alias: column for column, aliases in METRIC_ALIASES.items() for alias in aliases}
MASS_COLUMNS = {"weight_lb", "lean_body_mass_lb"}
_KG_UNITS = {"kg", "kgs", "kilogram", "kilograms", "kilogramo", "kilogramos"}
_LB_UNITS = {"lb", "lbs", "pound", "pounds", "libra", "libras"}
# A single resting-energy sample at least this large is a whole-day value (e.g. from a scale).
DAILY_BMR_MIN_KCAL = 500


class IngestError(ValueError):
    """The payload as a whole cannot be used (as opposed to individual ignored samples)."""


@dataclass
class Sample:
    column: str
    value: float
    timestamp: pd.Timestamp


@dataclass
class ParseResult:
    samples: list[Sample] = field(default_factory=list)
    ignored: list[dict] = field(default_factory=list)


def parse_payload(payload: object) -> ParseResult:
    if not isinstance(payload, dict):
        raise IngestError("Expected a JSON object.")
    result = ParseResult()
    raw: list[dict] = []
    samples = payload.get("samples")
    if samples is not None:
        if not isinstance(samples, list):
            raise IngestError('"samples" must be a list.')
        raw.extend(s if isinstance(s, dict) else {"_invalid": s} for s in samples)
    for name, block in payload.items():
        if name == "samples":
            continue
        if not isinstance(block, dict):
            result.ignored.append({"type": str(name)[:64], "reason": "expected an object with values and dates"})
            continue
        values, dates = _as_list(block.get("values")), _as_list(block.get("dates"))
        if len(values) != len(dates):
            result.ignored.append({"type": str(name)[:64], "reason": f"{len(values)} values but {len(dates)} dates"})
            continue
        raw.extend({"type": name, "value": v, "date": d, "unit": block.get("unit")} for v, d in zip(values, dates))
    if len(raw) > MAX_SAMPLES:
        raise IngestError(f"Too many samples ({len(raw)}); send at most {MAX_SAMPLES} per request.")
    for item in raw:
        sample, reason = _parse_sample(item)
        if sample:
            result.samples.append(sample)
        else:
            result.ignored.append({"type": str(item.get("type", ""))[:64], "reason": reason})
    return result


def daily_rows(samples: list[Sample]) -> pd.DataFrame:
    """One row per local date with the latest value of each metric that day."""
    if not samples:
        return pd.DataFrame()
    frame = pd.DataFrame(
        {
            "column": [s.column for s in samples],
            "value": [s.value for s in samples],
            # Local calendar date of the measurement (the sample's own UTC offset).
            "date": [s.timestamp.date().isoformat() for s in samples],
            "order": [s.timestamp.tz_convert("UTC") if s.timestamp.tzinfo else s.timestamp for s in samples],
        }
    )
    frame["order"] = pd.to_datetime(frame["order"], utc=True)
    rows: dict[str, dict] = {}
    for (date, column), group in frame.groupby(["date", "column"]):
        group = group.sort_values("order")
        value = _daily_bmr(group["value"]) if column == "basal_metabolic_rate" else float(group["value"].iloc[-1])
        rows.setdefault(date, {"date": date})[column] = round(value, 2)
    out = pd.DataFrame(sorted(rows.values(), key=lambda r: r["date"]))
    out["source"] = SOURCE
    return out


def save(username: str, rows: pd.DataFrame) -> int:
    if rows.empty:
        return 0
    rows = rows.copy()
    rows.insert(0, "username", username)
    # NULL never overwrites: a metric missing from this upload keeps its stored value.
    return upsert_dataframe(rows, "body_metrics", ["date", "source"])


def _parse_sample(item: dict) -> tuple[Sample | None, str]:
    if "_invalid" in item:
        return None, "sample is not an object"
    column = _COLUMN_FOR_NAME.get(clean_column_name(item.get("type") or ""))
    if not column:
        return None, "unknown type"
    value = _number(item.get("value"))
    if value is None:
        return None, "value is not a number"
    timestamp = _parse_date(item.get("date"))
    if timestamp is None:
        return None, "date is missing or not ISO 8601"
    unit = clean_column_name(item.get("unit") or "")
    if column in MASS_COLUMNS:
        if unit in _KG_UNITS:
            value *= KG_TO_LB
        elif unit not in _LB_UNITS:
            # Health stores mass in the phone's preferred unit; guessing would silently corrupt data.
            return None, "unit must be kg or lb"
    elif column == "body_fat_pct" and value <= 1:
        value *= 100  # HealthKit stores percentages as fractions (0.185 = 18.5 %)
    if value <= 0:
        return None, "value must be positive"
    return Sample(column, value, timestamp), ""


def _parse_date(value) -> pd.Timestamp | None:
    text = str(value or "").strip()
    if not text:
        return None
    timestamp = pd.to_datetime(text, errors="coerce")
    if pd.isna(timestamp):
        # A Shortcut date left in its default format: "Nov 25, 2026 at 7:05 AM" (iOS puts a
        # narrow no-break space before AM/PM). It has no offset, so it is read as local time.
        text = re.sub(r"[  ]", " ", text).replace(" at ", " ")
        timestamp = pd.to_datetime(text, errors="coerce")
    return None if pd.isna(timestamp) else timestamp


def _daily_bmr(values: pd.Series) -> float:
    # A scale writes one whole-day value; an Apple Watch writes many small chunks that add up.
    whole_day = values[values >= DAILY_BMR_MIN_KCAL]
    return float(whole_day.iloc[-1]) if not whole_day.empty else float(values.sum())


def _as_list(value) -> list:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [line for line in str(value).splitlines() if line.strip()]


_THOUSANDS = re.compile(r"^\d{1,3}(,\d{3})+(\.\d+)?$")


def _number(value) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value or "").strip().replace(" ", "").replace(" ", "")
    text = re.sub(r"[^\d.,\-]", "", text)  # drop units a Shortcut may append ("68.4 kg")
    if _THOUSANDS.match(text):
        text = text.replace(",", "")  # 1,700 -> 1700
    elif text.count(",") == 1 and "." not in text:
        text = text.replace(",", ".")  # 68,4 -> 68.4 (decimal comma)
    try:
        return float(text)
    except ValueError:
        return None
