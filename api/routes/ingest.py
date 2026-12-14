"""Data pushed from devices. Authenticated with a personal API token, not a session cookie,
because an iOS Shortcut or Health Auto Export cannot sign in: `Authorization: Bearer <token>`
(create one in Settings or with scripts/create_ingest_token.py)."""
from __future__ import annotations

import json
import logging

from fastapi import APIRouter, Header, HTTPException, Request, status
from starlette.concurrency import run_in_threadpool

from src import apple_health_ingest, health_auto_export
from src.api_tokens import username_for_api_token

router = APIRouter(prefix="/api/ingest", tags=["ingest"])
# uvicorn prints this logger, so `docker compose logs api` shows why a device's upload failed.
log = logging.getLogger("uvicorn.error")
MAX_BODY_BYTES = 2_000_000
# Health Auto Export sends every metric selected in the app, possibly with workouts and routes.
MAX_HAE_BODY_BYTES = 20_000_000


def _token_user(authorization: str | None) -> str:
    scheme, _, token = (authorization or "").partition(" ")
    username = username_for_api_token(token.strip()) if scheme.lower() == "bearer" else None
    if not username:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid API token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return username


@router.post("/apple-health")
async def apple_health(request: Request, authorization: str | None = Header(default=None)) -> dict:
    # Reading the body is async; the token check and the SQLite/pandas work are blocking,
    # so they run in the thread pool instead of stalling the event loop.
    username = await run_in_threadpool(_token_user, authorization)
    body = await _read_body(request, MAX_BODY_BYTES)
    return await run_in_threadpool(_ingest, username, body)


@router.post("/health-auto-export")
async def from_health_auto_export(request: Request, authorization: str | None = Header(default=None)) -> dict:
    """The Health Auto Export app's REST API automation (JSON). Re-sending the same days is
    safe: each day is one row per user, updated in place."""
    username = await run_in_threadpool(_token_user, authorization)
    body = await _read_body(request, MAX_HAE_BODY_BYTES)
    return await run_in_threadpool(_ingest_hae, username, body)


async def _read_body(request: Request, limit: int) -> bytes:
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > limit:
        raise HTTPException(status_code=413, detail="Payload too large.")
    body = await request.body()
    if len(body) > limit:
        raise HTTPException(status_code=413, detail="Payload too large.")
    return body


def _ingest(username: str, body: bytes) -> dict:
    try:
        # strict=False: a Shortcut that drops a list variable into a JSON text template puts
        # raw newlines inside the string ("values": "68.4<newline>68.1"), which strict JSON rejects.
        payload = json.loads(body or b"null", strict=False)
        parsed = apple_health_ingest.parse_payload(payload)
    except (ValueError, apple_health_ingest.IngestError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    rows = apple_health_ingest.daily_rows(parsed.samples)
    saved = apple_health_ingest.save(username, rows)
    return {
        "received": len(parsed.samples) + len(parsed.ignored),
        "accepted": len(parsed.samples),
        "days_saved": saved,
        "dates": rows["date"].tolist() if saved else [],
        "ignored": parsed.ignored[:50],
    }


def _ingest_hae(username: str, body: bytes) -> dict:
    try:
        payload = json.loads(body or b"null", strict=False)
        parsed, workouts = health_auto_export.parse_payload(payload)
    except (ValueError, apple_health_ingest.IngestError) as exc:
        log.warning("health-auto-export from %s rejected (%d bytes): %s", username, len(body), str(exc)[:300])
        raise HTTPException(status_code=422, detail=str(exc)) from None
    rows = apple_health_ingest.daily_rows(parsed.samples)
    saved = apple_health_ingest.save(username, rows)
    log.info(
        "health-auto-export from %s: %d bytes, %d samples kept, days %s, %d ignored",
        username, len(body), len(parsed.samples), rows["date"].tolist() if saved else [], len(parsed.ignored),
    )
    return {
        "accepted": len(parsed.samples),
        "days_saved": saved,
        "dates": rows["date"].tolist() if saved else [],
        "ignored": parsed.ignored[:50],
        "workouts_ignored": workouts,
    }
