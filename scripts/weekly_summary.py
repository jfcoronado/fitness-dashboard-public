from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.coach import weekly_summary_text
from src.database import read_table


if __name__ == "__main__":
    print(
        weekly_summary_text(
            read_table("body_metrics"),
            read_table("ultrahuman_daily"),
            read_table("nutrition_daily"),
            read_table("strava_activities"),
            read_table("planned_rides"),
        )
    )
