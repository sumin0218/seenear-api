from datetime import datetime, timedelta, timezone

import jwt
import pytest

from app.core.config import settings


def me(api, token):
    return api.call("GET", "/api/auth/me", {"headers": {"Authorization": f"Bearer {token}"}})


def sign(user_id, key=settings.secret_key, minutes=10, algorithm=settings.algorithm):
    expires = datetime.now(timezone.utc) + timedelta(minutes=minutes)
    return jwt.encode({"sub": user_id, "exp": expires}, key, algorithm=algorithm)


def test_올바른_토큰만_받는다(api):
    user_id = api.senior()["id"]
    assert me(api, sign(user_id)).status_code == 200


@pytest.mark.parametrize(
    "change",
    [
        {"key": "another-secret-key-that-is-long-enough"},
        {"minutes": -1},
        {"key": None, "algorithm": "none"},
    ],
    ids=["다른 키", "만료", "서명 없음"],
)
def test_위조하거나_만료된_토큰은_거부한다(api, change):
    user_id = api.senior()["id"]
    assert me(api, sign(user_id, **change)).status_code == 401


def test_토큰이_아닌_값은_거부한다(api):
    assert me(api, "not-a-token").status_code == 401
