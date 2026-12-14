from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.fatsecret import authorization_url, exchange_verifier, request_token, save_env_value


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Authorize FatSecret and store access tokens.")
    parser.add_argument("--oauth-token", help="Request token from the first authorization step.")
    parser.add_argument("--oauth-token-secret", help="Request token secret from the first authorization step.")
    parser.add_argument("--verifier", help="PIN/verifier shown by FatSecret after approval.")
    parser.add_argument("--save", action="store_true", help="Save FATSECRET_ACCESS_TOKEN values to .env.")
    args = parser.parse_args()

    if not args.verifier:
        token = request_token()
        print("Open this URL, approve access, then rerun this script with:")
        print(
            "python scripts/fatsecret_auth.py "
            f"--oauth-token {token['oauth_token']} "
            f"--oauth-token-secret {token['oauth_token_secret']} "
            "--verifier YOUR_PIN --save"
        )
        print(f"\n{authorization_url(token['oauth_token'])}")
        raise SystemExit(0)

    if not args.oauth_token or not args.oauth_token_secret:
        parser.error("--oauth-token and --oauth-token-secret are required with --verifier.")

    access = exchange_verifier(args.oauth_token, args.oauth_token_secret, args.verifier)
    if args.save:
        save_env_value("FATSECRET_ACCESS_TOKEN", access["oauth_token"])
        save_env_value("FATSECRET_ACCESS_TOKEN_SECRET", access["oauth_token_secret"])
        print("Saved FATSECRET_ACCESS_TOKEN and FATSECRET_ACCESS_TOKEN_SECRET to .env.")
    else:
        print(f"FATSECRET_ACCESS_TOKEN={access['oauth_token']}")
        print(f"FATSECRET_ACCESS_TOKEN_SECRET={access['oauth_token_secret']}")
