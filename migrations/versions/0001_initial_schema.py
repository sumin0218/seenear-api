"""처음 테이블

2026년 4월 세모톤 때 서버가 시작하면서 만들던 테이블과 같다.
그때 만든 DB에는 실행하지 않고 `alembic stamp 0001`로 표시만 한다.

Revision ID: 0001
Revises:
"""

import sqlalchemy as sa
from alembic import op
from geoalchemy2 import Geography
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects.postgresql import ARRAY, UUID

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def pk(name):
    return sa.Column(name, UUID(as_uuid=True), primary_key=True)


def fk(name, target, cascade=False, primary_key=False):
    rule = "CASCADE" if cascade else None
    return sa.Column(
        name, UUID(as_uuid=True), sa.ForeignKey(target, ondelete=rule), primary_key=primary_key
    )


def created_at():
    return sa.Column("created_at", sa.DateTime, server_default=sa.func.now())


def point(name, nullable=True):
    # 인덱스는 0002에서 이름을 정해 만든다.
    return sa.Column(
        name, Geography(geometry_type="POINT", srid=4326, spatial_index=False), nullable=nullable
    )


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis")
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "users",
        pk("user_id"),
        sa.Column("phone_number", sa.String(15), unique=True, nullable=False),
        sa.Column("role", sa.String(10), nullable=False),
        created_at(),
    )
    op.create_table(
        "senior_profiles",
        fk("user_id", "users.user_id", cascade=True, primary_key=True),
        sa.Column("name", sa.String(50), nullable=False),
        sa.Column("gender", sa.String(10), nullable=False),
        sa.Column("birth_year", sa.Integer, nullable=False),
        sa.Column("profile_icon", sa.String(50)),
        sa.Column("trust_score", sa.Integer),
        sa.Column("badges", ARRAY(sa.Text)),
        sa.Column("bio_summary", sa.Text),
        sa.Column("main_tags", ARRAY(sa.String)),
        sa.Column("sub_tags", ARRAY(sa.String)),
        sa.Column("auth_code", sa.String(20)),
        sa.Column("gender_preference", sa.String(20)),
        sa.Column("embedding", Vector(768)),
        sa.Column("updated_at", sa.DateTime, server_default=sa.func.now()),
    )
    op.create_table(
        "requester_profiles",
        fk("user_id", "users.user_id", cascade=True, primary_key=True),
        sa.Column("nickname", sa.String(50), nullable=False),
        sa.Column("gender", sa.String(10), nullable=False),
        sa.Column("birth_year", sa.Integer, nullable=False),
        sa.Column("gender_preference", sa.String(20)),
        sa.Column("trust_score", sa.Integer),
        sa.Column("updated_at", sa.DateTime),
    )
    op.create_table(
        "senior_locations",
        pk("location_id"),
        fk("user_id", "users.user_id", cascade=True),
        sa.Column("latitude", sa.Float, nullable=False),
        sa.Column("longitude", sa.Float, nullable=False),
        point("coords"),
        sa.Column("location_name", sa.Text, nullable=False),
        sa.Column("is_primary", sa.Boolean),
    )
    op.create_table(
        "job_posts",
        pk("post_id"),
        fk("requester_id", "users.user_id"),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("content", sa.Text),
        sa.Column("latitude", sa.Float, nullable=False),
        sa.Column("longitude", sa.Float, nullable=False),
        point("location_coord", nullable=False),
        sa.Column("location_name", sa.Text, nullable=False),
        sa.Column("main_tags", ARRAY(sa.String)),
        sa.Column("sub_tags", ARRAY(sa.String)),
        sa.Column("thumbnail_url", sa.Text),
        sa.Column("job_date", sa.Date, nullable=False),
        sa.Column("start_time", sa.Time),
        sa.Column("reward", sa.Integer),
        sa.Column("status", sa.String(20)),
        sa.Column("embedding", Vector(768)),
        created_at(),
    )
    op.create_table(
        "job_images",
        pk("image_id"),
        fk("post_id", "job_posts.post_id", cascade=True),
        sa.Column("image_url", sa.Text, nullable=False),
    )
    op.create_table(
        "matchings",
        pk("match_id"),
        fk("post_id", "job_posts.post_id"),
        fk("senior_id", "users.user_id"),
        sa.Column("status", sa.String(20)),
        sa.Column("proposed_by", sa.String(10), nullable=False),
        created_at(),
        sa.Column("updated_at", sa.DateTime),
    )
    op.create_table(
        "notifications",
        pk("noti_id"),
        fk("user_id", "users.user_id", cascade=True),
        sa.Column("related_id", UUID(as_uuid=True)),
        sa.Column("type", sa.String(20), nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("is_read", sa.Boolean),
        created_at(),
    )
    op.create_table(
        "otp_codes",
        sa.Column("phone_number", sa.String(15), primary_key=True),
        sa.Column("otp_code", sa.String(6), nullable=False),
        sa.Column("expires_at", sa.DateTime, nullable=False),
        created_at(),
    )
    op.create_table(
        "user_reports",
        pk("report_id"),
        fk("reporter_user_id", "users.user_id"),
        fk("reported_user_id", "users.user_id"),
        sa.Column("reason", ARRAY(sa.Text), nullable=False),
        sa.Column("description", sa.Text),
        sa.Column("status", sa.String(20)),
        created_at(),
    )


def downgrade() -> None:
    for table in (
        "user_reports",
        "otp_codes",
        "notifications",
        "matchings",
        "job_images",
        "job_posts",
        "senior_locations",
        "requester_profiles",
        "senior_profiles",
        "users",
    ):
        op.drop_table(table)
