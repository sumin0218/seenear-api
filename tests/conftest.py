"""실제 PostgreSQL(PostGIS, pgvector)에서 API를 호출하는 테스트 설정.

테이블을 지웠다가 다시 만들기 때문에 이름이 `_test`로 끝나는 DB에서만 실행한다.
AI 모델과 외부 API는 호출하지 않는다.
"""

import os
from datetime import datetime, timedelta
from itertools import count
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy.engine import make_url

TEST_URL = os.getenv("TEST_DATABASE_URL")
if not TEST_URL:
    pytest.exit("TEST_DATABASE_URL에 테스트 전용 DB 주소를 설정하세요.", returncode=2)
if not (make_url(TEST_URL).database or "").endswith("_test"):
    pytest.exit("DB 이름이 _test로 끝나야 테스트를 실행할 수 있습니다.", returncode=2)

os.environ.update(
    DATABASE_URL=TEST_URL,
    SECRET_KEY="test-only-secret-key-that-is-long-enough",
    ALGORITHM="HS256",
    ACCESS_TOKEN_EXPIRE_MINUTES="60",
    GEMINI_API_KEY="",
    USE_MOCK_AI="False",
)

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.core.database import Base, SessionLocal, engine  # noqa: E402
from app.core.tag_catalog import SUB_TAGS  # noqa: E402
from app.main import app  # noqa: E402
from app.utils import vector_embedding  # noqa: E402

ALEMBIC = Config("alembic.ini")
TAG = SUB_TAGS[0]
TOMORROW = (datetime.now(ZoneInfo("Asia/Seoul")) + timedelta(days=1)).date().isoformat()


class Api:
    """가입, 공고 등록처럼 테스트마다 필요한 준비를 짧게 쓰기 위한 도우미."""

    def __init__(self):
        self.client = TestClient(app, raise_server_exceptions=False)
        self._phone = count(1)

    def call(self, method, path, user=None, **json):
        headers = user["headers"] if user else {}
        return self.client.request(method, path, headers=headers, json=json or None)

    def _user(self, path, **body):
        phone = f"010-0000-{next(self._phone):04d}"
        res = self.call("POST", path, phone_number=phone, **body)
        assert res.status_code == 200, res.text
        login = self.call("POST", "/api/auth/login", phone_number=phone, otp_code="123456")
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        return {"id": res.json()["user_id"], "phone": phone, "headers": headers}

    def senior(self):
        return self._user("/api/auth/signup/senior", **senior_body())

    def requester(self):
        return self._user(
            "/api/auth/signup/req", nickname="구인자", gender="M", birth_year=1980
        )

    def job(self, requester, **changes):
        return self.call("POST", "/api/jobs", requester, **job_body(**changes))

    def job_id(self, requester):
        res = self.job(requester)
        assert res.status_code == 200, res.text
        return res.json()["post_id"]

    def apply(self, senior, post_id):
        return self.call("POST", "/api/matches/apply", senior, post_id=post_id)

    def propose(self, requester, post_id, senior_id):
        return self.call(
            "POST", "/api/matches/propose", requester, post_id=post_id, senior_id=senior_id
        )

    def decide(self, user, match_id, status="ACCEPTED"):
        return self.call("PATCH", f"/api/matches/{match_id}/status", user, status=status)

    def accepted(self, requester, senior):
        post_id = self.job_id(requester)
        match_id = self.apply(senior, post_id).json()["match_id"]
        assert self.decide(requester, match_id).status_code == 200
        return post_id, match_id

    def withdraw(self, user):
        return self.call(
            "DELETE", "/api/auth/me", user, phone_number=user["phone"], otp_code="123456"
        )


def location(**changes):
    return {"location_name": "복지관", "latitude": 37.2, "longitude": 127.0, **changes}


def senior_body(**changes):
    return {
        "name": "시니어",
        "gender": "F",
        "birth_year": 1950,
        "auth_code": "SEMO-2026",
        "bio_summary": "요리를 좋아합니다.",
        "sub_tags": [TAG],
        "locations": [location(is_primary=True), location(location_name="집", latitude=37.3)],
        **changes,
    }


def job_body(**changes):
    return {
        "title": "반찬 만들기",
        "content": "반찬을 함께 만들어 주세요.",
        "main_tags": [],
        "sub_tags": [TAG],
        "job_date": TOMORROW,
        "start_time": "10:00",
        "latitude": 37.2,
        "longitude": 127.0,
        "location_name": "영통동",
        "reward": 10000,
        **changes,
    }


def reset_schema():
    """앱 테이블을 모두 지우고 마이그레이션으로 다시 만든다."""
    Base.metadata.drop_all(engine)
    with engine.begin() as connection:
        connection.execute(text("DROP TABLE IF EXISTS alembic_version"))
    command.upgrade(ALEMBIC, "head")


@pytest.fixture(scope="session")
def schema():
    reset_schema()


@pytest.fixture(autouse=True)
def no_model(monkeypatch):
    """개발자 PC에 AI 라이브러리가 있어도 모델을 내려받지 않는다."""
    monkeypatch.setattr(vector_embedding, "_load_model", lambda: None)


@pytest.fixture
def api(schema):
    names = ", ".join(table.name for table in Base.metadata.sorted_tables)
    with engine.begin() as connection:
        connection.execute(text(f"TRUNCATE {names} CASCADE"))
    return Api()


@pytest.fixture
def db(schema):
    with SessionLocal() as session:
        yield session
