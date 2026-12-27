from logging.config import fileConfig

from alembic import context
from geoalchemy2 import alembic_helpers

from app import models  # noqa: F401 - 모델을 불러와야 비교할 테이블이 등록된다.
from app.core.database import Base, engine

if context.config.config_file_name:
    fileConfig(context.config.config_file_name, disable_existing_loggers=False)

TABLES = set(Base.metadata.tables)


# PostGIS가 만든 테이블은 건드리지 않고 이 앱의 테이블만 비교한다.
def include_name(name, type_, parent_names):
    return name in TABLES if type_ == "table" else True


if context.is_offline_mode():
    raise SystemExit("DB에 연결한 상태에서 실행하세요.")

with engine.connect() as connection:
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        include_name=include_name,
        include_object=alembic_helpers.include_object,
        process_revision_directives=alembic_helpers.writer,
        render_item=alembic_helpers.render_item,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()
