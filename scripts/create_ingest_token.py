"""Create (or revoke) the personal token the iOS Shortcut uses to send Apple Health data.

    python scripts/create_ingest_token.py --username jfcoronado --label iPhone
    python scripts/create_ingest_token.py --username jfcoronado --revoke

--quiet prints only the token, e.g. to turn it into a QR code for the phone (from your computer):

    ssh fitness "cd /srv/fitness-dashboard && docker compose exec -T api \\
      python scripts/create_ingest_token.py --username jfcoronado --label iPhone --quiet" \\
      | qrencode -t ansiutf8

Creating a token revokes the user's previous one, so this is also how you rotate it.
The token is printed once; only its hash is stored.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.accounts import configured_users  # noqa: E402
from src.api_tokens import create_api_token, revoke_api_tokens  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Create or revoke an Apple Health ingest token.")
    parser.add_argument("--username", required=True, help="Dashboard user the data belongs to.")
    parser.add_argument("--label", help="Where the token is used, e.g. iPhone.")
    parser.add_argument("--revoke", action="store_true", help="Revoke the user's tokens instead of creating one.")
    parser.add_argument("--quiet", action="store_true", help="Print only the token.")
    args = parser.parse_args()

    if args.username not in configured_users():
        parser.error(f"'{args.username}' is not in DASHBOARD_USERS.")
    if args.revoke:
        print(f"Revoked {revoke_api_tokens(args.username)} token(s) for {args.username}.")
        return
    token = create_api_token(args.username, label=args.label)
    if args.quiet:
        print(token)
        return
    print(f"Ingest token for {args.username} (any previous one is now revoked):\n")
    print(token)
    print("\nCopy it now: it will not be shown again. Send it as the header  Authorization: Bearer <token>")


if __name__ == "__main__":
    main()
