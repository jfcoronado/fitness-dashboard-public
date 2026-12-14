"""FastAPI app for the React front end (replacing Streamlit step by step; see docs/plan-fastapi-react.md).

Run from the repo root:  .venv/bin/uvicorn api.main:app --host 127.0.0.1 --port 8000
"""
from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from api import web_app
from api.routes import auth, body, cardio, dashboard, gym, imports, ingest, integrations, nutrition, overview, recovery, settings
from src.database import init_db


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    init_db()
    yield


app = FastAPI(title="Fitness Dashboard API", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
app.include_router(auth.router)
app.include_router(dashboard.router)
app.include_router(body.router)
app.include_router(recovery.router)
app.include_router(cardio.router)
app.include_router(nutrition.router)
app.include_router(gym.router)
app.include_router(overview.router)
app.include_router(settings.router)
app.include_router(integrations.router)
app.include_router(imports.router)
app.include_router(ingest.router)


@app.get("/api/health", include_in_schema=False)
def health() -> dict:
    return {"status": "ok"}


# Last: a catch-all that serves the React app for every other GET.
app.include_router(web_app.router)
