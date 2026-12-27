import pytest
from alembic import command
from conftest import ALEMBIC, reset_schema
from sqlalchemy import inspect, text

from app.core.database import engine


@pytest.fixture
def old_db():
    """처음 테이블까지만 있는 DB. 끝나면 다른 테스트를 위해 최신으로 되돌린다."""
    reset_schema()
    command.downgrade(ALEMBIC, "0001")
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                INSERT INTO users (user_id, phone_number, role) VALUES
                    ('00000000-0000-0000-0000-000000000001', '010-0000-0001', 'SENIOR'),
                    ('00000000-0000-0000-0000-000000000002', '010-0000-0002', 'REQUESTER');
                INSERT INTO senior_locations (location_id, user_id, latitude, longitude, location_name)
                VALUES (gen_random_uuid(), '00000000-0000-0000-0000-000000000001', 37.2, 127, '집');
                INSERT INTO job_posts (post_id, requester_id, title, latitude, longitude,
                                       location_coord, location_name, job_date)
                VALUES ('00000000-0000-0000-0000-000000000003',
                        '00000000-0000-0000-0000-000000000002', '공고', 37.2, 127,
                        ST_SetSRID(ST_MakePoint(0, 0), 4326), '영통동', '2026-04-01');
                """
            )
        )
    yield
    reset_schema()


def add_match(connection):
    connection.execute(
        text(
            """
            INSERT INTO matchings (match_id, post_id, senior_id, proposed_by)
            VALUES (gen_random_uuid(), '00000000-0000-0000-0000-000000000003',
                    '00000000-0000-0000-0000-000000000001', 'SENIOR')
            """
        )
    )


def test_마이그레이션과_모델이_같다(schema):
    command.check(ALEMBIC)


def test_기존_데이터를_지키며_좌표를_맞춘다(old_db):
    with engine.begin() as connection:
        add_match(connection)

    command.upgrade(ALEMBIC, "head")

    with engine.connect() as connection:
        points = connection.execute(
            text(
                "SELECT ST_X(coords::geometry), ST_Y(coords::geometry) FROM senior_locations"
                " UNION ALL SELECT ST_X(location_coord::geometry), ST_Y(location_coord::geometry)"
                " FROM job_posts"
            )
        ).all()
        assert [tuple(point) for point in points] == [(127, 37.2)] * 2
        assert connection.scalar(text("SELECT count(*) FROM matchings")) == 1


def test_중복_매칭이_있으면_지우지_않고_멈춘다(old_db):
    with engine.begin() as connection:
        add_match(connection)
        add_match(connection)

    with pytest.raises(RuntimeError, match="1건"):
        command.upgrade(ALEMBIC, "head")

    with engine.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM matchings")) == 2
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == "0001"


def test_SQL_파일을_먼저_적용한_DB에서도_실행된다(old_db):
    with engine.begin() as connection:
        connection.execute(
            text(
                "ALTER TABLE matchings ADD CONSTRAINT uq_matchings_post_senior"
                " UNIQUE (post_id, senior_id)"
            )
        )
    command.upgrade(ALEMBIC, "head")
    assert len(inspect(engine).get_unique_constraints("matchings")) == 1
