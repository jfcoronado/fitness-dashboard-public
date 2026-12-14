from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.strava import authorization_url, exchange_code_for_token, save_env_value


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Authorize Strava and store a refresh token.")
    parser.add_argument("--code", help="Authorization code from the Strava redirect URL.")
    parser.add_argument("--save", action="store_true", help="Save STRAVA_REFRESH_TOKEN to .env.")
    args = parser.parse_args()

    if not args.code:
        print(f"Open this URL, approve access, then rerun this script with --code:\n{authorization_url()}")
        raise SystemExit(0)

    token = exchange_code_for_token(args.code)
    refresh_token = token["refresh_token"]
    if args.save:
        save_env_value("STRAVA_REFRESH_TOKEN", refresh_token)
        print("Saved STRAVA_REFRESH_TOKEN to .env.")
    else:
        print(f"STRAVA_REFRESH_TOKEN={refresh_token}")
