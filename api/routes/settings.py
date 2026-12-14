"""Settings: the state of each connected service, saving or removing API keys, "Sync now",
and the Apple Health token (Health Auto Export)."""
from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field, field_validator

from api.deps import current_user
from api.routes.integrations import strava_mode
from src.accounts import as_user
from src.api_tokens import INGEST_PURPOSE, create_api_token, revoke_api_tokens
from src.database import delete_user_credentials, get_connection, init_db, set_user_credential
from src.syncs import SERVICES, execute_run, latest_runs, start_run


def _oauth_available(service: str) -> bool:
    """Whether the server has the app credentials needed to sign in with this service."""
    from src import fatsecret, strava

    return strava.credentials_ready(include_refresh_token=False) if service == "strava" else fatsecret.oauth1_credentials_ready()

router = APIRouter(prefix="/api/settings", tags=["settings"])

# How each service is connected: a pasted key (stored as user_credentials[service][key]) or
# an OAuth sign-in (moving here in step 8b; until then it is done in the classic app).
KEYS = {
    "hevy": ("api_key", "API key", "Create it in the Hevy web app, Settings → Developer (needs Hevy Pro)."),
    "ultrahuman": ("token", "API token", "The token Ultrahuman gave you for API access."),
}

# Where each service's data lands, to show its most recent day.
LATEST_DATA = {
    "strava": "SELECT MAX(start_date) FROM strava_activities WHERE username = ?",
    "fatsecret": "SELECT MAX(date) FROM nutrition_daily WHERE username = ?",
    "hevy": "SELECT MAX(date) FROM gym_sessions WHERE username = ? AND source = 'hevy'",
    "ultrahuman": "SELECT MAX(date) FROM ultrahuman_daily WHERE username = ?",
    "apple_health": "SELECT MAX(date) FROM body_metrics WHERE username = ? AND source = 'apple_health'",
}


def _latest_data(username: str) -> dict[str, str | None]:
    init_db()
    with get_connection() as conn:
        return {key: (conn.execute(sql, (username,)).fetchone()[0] or None) for key, sql in LATEST_DATA.items()}


def _stored_services(username: str) -> set[str]:
    with get_connection() as conn:
        return {row[0] for row in conn.execute("SELECT DISTINCT service FROM user_credentials WHERE username = ?", (username,))}


def _day(value: str | None) -> str | None:
    return value[:10] if value else None


def _settings(username: str) -> dict:
    latest = _latest_data(username)
    runs = latest_runs(username)
    stored = _stored_services(username)
    services = []
    with as_user(username):
        for service in SERVICES.values():
            connected = service.ready()
            services.append(
                {
                    "id": service.id,
                    "name": service.name,
                    "connect": "key" if service.id in KEYS else "oauth",
                    "keyLabel": KEYS[service.id][1] if service.id in KEYS else None,
                    "keyHelp": KEYS[service.id][2] if service.id in KEYS else None,
                    "connected": connected,
                    # False when the server lacks the app credentials to sign in (OAuth only).
                    "available": service.id in KEYS or _oauth_available(service.id),
                    # "paste" when signing in ends on a localhost address to paste back here.
                    "connectMode": strava_mode() if service.id == "strava" else "redirect",
                    # Credentials from the server's .env (the original single-user setup) cannot
                    # be removed from the app.
                    "removable": service.id in stored,
                    "latestData": _day(latest[service.id]),
                    "lastRun": runs.get(service.id),
                }
            )
    with get_connection() as conn:
        tokens = conn.execute(
            "SELECT label, created_at, last_used_at FROM api_tokens WHERE username = ? AND purpose = ? AND revoked_at IS NULL ORDER BY id DESC",
            (username, INGEST_PURPOSE),
        ).fetchall()
    return {
        "services": services,
        "appleHealth": {
            "latestData": _day(latest["apple_health"]),
            "tokens": [{"label": t["label"], "createdAt": t["created_at"], "lastUsedAt": t["last_used_at"]} for t in tokens],
        },
    }


def _service(service: str) -> str:
    if service not in SERVICES:
        raise HTTPException(status_code=404, detail="Unknown service.")
    return service


@router.get("")
def settings(username: str = Depends(current_user)) -> dict:
    return _settings(username)


class KeyIn(BaseModel):
    value: str = Field(max_length=500)

    @field_validator("value")
    @classmethod
    def _strip(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Paste the key first.")
        return value


@router.put("/{service}/key")
def save_key(service: str, key: KeyIn, username: str = Depends(current_user)) -> dict:
    if _service(service) not in KEYS:
        raise HTTPException(status_code=400, detail="This service is connected by signing in, not with a key.")
    set_user_credential(service, KEYS[service][0], key.value, username=username)
    return _settings(username)


@router.delete("/{service}/key")
def remove_credentials(service: str, username: str = Depends(current_user)) -> dict:
    """Disconnect a service: forget this user's stored key or sign-in. Synced data stays."""
    delete_user_credentials(_service(service), username=username)
    return _settings(username)


@router.post("/{service}/sync", status_code=status.HTTP_202_ACCEPTED)
def sync_now(service: str, background: BackgroundTasks, username: str = Depends(current_user)) -> dict:
    """Start a sync; it runs after the response, and GET /api/settings shows how it went."""
    with as_user(username):
        ready = SERVICES[_service(service)].ready()
    if not ready:
        raise HTTPException(status_code=400, detail=f"Connect {SERVICES[service].name} first.")
    run_id = start_run(username, service)
    if run_id is None:
        raise HTTPException(status_code=409, detail="A sync is already running.")
    background.add_task(execute_run, run_id, username, service)
    return _settings(username)


@router.post("/apple-health/token", status_code=status.HTTP_201_CREATED)
def new_shortcut_token(username: str = Depends(current_user)) -> dict:
    """A new token for Health Auto Export (or the old Shortcut); the previous one stops working. Shown only once."""
    return {"token": create_api_token(username, label="Health Auto Export")}


@router.delete("/apple-health/token", status_code=status.HTTP_204_NO_CONTENT)
def revoke_shortcut_token(username: str = Depends(current_user)) -> Response:
    revoke_api_tokens(username)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
