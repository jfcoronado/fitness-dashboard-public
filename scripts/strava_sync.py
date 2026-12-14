from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.strava import sync


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Sync recent Strava ride and run activities.")
    parser.add_argument("--per-page", type=int, default=100)
    parser.add_argument("--pages", type=int, default=2)
    args = parser.parse_args()
    rows = sync(args.per_page, args.pages)
    print(f"Synced {rows} Strava activities.")
