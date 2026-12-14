"""Sync Strava, FatSecret, Hevy and Ultrahuman for every dashboard user (step 5).

The server runs it on a schedule (deploy/systemd/fitness-sync.timer) inside the api container:

    docker compose exec -T api python scripts/sync_all.py

Each run is recorded in sync_runs, so Settings shows when every service last synced and why
it failed. Services a user has not connected are skipped. Exits 1 if any sync failed.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.accounts import configured_users  # noqa: E402
from src.syncs import sync_everyone  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync every connected service for every user.")
    parser.add_argument("--username", action="append", help="Only this user (repeatable).")
    args = parser.parse_args()

    usernames = args.username or sorted(configured_users())
    unknown = [name for name in usernames if name not in configured_users()]
    if unknown:
        parser.error(f"Not in DASHBOARD_USERS: {', '.join(unknown)}")

    failed = False
    for result in sync_everyone(usernames):
        line = f"{result['username']} {result['service']}: {result['status']}"
        if result["status"] == "ok":
            line += f" ({result['rows']} rows)"
        elif result["status"] == "error":
            failed = True
            line += f" - {result['error']}"
        print(line, flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
