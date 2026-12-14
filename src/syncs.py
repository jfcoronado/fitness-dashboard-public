"""Run a sync of one external service for one user and record it in `sync_runs`.

Framework independent: the API's "Sync now" button runs it in the background, and the
scheduled job (step 5) will call it for every user.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

import requests

from src.accounts import as_user
from src.config import FATSECRET_SYNC_DAYS
from src.database import get_connection, init_db

# A run still "running" after this long was cut off (e.g. a restart) and no longer blocks a new one.
STALE_AFTER = timedelta(minutes=30)
ERROR_LIMIT = 500


@dataclass(frozen=True)
class Service:
    id: str
    name: str
    ready: Callable[[], bool]
    run: Callable[[], int]


def _strava_ready() -> bool:
    from src import strava

    return strava.credentials_ready()


def _strava_run() -> int:
    from src import strava

    return strava.sync()


def _fatsecret_ready() -> bool:
    from src import fatsecret

    return fatsecret.credentials_ready()


def _fatsecret_run() -> int:
    from src import fatsecret

    end = date.today()
    return fatsecret.sync_range(end - timedelta(days=FATSECRET_SYNC_DAYS - 1), end)


def _hevy_ready() -> bool:
    from src import hevy

    return hevy.credentials_ready()


def _hevy_run() -> int:
    from src import hevy

    return hevy.sync_workouts(max_pages=5)


def _ultrahuman_ready() -> bool:
    from src import ultrahuman

    return ultrahuman.credentials_ready()


def _ultrahuman_run() -> int:
    from src import ultrahuman

    return ultrahuman.sync(days=14)


SERVICES: dict[str, Service] = {
    s.id: s
    for s in (
        Service("strava", "Strava", _strava_ready, _strava_run),
        Service("fatsecret", "FatSecret", _fatsecret_ready, _fatsecret_run),
        Service("hevy", "Hevy", _hevy_ready, _hevy_run),
        Service("ultrahuman", "Ultrahuman", _ultrahuman_ready, _ultrahuman_run),
    )
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def start_run(username: str, service: str, trigger: str = "manual") -> int | None:
    """Record a new run and return its id, or None if one is already running for this
    user and service (so two taps on "Sync now" do not sync twice)."""
    init_db()
    cutoff = (datetime.now(timezone.utc) - STALE_AFTER).isoformat(timespec="seconds")
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")  # check and insert atomically
        busy = conn.execute(
            "SELECT 1 FROM sync_runs WHERE username = ? AND service = ? AND status = 'running' AND started_at > ?",
            (username, service, cutoff),
        ).fetchone()
        if busy:
            conn.rollback()
            return None
        run_id = conn.execute(
            "INSERT INTO sync_runs (username, service, trigger, status, started_at) VALUES (?, ?, ?, 'running', ?)",
            (username, service, trigger, _now()),
        ).lastrowid
        conn.commit()
    return run_id


def finish_run(run_id: int, rows: int | None = None, error: str | None = None) -> None:
    with get_connection() as conn:
        conn.execute(
            "UPDATE sync_runs SET status = ?, rows = ?, error = ?, finished_at = ? WHERE id = ?",
            ("error" if error else "ok", rows, error[:ERROR_LIMIT] if error else None, _now(), run_id),
        )
        conn.commit()


def execute_run(run_id: int, username: str, service: str) -> None:
    """Run a started sync as `username` and record how it ended. Never raises."""
    try:
        with as_user(username):
            rows = SERVICES[service].run()
        finish_run(run_id, rows=int(rows or 0))
    except Exception as exc:  # recorded for the app to show, not re-raised
        finish_run(run_id, error=describe_error(exc))


def describe_error(exc: Exception) -> str:
    """A short message for the person who tapped "Sync now"."""
    if isinstance(exc, requests.HTTPError) and exc.response is not None:
        code = exc.response.status_code
        if code == 429:
            return "Rate limit reached. What was fetched before the limit is saved; try again in about 15 minutes."
        if code in (401, 403):
            return f"The service rejected the credentials (HTTP {code}). Connect it again."
        detail = (exc.response.text or "").strip()
        return f"HTTP {code}: {detail}" if detail else f"HTTP {code}"
    if isinstance(exc, requests.RequestException):
        return "Could not reach the service. Try again later."
    return str(exc) or exc.__class__.__name__


def latest_runs(username: str) -> dict[str, dict]:
    """The latest run per service, plus the last successful one when the latest failed."""
    init_db()
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM sync_runs WHERE username = ? AND id IN (SELECT MAX(id) FROM sync_runs WHERE username = ? GROUP BY service)",
            (username, username),
        ).fetchall()
        ok = conn.execute(
            "SELECT service, MAX(finished_at) AS finished_at FROM sync_runs WHERE username = ? AND status = 'ok' GROUP BY service",
            (username,),
        ).fetchall()
    last_ok = {row["service"]: row["finished_at"] for row in ok}
    cutoff = (datetime.now(timezone.utc) - STALE_AFTER).isoformat(timespec="seconds")
    result = {}
    for row in rows:
        status = row["status"]
        if status == "running" and row["started_at"] <= cutoff:
            status = "error"  # cut off without finishing
        result[row["service"]] = {
            "status": status,
            "trigger": row["trigger"],
            "rows": row["rows"],
            "error": row["error"] if status != "error" or row["error"] else "The sync stopped before finishing. Try again.",
            "startedAt": row["started_at"],
            "finishedAt": row["finished_at"],
            "lastSuccessAt": last_ok.get(row["service"]),
        }
    return result


def sync_everyone(usernames: list[str], trigger: str = "scheduled") -> list[dict]:
    """Sync every connected service of every user, one at a time, recording each run like
    "Sync now" does. A service that is not connected, or already syncing, is skipped."""
    results = []
    for username in usernames:
        for service in SERVICES.values():
            with as_user(username):
                ready = service.ready()
            if not ready:
                results.append({"username": username, "service": service.id, "status": "not connected"})
                continue
            run_id = start_run(username, service.id, trigger)
            if run_id is None:
                results.append({"username": username, "service": service.id, "status": "already running"})
                continue
            execute_run(run_id, username, service.id)
            with get_connection() as conn:
                row = conn.execute("SELECT status, rows, error FROM sync_runs WHERE id = ?", (run_id,)).fetchone()
            results.append({"username": username, "service": service.id, "status": row["status"], "rows": row["rows"], "error": row["error"]})
    return results
