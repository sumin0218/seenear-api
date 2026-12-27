from datetime import datetime, timedelta, timezone

import jwt

from app.core.config import settings


def create_access_token(user_id) -> str:
    expires = datetime.now(timezone.utc) + timedelta(minutes=settings.access_token_expire_minutes)
    return jwt.encode(
        {"sub": str(user_id), "exp": expires}, settings.secret_key, algorithm=settings.algorithm
    )


def read_user_id(token: str) -> str | None:
    """올바른 토큰이면 사용자 ID를, 위조되거나 만료됐으면 None을 돌려준다."""
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[settings.algorithm])
    except jwt.InvalidTokenError:
        return None
    return payload.get("sub")
