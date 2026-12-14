from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.ultrahuman import sync


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Sync Ultrahuman daily metrics.")
    parser.add_argument("--start-date")
    parser.add_argument("--end-date")
    parser.add_argument("--days", type=int, default=7)
    args = parser.parse_args()
    rows = sync(args.start_date, args.end_date, args.days)
    print(f"Synced {rows} Ultrahuman rows.")
