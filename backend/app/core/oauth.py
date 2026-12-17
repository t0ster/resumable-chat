"""Google sign-in (OpenID Connect) through Authlib's Starlette client.

Authlib keeps the OAuth state and nonce in Starlette's session
(SessionMiddleware, cookie OAUTH_STATE_COOKIE) between the redirect to
Google and the callback.
"""

from typing import Any, cast

import httpx
from authlib.integrations.starlette_client import (
    OAuth,
    OAuthError,
    StarletteOAuth2App,
)
from joserfc.errors import JoseError
from pydantic import BaseModel, ValidationError
from starlette.requests import Request
from starlette.responses import Response

from app.core.config import settings

GOOGLE_DISCOVERY_URL = "https://accounts.google.com/.well-known/openid-configuration"
# Not "session": that name is our JWT cookie (app.core.security).
OAUTH_STATE_COOKIE = "oauth_state"
OAUTH_STATE_MAX_AGE = 600

oauth = OAuth()
# Authlib is untyped: the typed helpers below are the only callers.
google = cast(
    StarletteOAuth2App,
    oauth.register(
        name="google",
        client_id=settings.GOOGLE_CLIENT_ID,
        client_secret=(
            settings.GOOGLE_CLIENT_SECRET.get_secret_value()
            if settings.GOOGLE_CLIENT_SECRET
            else None
        ),
        server_metadata_url=GOOGLE_DISCOVERY_URL,
        client_kwargs={"scope": "openid email profile"},
    ),
)


class SignInError(Exception):
    """Sign-in failed: denied, bad state, nonce or ID token, missing claims,
    or Google unreachable."""


# Everything Authlib raises for a failed sign-in: OAuth errors (state,
# denied, token endpoint), ID token checks (joserfc: nonce, signature,
# issuer), and the HTTP calls to Google (timeouts, 5xx on discovery).
_SIGN_IN_ERRORS = (OAuthError, JoseError, httpx.HTTPError)


class GoogleUserInfo(BaseModel):
    """Claims of Google's ID token that we keep (verified by Authlib)."""

    sub: str
    email: str
    email_verified: bool = False
    name: str | None = None


def google_redirect_uri() -> str:
    """Google's callback, through the frontend's /api proxy (register this
    exact URL on the OAuth client, per environment)."""
    return f"{settings.FRONTEND_HOST}/api/oauth/google/callback"


def google_configured() -> bool:
    return bool(settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET)


async def authorize_redirect(request: Request) -> Response:
    """Redirect to Google's consent screen; stores state in the session.
    Raises SignInError if Google's discovery document can't be fetched."""
    try:
        return cast(
            Response, await google.authorize_redirect(request, google_redirect_uri())
        )
    except _SIGN_IN_ERRORS as e:
        raise SignInError(str(e)) from e


async def fetch_user_info(request: Request) -> GoogleUserInfo:
    """Exchange the callback's code for tokens and return the ID token's
    claims. Raises SignInError on any failure."""
    try:
        token = cast(dict[str, Any], await google.authorize_access_token(request))
        return GoogleUserInfo.model_validate(token.get("userinfo"))
    except (*_SIGN_IN_ERRORS, ValidationError) as e:
        raise SignInError(str(e)) from e
