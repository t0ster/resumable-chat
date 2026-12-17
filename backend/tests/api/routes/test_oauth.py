import uuid
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from authlib.integrations.starlette_client import OAuthError
from httpx import AsyncClient
from pydantic import SecretStr
from sqlmodel.ext.asyncio.session import AsyncSession

from app import crud
from app.core import oauth
from app.core.config import settings
from app.core.security import SESSION_COOKIE, decode_access_token

API = settings.API_V1_STR
AUTHORIZE_URL = "https://accounts.example.test/o/oauth2/auth"


@pytest.fixture
def google(monkeypatch: pytest.MonkeyPatch) -> None:
    """A configured Google client that never reaches Google: its discovery
    document is preloaded."""
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "client-id")
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_SECRET", SecretStr("secret"))
    monkeypatch.setattr(oauth.google, "client_id", "client-id")
    monkeypatch.setattr(
        oauth.google,
        "server_metadata",
        {"authorization_endpoint": AUTHORIZE_URL, "_loaded_at": 0},
    )


def fake_token_exchange(
    monkeypatch: pytest.MonkeyPatch, userinfo: dict[str, Any] | Exception
) -> None:
    """Stand in for Authlib's code-for-token exchange (and state check)."""

    async def authorize_access_token(_request: object) -> dict[str, Any]:
        if isinstance(userinfo, Exception):
            raise userinfo
        return {"access_token": "google-token", "userinfo": userinfo}

    monkeypatch.setattr(oauth.google, "authorize_access_token", authorize_access_token)


GOOGLE_USER = {
    "sub": "google-123",
    "email": "ada@example.com",
    "email_verified": True,
    "name": "Ada Lovelace",
}


async def test_login_not_configured(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", None)

    r = await client.get(f"{API}/oauth/google/login")

    assert r.status_code == 503


@pytest.mark.usefixtures("google")
async def test_login_redirects_to_google(client: AsyncClient) -> None:
    r = await client.get(f"{API}/oauth/google/login")

    assert r.status_code == 302
    url = urlsplit(r.headers["location"])
    assert f"{url.scheme}://{url.netloc}{url.path}" == AUTHORIZE_URL
    query = parse_qs(url.query)
    assert query["client_id"] == ["client-id"]
    assert query["scope"] == ["openid email profile"]
    assert query["redirect_uri"] == [
        f"{settings.FRONTEND_HOST}/api/oauth/google/callback"
    ]
    assert query["state"]
    # The state waits in its own cookie, not in the session cookie.
    assert oauth.OAUTH_STATE_COOKIE in r.cookies
    assert SESSION_COOKIE not in r.cookies


@pytest.mark.usefixtures("google")
async def test_callback_rejects_unknown_state(client: AsyncClient) -> None:
    await client.get(f"{API}/oauth/google/login")

    r = await client.get(
        f"{API}/oauth/google/callback", params={"code": "c", "state": "forged"}
    )

    assert r.status_code == 302
    assert r.headers["location"] == "/?error=google_sign_in_failed"
    assert SESSION_COOKIE not in r.cookies


@pytest.mark.usefixtures("google")
async def test_callback_signs_in(
    client: AsyncClient, db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_token_exchange(monkeypatch, GOOGLE_USER)

    r = await client.get(
        f"{API}/oauth/google/callback", params={"code": "c", "state": "s"}
    )

    assert r.status_code == 302
    assert r.headers["location"] == "/"
    assert "google-token" not in r.headers["location"]
    set_cookie = r.headers["set-cookie"].lower()
    assert set_cookie.startswith(f"{SESSION_COOKIE}=")
    for attr in ["httponly", "samesite=lax", "path=/"]:
        assert attr in set_cookie
    user_id = decode_access_token(r.cookies[SESSION_COOKIE])
    assert user_id is not None
    user = await crud.get_user(session=db, user_id=user_id)
    assert user is not None
    assert (user.google_sub, user.email, user.full_name) == (
        "google-123",
        "ada@example.com",
        "Ada Lovelace",
    )


@pytest.mark.usefixtures("google")
async def test_callback_same_google_account_same_user(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_token_exchange(monkeypatch, GOOGLE_USER)
    ids: list[uuid.UUID | None] = []
    for _ in range(2):
        r = await client.get(f"{API}/oauth/google/callback")
        ids.append(decode_access_token(r.cookies[SESSION_COOKIE]))

    assert ids[0] is not None
    assert ids[0] == ids[1]


@pytest.mark.usefixtures("google")
@pytest.mark.parametrize(
    ("userinfo", "error"),
    [
        (OAuthError(error="access_denied"), "google_sign_in_failed"),
        ({"sub": "google-123"}, "google_sign_in_failed"),
        ({**GOOGLE_USER, "email_verified": False}, "email_not_verified"),
    ],
)
async def test_callback_errors(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    userinfo: dict[str, Any] | Exception,
    error: str,
) -> None:
    fake_token_exchange(monkeypatch, userinfo)

    r = await client.get(f"{API}/oauth/google/callback")

    assert r.status_code == 302
    assert r.headers["location"] == f"/?error={error}"
    assert SESSION_COOKIE not in r.cookies


async def test_logout_clears_cookie(client: AsyncClient) -> None:
    r = await client.post(f"{API}/logout")

    assert r.status_code == 204
    set_cookie = r.headers["set-cookie"].lower()
    assert set_cookie.startswith(f'{SESSION_COOKIE}=""')
    assert "max-age=0" in set_cookie
