"""One-time `state` values for signing in with an external service.

The browser comes back from Strava or FatSecret on a cross-site redirect, which does not
carry the SameSite=Strict session cookie, so the state is what says whose sign-in it was. It
also stops another site from attaching its own account to ours (CSRF).
"""
from __future__ import annotations

import hashlib
import json
import secrets
from datetime import datetime, timedelta, timezone

from src.database import get_connection, init_db

LIFETIME = timedelta(minutes=15)


def _hash(state: str) -> str:
    return hashlib.sha256(state.encode("utf-8")).hexdigest()


def create_state(username: str, service: str, data: dict | None = None) -> str:
    init_db()
    state = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    with get_connection() as conn:
        # Forget this user's older attempts and anyone's expired ones.
        conn.execute("DELETE FROM oauth_states WHERE (username = ? AND service = ?) OR created_at < ?", (username, service, (now - LIFETIME).isoformat()))
        conn.execute(
            "INSERT INTO oauth_states (state_hash, username, service, data, created_at) VALUES (?, ?, ?, ?, ?)",
            (_hash(state), username, service, json.dumps(data or {}), now.isoformat()),
        )
    return state


def consume_state(state: str | None, service: str) -> tuple[str, dict] | None:
    """(username, data) for a live state of this service, which is then used up; else None."""
    if not state:
        return None
    init_db()
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM oauth_states WHERE state_hash = ? AND service = ?", (_hash(state), service)).fetchone()
        if row is None:
            return None
        conn.execute("DELETE FROM oauth_states WHERE id = ?", (row["id"],))
    if datetime.fromisoformat(row["created_at"]) < datetime.now(timezone.utc) - LIFETIME:
        return None
    return str(row["username"]), json.loads(row["data"] or "{}")


def attach_state_data(state: str, service: str, data: dict) -> None:
    """Store what the callback will need once it is known (an OAuth 1 request token comes
    after the state, because the callback URL carrying the state is part of that request)."""
    with get_connection() as conn:
        conn.execute("UPDATE oauth_states SET data = ? WHERE state_hash = ? AND service = ?", (json.dumps(data), _hash(state), service))
