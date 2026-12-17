"""Our own session token: a JWT in the `session` cookie, issued after Google
sign-in. Google's tokens are used once, at sign-in, and never stored."""

import uuid
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Response

from app.core.config import settings

ALGORITHM = "HS256"
SESSION_COOKIE = "session"


def create_access_token(user_id: uuid.UUID) -> str:
    expire = datetime.now(timezone.utc) + timedelta(
        minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES
    )
    claims = {"sub": str(user_id), "exp": expire, "type": "access"}
    return jwt.encode(claims, settings.SECRET_KEY.get_secret_value(), ALGORITHM)


def decode_access_token(token: str) -> uuid.UUID | None:
    """The token's user id, or None if it is invalid, expired or not ours."""
    try:
        claims = jwt.decode(
            token,
            settings.SECRET_KEY.get_secret_value(),
            algorithms=[ALGORITHM],
            options={"require": ["sub", "exp", "type"]},
        )
        if claims["type"] != "access":
            return None
        return uuid.UUID(claims["sub"])
    except (jwt.InvalidTokenError, ValueError):
        return None


def set_session_cookie(response: Response, user_id: uuid.UUID) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        create_access_token(user_id),
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        path="/",
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite="lax",
    )


def delete_session_cookie(response: Response) -> None:
    response.delete_cookie(
        SESSION_COOKIE,
        path="/",
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite="lax",
    )
