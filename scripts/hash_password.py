from __future__ import annotations

import argparse
import getpass
from pathlib import Path
import sys


sys.path.append(str(Path(__file__).resolve().parents[1]))

from src.accounts import hash_password  # noqa: E402


BASE_DIR = Path(__file__).resolve().parents[1]
DEFAULT_ENV_PATH = BASE_DIR / ".env"
AUTH_KEY = "DASHBOARD_USERS"


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate a dashboard password hash.")
    parser.add_argument("--username", help="Optional username to print as username:hash.")
    parser.add_argument("--password", help="Password to hash. Omit to enter it securely.")
    parser.add_argument("--save", action="store_true", help="Add or update this user in .env.")
    parser.add_argument("--env-file", default=str(DEFAULT_ENV_PATH), help="Env file to update when using --save.")
    args = parser.parse_args()

    if args.save and not args.username:
        parser.error("--save requires --username")

    password = args.password or getpass.getpass("Password: ")
    password_hash = hash_password(password)
    entry = f"{args.username}:{password_hash}" if args.username else password_hash

    if args.save:
        env_path = Path(args.env_file)
        users = _read_dashboard_users(env_path)
        users[args.username] = password_hash
        _write_dashboard_users(env_path, users)
        print(f"Saved user '{args.username}' to {env_path}")
        return

    if args.username:
        print(entry)
    else:
        print(entry)


def _read_dashboard_users(env_path: Path) -> dict[str, str]:
    users: dict[str, str] = {}
    if not env_path.exists():
        return users
    for line in env_path.read_text().splitlines():
        if not line.startswith(f"{AUTH_KEY}="):
            continue
        raw = line.split("=", 1)[1].strip().strip("'\"")
        for value in raw.replace("\\n", ",").split(","):
            entry = value.strip()
            if not entry or ":" not in entry:
                continue
            username, password_hash = entry.split(":", 1)
            if username.strip() and password_hash.strip():
                users[username.strip()] = password_hash.strip()
        break
    return users


def _write_dashboard_users(env_path: Path, users: dict[str, str]) -> None:
    env_path.parent.mkdir(parents=True, exist_ok=True)
    new_value = ",".join(f"{username}:{password_hash}" for username, password_hash in users.items())
    new_line = f"{AUTH_KEY}='{new_value}'"
    if not env_path.exists():
        env_path.write_text(f"{new_line}\n")
        return

    lines = env_path.read_text().splitlines()
    for index, line in enumerate(lines):
        if line.startswith(f"{AUTH_KEY}="):
            lines[index] = new_line
            env_path.write_text("\n".join(lines) + "\n")
            return
    lines.append(new_line)
    env_path.write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
