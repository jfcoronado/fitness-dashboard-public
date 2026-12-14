from __future__ import annotations

import os
from datetime import datetime, timezone, tzinfo
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

try:
    from dotenv import load_dotenv
except ModuleNotFoundError:
    load_dotenv = None


BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DB_DIR = BASE_DIR / "db"
SCHEMA_PATH = DB_DIR / "schema.sql"

if load_dotenv:
    load_dotenv(BASE_DIR / ".env")
else:
    env_path = BASE_DIR / ".env"
    if env_path.exists():
        for line in env_path.read_text().splitlines():
            if not line or line.strip().startswith("#") or "=" not in line:
                continue
            name, value = line.split("=", 1)
            os.environ.setdefault(name.strip(), value.strip().strip("'\""))


def env(name: str, default: str | None = None) -> str | None:
    return os.getenv(name, default)


def database_path() -> Path:
    database_url = env("DATABASE_URL", "sqlite:///db/fitness.db") or "sqlite:///db/fitness.db"
    if database_url.startswith("sqlite:///"):
        raw_path = database_url.replace("sqlite:///", "", 1)
        path = Path(raw_path)
        return path if path.is_absolute() else BASE_DIR / path
    return DB_DIR / "fitness.db"


def local_timezone() -> tzinfo:
    """Timezone for turning UTC timestamps (e.g. Hevy) into calendar days.

    Set TIMEZONE (an IANA name like America/Mexico_City) when the server's clock is not in
    your timezone, e.g. in Docker, where it is UTC.
    """
    name = (env("TIMEZONE") or "").strip()
    if name:
        try:
            return ZoneInfo(name)
        except ZoneInfoNotFoundError:
            pass
    return datetime.now().astimezone().tzinfo or timezone.utc


TARGET_WEIGHT_LB =float(env("TARGET_WEIGHT_LB", "180") or 180)
STARTING_WEIGHT_LB = float(env("STARTING_WEIGHT_LB", "200") or 200)

# Daily nutrition targets: calories as a (low, high) band, higher on long-ride days.
CALORIE_TARGET = (2150, 2250)
LONG_RIDE_CALORIE_TARGET = (2600, 2800)
PROTEIN_TARGET_G = 180
HEIGHT_CM = float(env("HEIGHT_CM", "179") or 179)
HEVY_API_KEY = env("HEVY_API_KEY")
FATSECRET_SYNC_DAYS = int(env("FATSECRET_SYNC_DAYS", "14") or 14)
