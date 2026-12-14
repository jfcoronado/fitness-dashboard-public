from __future__ import annotations

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field

from api.deps import current_user
from src.accounts import AUTH_COOKIE_NAME, create_user_session, revoke_session, session_days, sign_in

router = APIRouter(prefix="/api", tags=["auth"])


class Credentials(BaseModel):
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=1024)


class Me(BaseModel):
    username: str


def _set_session_cookie(response: Response, request: Request, token: str) -> None:
    # HttpOnly: page scripts cannot read the token. SameSite=Strict: other sites cannot make
    # the browser send it. Secure when served over HTTPS (behind a proxy, run uvicorn with
    # --proxy-headers so the scheme is seen correctly).
    response.set_cookie(
        AUTH_COOKIE_NAME,
        token,
        max_age=session_days() * 86400,
        path="/",
        httponly=True,
        samesite="strict",
        secure=request.url.scheme == "https",
    )


@router.post("/auth/login", response_model=Me)
def login(credentials: Credentials, request: Request, response: Response) -> Me:
    result = sign_in(credentials.username, credentials.password)
    if result.locked_minutes:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many failed sign-in attempts. Try again in {result.locked_minutes} min.",
            headers={"Retry-After": str(result.locked_minutes * 60)},
        )
    if not result.username:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid username or password.")
    _set_session_cookie(response, request, create_user_session(result.username))
    return Me(username=result.username)


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response, token: str | None = Cookie(default=None, alias=AUTH_COOKIE_NAME)) -> None:
    if token:
        revoke_session(token)
    response.delete_cookie(AUTH_COOKIE_NAME, path="/", httponly=True, samesite="strict")


@router.get("/me", response_model=Me)
def me(user: str = Depends(current_user)) -> Me:
    return Me(username=user)
