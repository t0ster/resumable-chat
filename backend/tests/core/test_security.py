import uuid
from datetime import datetime, timedelta, timezone

import jwt
import pytest

from app.core import security
from app.core.config import settings


def _token(**claims: object) -> str:
    return jwt.encode(
        claims, settings.SECRET_KEY.get_secret_value(), security.ALGORITHM
    )


def test_round_trip() -> None:
    user_id = uuid.uuid4()

    assert security.decode_access_token(security.create_access_token(user_id)) == (
        user_id
    )


LATER = datetime.now(timezone.utc) + timedelta(hours=1)


@pytest.mark.parametrize(
    "token",
    [
        "not-a-jwt",
        _token(sub=str(uuid.uuid4()), exp=LATER, type="refresh"),
        _token(sub=str(uuid.uuid4()), exp=LATER),
        _token(sub="not-a-uuid", exp=LATER, type="access"),
        _token(
            sub=str(uuid.uuid4()),
            exp=datetime.now(timezone.utc) - timedelta(seconds=1),
            type="access",
        ),
        jwt.encode(
            {"sub": str(uuid.uuid4()), "exp": LATER, "type": "access"},
            "another-key-of-at-least-32-bytes!",
            security.ALGORITHM,
        ),
    ],
    ids=["garbage", "wrong-type", "no-type", "bad-sub", "expired", "wrong-key"],
)
def test_rejects(token: str) -> None:
    assert security.decode_access_token(token) is None
