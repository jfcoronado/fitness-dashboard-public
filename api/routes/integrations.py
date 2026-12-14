"""Connecting Strava (OAuth 2) and FatSecret (OAuth 1) by signing in on their sites.

`/connect` (a link the signed-in user follows) sends the browser to the service with a
one-time state; the service sends it back to `/callback`, which saves the user's tokens and
returns to Settings with `?connected=<service>` or `?error=<message>`.
"""
from __future__ import annotations

import logging
from urllib.parse import parse_qs, urlencode, urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from api.deps import current_user
from src import fatsecret, strava
from src.accounts import as_user
from src.config import env
from src.database import set_user_credential
from src.oauth_states import attach_state_data, consume_state, create_state
from src.syncs import describe_error

router = APIRouter(prefix="/api/integrations", tags=["integrations"])
log = logging.getLogger(__name__)

STRAVA_SCOPE = "read,activity:read_all"


def _public_url(request: Request, path: str) -> str:
    """Absolute URL of a path on this app, as the browser sees it (PUBLIC_URL overrides it,
    e.g. when a proxy rewrites the Host header)."""
    base = (env("PUBLIC_URL") or str(request.base_url)).rstrip("/")
    return f"{base}{path}"


def _back_to_settings(**params: str) -> RedirectResponse:
    return RedirectResponse(f"/settings?{urlencode(params)}", status_code=303)


# --- Strava --------------------------------------------------------------------------------


def strava_mode() -> str:
    """How the browser comes back from Strava. A Strava API app has one callback domain; when
    it belongs to another app, STRAVA_CONNECT=paste sends the browser to localhost (always
    allowed by Strava) and the person pastes that address into Settings."""
    return "paste" if (env("STRAVA_CONNECT") or "").strip().lower() == "paste" else "redirect"


PASTE_REDIRECT_URI = "http://localhost/strava-connected"


@router.get("/strava/connect")
def strava_connect(request: Request, username: str = Depends(current_user)) -> RedirectResponse:
    if not strava.credentials_ready(include_refresh_token=False):
        return _back_to_settings(error="Strava is not set up on the server (STRAVA_CLIENT_ID and STRAVA_CLIENT_SECRET).")
    state = create_state(username, "strava")
    redirect_uri = PASTE_REDIRECT_URI if strava_mode() == "paste" else _public_url(request, "/api/integrations/strava/callback")
    url = strava.authorization_url(redirect_uri=redirect_uri, scope=STRAVA_SCOPE)
    return RedirectResponse(f"{url}&{urlencode({'state': state})}", status_code=303)


def _finish_strava(state: str | None, code: str | None, scope: str, error: str | None, username: str | None = None) -> str | None:
    """Save the Strava access the sign-in granted; returns an error message, or None when
    connected. `username`, when given, must be who started the sign-in."""
    pending = consume_state(state, "strava")
    if pending is None or (username is not None and pending[0] != username):
        return "That Strava sign-in expired or was already used. Try Connect again."
    if error or not code:
        return "Strava access was not granted."
    if "activity:read" not in scope:
        return "Allow Strava to share your activities (keep that box ticked) and try again."
    try:
        token = strava.exchange_code_for_token(code)
    except Exception as exc:
        log.warning("Strava token exchange failed: %s", exc)
        return f"Strava sign-in failed: {describe_error(exc)}"
    set_user_credential("strava", "refresh_token", token["refresh_token"], username=pending[0])
    return None


@router.get("/strava/callback")
def strava_callback(state: str | None = None, code: str | None = None, scope: str = "", error: str | None = None) -> RedirectResponse:
    problem = _finish_strava(state, code, scope, error)
    return _back_to_settings(error=problem) if problem else _back_to_settings(connected="strava")


class PastedAddress(BaseModel):
    url: str = Field(max_length=2000)


@router.post("/strava/paste")
def strava_paste(pasted: PastedAddress, username: str = Depends(current_user)) -> dict:
    """Finish a "paste" sign-in with the localhost address Strava sent the browser to."""
    query = parse_qs(urlsplit(pasted.url.strip()).query)
    first = {key: values[0] for key, values in query.items()}
    if "state" not in first:
        raise HTTPException(status_code=422, detail="Paste the whole address from the browser, starting with http://localhost.")
    problem = _finish_strava(first.get("state"), first.get("code"), first.get("scope", ""), first.get("error"), username=username)
    if problem:
        raise HTTPException(status_code=400, detail=problem)
    return {"connected": "strava"}


# --- FatSecret -----------------------------------------------------------------------------


@router.get("/fatsecret/connect")
def fatsecret_connect(request: Request, username: str = Depends(current_user)) -> RedirectResponse:
    if not fatsecret.oauth1_credentials_ready():
        return _back_to_settings(error="FatSecret is not set up on the server (FATSECRET_CONSUMER_KEY and FATSECRET_CONSUMER_SECRET).")
    # OAuth 1 has no state parameter of its own, so ours rides on the callback URL; the
    # request token's secret then waits with it for the exchange.
    state = create_state(username, "fatsecret")
    callback = _public_url(request, "/api/integrations/fatsecret/callback") + "?" + urlencode({"state": state})
    try:
        token = fatsecret.request_token(callback_url=callback)
    except Exception as exc:
        log.warning("FatSecret request token failed: %s", exc)
        return _back_to_settings(error=f"Could not reach FatSecret: {describe_error(exc)}")
    attach_state_data(state, "fatsecret", {"token": token["oauth_token"], "secret": token["oauth_token_secret"]})
    return RedirectResponse(fatsecret.authorization_url(token["oauth_token"]), status_code=303)


@router.get("/fatsecret/callback")
def fatsecret_callback(state: str | None = None, oauth_token: str | None = None, oauth_verifier: str | None = None) -> RedirectResponse:
    pending = consume_state(state, "fatsecret")
    if pending is None:
        return _back_to_settings(error="That FatSecret sign-in expired or was already used. Try Connect again.")
    username, data = pending
    if not oauth_verifier or not data.get("token") or oauth_token != data["token"]:
        return _back_to_settings(error="FatSecret access was not granted.")
    try:
        access = fatsecret.exchange_verifier(data["token"], data["secret"], oauth_verifier)
    except Exception as exc:
        log.warning("FatSecret token exchange failed: %s", exc)
        return _back_to_settings(error=f"FatSecret sign-in failed: {describe_error(exc)}")
    with as_user(username):
        fatsecret.save_env_value("FATSECRET_ACCESS_TOKEN", access["oauth_token"])
        fatsecret.save_env_value("FATSECRET_ACCESS_TOKEN_SECRET", access["oauth_token_secret"])
    return _back_to_settings(connected="fatsecret")
