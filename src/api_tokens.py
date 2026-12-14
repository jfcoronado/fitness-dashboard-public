"""Personal API tokens for machine clients, such as the iOS Shortcut that posts Apple Health data.

Unlike session cookies these do not expire; they are revoked by creating a new one (or
explicitly). Only a SHA-256 hash is stored; the plain token is shown once at creation.
"""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timezone

from src.accounts import configured_users
from src.database import get_connection, init_db

INGEST_PURPOSE = "ingest"
# A recognisable prefix makes a leaked token easy to spot (e.g. by secret scanners).
TOKEN_PREFIX = "fdi_"


def create_api_token(username: str, purpose: str = INGEST_PURPOSE, label: str | None = None, keep_existing: bool = False) -> str:
    """Create a token for `username` and return it. By default this revokes the user's
    earlier tokens for the same purpose, so creating a token is also how you rotate one."""
    init_db()
    token = TOKEN_PREFIX + secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        if not keep_existing:
            conn.execute(
                "UPDATE api_tokens SET revoked_at = ? WHERE username = ? AND purpose = ? AND revoked_at IS NULL",
                (now, username, purpose),
            )
        conn.execute(
            "INSERT INTO api_tokens (username, purpose, label, token_hash, created_at) VALUES (?, ?, ?, ?, ?)",
            (username, purpose, label, _hash(token), now),
        )
    return token


def username_for_api_token(token: str | None, purpose: str = INGEST_PURPOSE) -> str | None:
    """The user a live token belongs to (and records that it was used), or None."""
    if not token or not token.startswith(TOKEN_PREFIX):
        return None
    init_db()
    token_hash = _hash(token)
    with get_connection() as conn:
        row = conn.execute(
            "SELECT username FROM api_tokens WHERE token_hash = ? AND purpose = ? AND revoked_at IS NULL",
            (token_hash, purpose),
        ).fetchone()
        if not row:
            return None
        conn.execute(
            "UPDATE api_tokens SET last_used_at = ? WHERE token_hash = ?",
            (datetime.now(timezone.utc).isoformat(), token_hash),
        )
    username = str(row["username"])
    # A user removed from DASHBOARD_USERS loses API access too.
    return username if username in configured_users() else None


def revoke_api_tokens(username: str, purpose: str = INGEST_PURPOSE) -> int:
    init_db()
    with get_connection() as conn:
        return conn.execute(
            "UPDATE api_tokens SET revoked_at = ? WHERE username = ? AND purpose = ? AND revoked_at IS NULL",
            (datetime.now(timezone.utc).isoformat(), username, purpose),
        ).rowcount


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
