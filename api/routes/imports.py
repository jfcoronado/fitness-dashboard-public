"""Importing an export file (CSV or JSON) from Settings, with the same importers as the
command-line scripts. The file is the request body (no multipart parsing, so no extra
dependency); its name only tells CSV from JSON."""
from __future__ import annotations

import logging
import tempfile
from collections.abc import Callable
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from api.deps import current_user
from src.accounts import as_user

router = APIRouter(prefix="/api/settings/import", tags=["imports"])
log = logging.getLogger(__name__)

MAX_BYTES = 20 * 1024 * 1024
SUFFIXES = {".csv", ".json"}


def _apple_health(path: str) -> int:
    from scripts.import_apple_health import import_file

    return import_file(path)


def _garmin(path: str) -> int:
    from scripts.import_garmin_recovery import import_file

    return import_file(path)


def _ultrahuman(path: str) -> int:
    from scripts.import_ultrahuman_csv import import_file

    return import_file(path)


def _gym(path: str) -> int:
    from scripts.import_gym_log import import_file

    return import_file(path)


IMPORTERS: dict[str, Callable[[str], int]] = {
    "apple_health": _apple_health,
    "garmin": _garmin,
    "ultrahuman": _ultrahuman,
    "gym": _gym,
}


@router.post("/{kind}")
async def import_export_file(
    kind: str,
    request: Request,
    filename: str = Query(max_length=255, description="The file's name; .csv or .json"),
    username: str = Depends(current_user),
) -> dict:
    importer = IMPORTERS.get(kind)
    if importer is None:
        raise HTTPException(status_code=404, detail="Unknown kind of file.")
    suffix = Path(filename).suffix.lower()
    if suffix not in SUFFIXES:
        raise HTTPException(status_code=422, detail="Choose a .csv or .json file.")
    body = await request.body()
    if not body:
        raise HTTPException(status_code=422, detail="The file is empty.")
    if len(body) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="The file is larger than 20 MB.")

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / f"upload{suffix}"
        path.write_bytes(body)
        try:
            with as_user(username):
                rows = importer(str(path))
        except Exception as exc:
            log.warning("Import of %s failed: %s", kind, exc)
            raise HTTPException(status_code=400, detail=f"Could not import this file: {str(exc)[:300] or exc.__class__.__name__}") from None
    return {"rows": int(rows or 0)}
