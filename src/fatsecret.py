from __future__ import annotations

import base64
import hashlib
import hmac
import time
from datetime import date, datetime, timedelta
from urllib.parse import parse_qs, quote, urlencode

import pandas as pd
import requests

from src.config import env
from src.accounts import active_username
from src.database import get_connection, get_user_credential, init_db, set_user_credential, upsert_dataframe


REQUEST_TOKEN_URL = "https://authentication.fatsecret.com/oauth/request_token"
AUTHORIZE_URL = "https://authentication.fatsecret.com/oauth/authorize"
ACCESS_TOKEN_URL = "https://authentication.fatsecret.com/oauth/access_token"
API_URL = "https://platform.fatsecret.com/rest/server.api"


def credentials_ready(include_access_token: bool = True) -> bool:
    has_app_credentials = oauth1_credentials_ready()
    if include_access_token:
        return has_app_credentials and bool(_access_token() and _access_token_secret())
    return has_app_credentials


def oauth1_credentials_ready() -> bool:
    return bool(_consumer_key() and _consumer_secret())


def access_credentials_ready() -> bool:
    return bool(_access_token() and _access_token_secret())


def request_token(callback_url: str = "oob") -> dict[str, str]:
    response = _oauth_request("GET", REQUEST_TOKEN_URL, oauth_params={"oauth_callback": callback_url})
    response.raise_for_status()
    data = _parse_oauth_response(response.text)
    if not data.get("oauth_token") or not data.get("oauth_token_secret"):
        raise RuntimeError("FatSecret did not return a request token.")
    return data


def authorization_url(oauth_token: str) -> str:
    return f"{AUTHORIZE_URL}?{urlencode({'oauth_token': oauth_token})}"


def exchange_verifier(oauth_token: str, oauth_token_secret: str, verifier: str) -> dict[str, str]:
    response = _oauth_request(
        "GET",
        ACCESS_TOKEN_URL,
        token=oauth_token.strip(),
        token_secret=oauth_token_secret.strip(),
        oauth_params={"oauth_verifier": verifier.strip()},
    )
    response.raise_for_status()
    data = _parse_oauth_response(response.text)
    if not data.get("oauth_token") or not data.get("oauth_token_secret"):
        raise RuntimeError("FatSecret did not return an access token.")
    return data


def fetch_food_entries(entry_date: str | date | datetime) -> list[dict]:
    token = _access_token()
    token_secret = _access_token_secret()
    if not token or not token_secret:
        raise RuntimeError("Missing FATSECRET_ACCESS_TOKEN or FATSECRET_ACCESS_TOKEN_SECRET in .env.")

    response = _oauth_request(
        "GET",
        API_URL,
        token=token,
        token_secret=token_secret,
        params={"method": "food_entries.get", "format": "json", "date": _fatsecret_date(entry_date)},
    )
    response.raise_for_status()
    payload = response.json() or {}
    food_entries = payload.get("food_entries") or {}
    entries = food_entries.get("food_entry", []) if isinstance(food_entries, dict) else []
    if isinstance(entries, dict):
        return [entries]
    return [entry for entry in (entries or []) if isinstance(entry, dict)]


def sync_date(entry_date: str | date | datetime) -> int:
    return sync_range(entry_date, entry_date)


def sync_range(start_date: str | date | datetime, end_date: str | date | datetime) -> int:
    """Pull each day's food diary. Returns the number of days with entries saved.

    A day with no entries is "not logged", not "0 kcal eaten": any row stored for it earlier
    is removed (e.g. everything was deleted in FatSecret) instead of being kept or zeroed.
    """
    start = _to_date(start_date)
    end = _to_date(end_date)
    if start > end:
        raise ValueError("Start date must be before or equal to end date.")
    rows = []
    empty_days = []
    current = start
    while current <= end:
        entries = fetch_food_entries(current)
        if entries:
            rows.append(_aggregate_entries(current.isoformat(), entries))
        else:
            empty_days.append(current.isoformat())
        current += timedelta(days=1)
    # Every column comes from the diary, so a re-sync should replace the day outright.
    saved = upsert_dataframe(pd.DataFrame(rows), "nutrition_daily", ["date"], overwrite_nulls=True)
    _delete_days(empty_days)
    return saved


def _delete_days(days: list[str]) -> None:
    if not days:
        return
    init_db()
    placeholders = ", ".join(["?"] * len(days))
    with get_connection() as conn:
        conn.execute(
            f"DELETE FROM nutrition_daily WHERE username = ? AND COALESCE(source, 'fatsecret') = 'fatsecret' "
            f"AND date IN ({placeholders})",
            [active_username(), *days],
        )


def save_env_value(name: str, value: str) -> None:
    # Only per-user tokens can be saved; app-level FatSecret credentials are set in .env.
    user_keys = {
        "FATSECRET_ACCESS_TOKEN": ("fatsecret", "access_token"),
        "FATSECRET_ACCESS_TOKEN_SECRET": ("fatsecret", "access_token_secret"),
    }
    if name not in user_keys:
        raise ValueError(f"{name} is not a per-user FatSecret credential.")
    service, key = user_keys[name]
    set_user_credential(service, key, value)


def _oauth_request(
    method: str,
    url: str,
    *,
    token: str | None = None,
    token_secret: str | None = None,
    params: dict | None = None,
    oauth_params: dict | None = None,
) -> requests.Response:
    request_params = params or {}
    oauth_values = _oauth_values(token, oauth_params)
    signature = _signature(method, url, {**request_params, **oauth_values}, token_secret or "")
    signed_params = {**request_params, **oauth_values, "oauth_signature": signature}
    return requests.request(method, url, params=signed_params, timeout=30)


def _oauth_values(token: str | None = None, extra: dict | None = None) -> dict[str, str]:
    consumer_key = _consumer_key()
    if not consumer_key or not _consumer_secret():
        raise RuntimeError("Missing FatSecret app credentials in .env.")
    values = {
        "oauth_consumer_key": consumer_key,
        "oauth_nonce": hashlib.sha1(f"{time.time_ns()}".encode()).hexdigest(),
        "oauth_signature_method": "HMAC-SHA1",
        "oauth_timestamp": str(int(time.time())),
        "oauth_version": "1.0",
    }
    if token:
        values["oauth_token"] = token
    if extra:
        values.update({key: str(value) for key, value in extra.items()})
    return values


def _signature(method: str, url: str, params: dict, token_secret: str) -> str:
    encoded_params = [(quote(str(key), safe=""), quote(str(value), safe="")) for key, value in params.items()]
    param_string = "&".join(f"{key}={value}" for key, value in sorted(encoded_params))
    base_string = "&".join([method.upper(), quote(url, safe=""), quote(param_string, safe="")])
    signing_key = f"{quote(_consumer_secret() or '', safe='')}&{quote(token_secret, safe='')}"
    digest = hmac.new(signing_key.encode(), base_string.encode(), hashlib.sha1).digest()
    return base64.b64encode(digest).decode()


def _parse_oauth_response(body: str) -> dict[str, str]:
    return {key: values[0] for key, values in parse_qs(body).items()}


def _consumer_key() -> str | None:
    return env("FATSECRET_CONSUMER_KEY")


def _consumer_secret() -> str | None:
    return env("FATSECRET_CONSUMER_SECRET")


def _access_token() -> str | None:
    return get_user_credential("fatsecret", "access_token", "FATSECRET_ACCESS_TOKEN")


def _access_token_secret() -> str | None:
    return get_user_credential("fatsecret", "access_token_secret", "FATSECRET_ACCESS_TOKEN_SECRET")


def _aggregate_entries(entry_date: str, entries: list[dict]) -> dict:
    totals = {
        "date": entry_date,
        "calories_consumed": 0.0,
        "protein_g": 0.0,
        "carbs_g": 0.0,
        "fat_g": 0.0,
        "fiber_g": 0.0,
        "sugar_g": 0.0,
        "sodium_mg": 0.0,
        "source": "fatsecret",
    }
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        totals["calories_consumed"] += _num(entry.get("calories"))
        totals["protein_g"] += _num(entry.get("protein"))
        totals["carbs_g"] += _num(entry.get("carbohydrate"))
        totals["fat_g"] += _num(entry.get("fat"))
        totals["fiber_g"] += _num(entry.get("fiber"))
        totals["sugar_g"] += _num(entry.get("sugar"))
        totals["sodium_mg"] += _num(entry.get("sodium"))
    return totals


def _fatsecret_date(value: str | date | datetime) -> int:
    return (_to_date(value) - date(1970, 1, 1)).days


def _date_string(value: str | date | datetime) -> str:
    return _to_date(value).isoformat()


def _to_date(value: str | date | datetime) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return datetime.strptime(value, "%Y-%m-%d").date()


def _num(value) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0
