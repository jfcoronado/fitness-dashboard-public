from __future__ import annotations

from fastapi import Cookie, HTTPException, status

from src.accounts import AUTH_COOKIE_NAME, username_for_token


def current_user(token: str | None = Cookie(default=None, alias=AUTH_COOKIE_NAME)) -> str:
    """The signed-in user, from the session cookie; 401 if there is none.

    Handlers that call code relying on src.accounts.active_username() (read_table without a
    username, the sync modules) must wrap that code in `with as_user(user):`.
    """
    username = username_for_token(token)
    if not username:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Sign in first.")
    return username
