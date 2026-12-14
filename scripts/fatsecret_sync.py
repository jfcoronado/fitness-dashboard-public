from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.fatsecret import sync_date, sync_range


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Sync one day of FatSecret nutrition.")
    parser.add_argument("date", nargs="?", help="YYYY-MM-DD")
    parser.add_argument("--start-date", help="YYYY-MM-DD")
    parser.add_argument("--end-date", help="YYYY-MM-DD")
    args = parser.parse_args()

    if args.start_date or args.end_date:
        if not args.start_date or not args.end_date:
            parser.error("--start-date and --end-date must be used together.")
        rows = sync_range(args.start_date, args.end_date)
    elif args.date:
        rows = sync_date(args.date)
    else:
        parser.error("Provide a date or --start-date/--end-date.")

    print(f"Synced {rows} nutrition row.")
