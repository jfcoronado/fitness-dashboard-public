"""Serve the compiled React app (web/dist) from FastAPI, so the app and its API share one origin.

Every path that is not /api/* and not a file in web/dist gets index.html: the React router
handles it in the browser (a reload on /body must not 404). Set WEB_DIST to serve another
folder; without a build, only the API is available.
"""
from __future__ import annotations

import os
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, RedirectResponse, Response

from src.config import BASE_DIR

router = APIRouter(include_in_schema=False)


def web_dist() -> Path:
    return Path(os.environ.get("WEB_DIST") or BASE_DIR / "web" / "dist").resolve()


@router.get("/{path:path}")
def web_app(path: str) -> Response:
    if path == "api" or path.startswith("api/"):
        raise HTTPException(status_code=404, detail="Not found.")
    if path == "streamlit" or path.startswith("streamlit/"):
        # The retired Streamlit app lived here; old bookmarks land on the app instead.
        return RedirectResponse("/", status_code=301)
    dist = web_dist()
    index = dist / "index.html"
    if not index.is_file():
        raise HTTPException(status_code=404, detail="The web app is not built (npm --prefix web run build).")
    if path:
        file = (dist / path).resolve()
        if file.is_relative_to(dist) and file.is_file():
            # Vite fingerprints everything in assets/, so those files never change under one name.
            immutable = file.parent == dist / "assets"
            return FileResponse(file, headers={"Cache-Control": "public, max-age=31536000, immutable" if immutable else "no-cache"})
    # index.html must be revalidated so a deploy reaches phones that installed the app.
    return FileResponse(index, headers={"Cache-Control": "no-cache"})
