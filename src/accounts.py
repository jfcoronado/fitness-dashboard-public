"""Users, passwords, sessions and sign-in lockout, independent of any web framework.

Used by the FastAPI app (api/) and the scripts. Sessions live in the user_sessions table and
travel in the HttpOnly `dashboard_auth` cookie.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Iterator

from src.config import env


AUTH_USERS_ENV = "DASHBOARD_USERS"
AUTH_COOKIE_NAME = "dashboard_auth"
HASH_ALGORITHM = "pbkdf2_sha256"
DEFAULT_ITERATIONS = 260_000
DEFAULT_DATA_USERNAME = "jfcoronado"
DEFAULT_SESSION_DAYS = 14
MAX_FAILED_LOGINS = 5
LOGIN_LOCKOUT_MINUTES = 15

# The signed-in user for the current API request (see as_user); None outside a request.
_request_user: ContextVar[str | None] = ContextVar("request_user", default=None)


@dataclass(frozen=True)
class DashboardUser:
    username: str
    password_hash: str


@dataclass(frozen=True)
class SignInResult:
    username: str | None = None  # set on success
    locked_minutes: int = 0  # > 0 when the username is locked out


def hash_password(password: str, iterations: int = DEFAULT_ITERATIONS) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), iterations)
    return f"{HASH_ALGORITHM}${iterations}${salt}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algorithm, iterations_raw, salt, expected = stored_hash.split("$", 3)
        iterations = int(iterations_raw)
    except ValueError:
        return False
    if algorithm != HASH_ALGORITHM:
        return False
    actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), iterations)
    return hmac.compare_digest(actual.hex(), expected)


@lru_cache(maxsize=1)
def _dummy_password_hash() -> str:
    return hash_password(secrets.token_urlsafe(16))


def configured_users() -> dict[str, DashboardUser]:
    raw = env(AUTH_USERS_ENV, "") or ""
    entries = raw.replace("\n", ",").split(",")
    users: dict[str, DashboardUser] = {}
    for entry in entries:
        value = entry.strip()
        if not value or ":" not in value:
            continue
        username, password_hash = value.split(":", 1)
        username = username.strip()
        password_hash = password_hash.strip()
        if username and password_hash:
            users[username] = DashboardUser(username=username, password_hash=password_hash)
    return users


def session_days() -> int:
    try:
        return max(1, int(env("AUTH_SESSION_DAYS", str(DEFAULT_SESSION_DAYS)) or DEFAULT_SESSION_DAYS))
    except ValueError:
        return DEFAULT_SESSION_DAYS


def sign_in(username: str, password: str) -> SignInResult:
    """Check a sign-in attempt, applying the lockout (5 failures in 15 minutes per username)."""
    username = username.strip()
    locked = login_lockout_minutes(username)
    if locked:
        return SignInResult(locked_minutes=locked)
    user = configured_users().get(username)
    # Hash even for an unknown username so response time does not reveal which names exist.
    password_ok = verify_password(password, user.password_hash if user else _dummy_password_hash())
    if not (user and password_ok):
        record_failed_login(username)
        return SignInResult()
    clear_failed_logins(user.username)
    return SignInResult(username=user.username)


def create_user_session(username: str) -> str:
    from src.database import get_connection, init_db

    init_db()
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(days=session_days())
    with get_connection() as conn:
        conn.execute("DELETE FROM user_sessions WHERE expires_at <= ?", (now.isoformat(),))
        conn.execute(
            "INSERT INTO user_sessions (username, token_hash, expires_at) VALUES (?, ?, ?)",
            (username, _token_hash(token), expires_at.isoformat()),
        )
    return token


def username_for_token(token: str | None) -> str | None:
    """The user a session token belongs to, if the session is live and the user still exists."""
    if not token:
        return None
    from src.database import get_connection, init_db

    init_db()
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT username
            FROM user_sessions
            WHERE token_hash = ?
              AND revoked_at IS NULL
              AND expires_at > ?
            """,
            (_token_hash(token), now),
        ).fetchone()
    username = str(row["username"]) if row else None
    return username if username in configured_users() else None


def revoke_session(token: str) -> None:
    from src.database import get_connection, init_db

    init_db()
    with get_connection() as conn:
        conn.execute(
            "UPDATE user_sessions SET revoked_at = ? WHERE token_hash = ?",
            (datetime.now(timezone.utc).isoformat(), _token_hash(token)),
        )


def login_lockout_minutes(username: str) -> int:
    """Minutes until this username may try again, or 0 if it is not locked."""
    from src.database import get_connection, init_db

    init_db()
    now = datetime.now(timezone.utc)
    window_start = now - timedelta(minutes=LOGIN_LOCKOUT_MINUTES)
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT attempted_at
            FROM login_failures
            WHERE username = ? AND attempted_at > ?
            ORDER BY attempted_at
            """,
            (username[:128], window_start.isoformat()),
        ).fetchall()
    if len(rows) < MAX_FAILED_LOGINS:
        return 0
    unlock_at = datetime.fromisoformat(rows[-MAX_FAILED_LOGINS]["attempted_at"]) + timedelta(minutes=LOGIN_LOCKOUT_MINUTES)
    return max(1, int((unlock_at - now).total_seconds() // 60) + 1)


def record_failed_login(username: str) -> None:
    from src.database import get_connection, init_db

    init_db()
    now = datetime.now(timezone.utc)
    with get_connection() as conn:
        # Unknown usernames are recorded too, so a lockout never reveals which names exist.
        conn.execute(
            "INSERT INTO login_failures (username, attempted_at) VALUES (?, ?)",
            (username[:128], now.isoformat()),
        )
        conn.execute(
            "DELETE FROM login_failures WHERE attempted_at <= ?",
            ((now - timedelta(minutes=LOGIN_LOCKOUT_MINUTES)).isoformat(),),
        )


def clear_failed_logins(username: str) -> None:
    from src.database import get_connection, init_db

    init_db()
    with get_connection() as conn:
        conn.execute("DELETE FROM login_failures WHERE username = ?", (username[:128],))


@contextmanager
def as_user(username: str) -> Iterator[None]:
    """Run code (e.g. an API request handler) as `username`, so helpers that call
    active_username() — read_table, the sync modules — act on that user's data."""
    reset = _request_user.set(username)
    try:
        yield
    finally:
        _request_user.reset(reset)


def request_user() -> str | None:
    return _request_user.get()


def active_username() -> str:
    """The user whose data to read or write: the one set by as_user() (an API request, a
    sync), else DEFAULT_DATA_USERNAME (command-line scripts)."""
    return request_user() or env("DEFAULT_DATA_USERNAME", DEFAULT_DATA_USERNAME) or DEFAULT_DATA_USERNAME


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
