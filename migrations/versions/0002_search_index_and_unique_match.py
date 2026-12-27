"""검색 인덱스와 중복 매칭 방지

이전에 SQL 파일로 직접 적용했던 DB에서도 그대로 실행할 수 있다.

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

UNIQUE = "uq_matchings_post_senior"


def upgrade() -> None:
    # 예전에 저장한 값 중 좌표가 비었거나 위도·경도와 다른 것을 맞춘다.
    for table, column in (("senior_locations", "coords"), ("job_posts", "location_coord")):
        op.execute(
            f"""
            UPDATE {table}
            SET {column} = ST_SetSRID(ST_MakePoint(longitude, latitude), 4326)::geography
            WHERE {column} IS NULL
               OR ST_X({column}::geometry) <> longitude
               OR ST_Y({column}::geometry) <> latitude
            """
        )

    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_senior_locations_user_id ON senior_locations (user_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_senior_locations_coords"
        " ON senior_locations USING gist (coords)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_job_posts_location_coord"
        " ON job_posts USING gist (location_coord)"
    )

    connection = op.get_bind()
    constraints = sa.inspect(connection).get_unique_constraints("matchings")
    if any(item["name"] == UNIQUE for item in constraints):
        return

    # 어느 매칭을 남길지는 사람이 정해야 하므로 자동으로 지우지 않는다.
    duplicates = connection.scalar(
        sa.text(
            "SELECT count(*) FROM (SELECT 1 FROM matchings"
            " GROUP BY post_id, senior_id HAVING count(*) > 1) AS d"
        )
    )
    if duplicates:
        raise RuntimeError(
            f"같은 공고와 시니어의 매칭이 중복된 경우가 {duplicates}건 있습니다. 정리한 뒤 다시 실행하세요."
        )
    op.create_unique_constraint(UNIQUE, "matchings", ["post_id", "senior_id"])


def downgrade() -> None:
    op.drop_constraint(UNIQUE, "matchings", type_="unique")
    op.drop_index("idx_job_posts_location_coord", "job_posts")
    op.drop_index("idx_senior_locations_coords", "senior_locations")
    op.drop_index("ix_senior_locations_user_id", "senior_locations")
