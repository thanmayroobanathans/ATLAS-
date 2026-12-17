from alembic import context
from sqlalchemy import create_engine

from atlas import models  # noqa: F401  (register tables)
from atlas.config import settings
from atlas.db import Base

target_metadata = Base.metadata


def run_migrations_online() -> None:
    conn = context.config.attributes.get("connection")  # supplied by atlas.migrate (shares the app engine/tests)
    if conn is not None:
        context.configure(connection=conn, target_metadata=target_metadata, compare_type=True, render_as_batch=conn.dialect.name == "sqlite")
        with context.begin_transaction():
            context.run_migrations()
        return
    engine = create_engine(settings.database_url)
    with engine.connect() as c:
        context.configure(connection=c, target_metadata=target_metadata, compare_type=True, render_as_batch=c.dialect.name == "sqlite")
        with context.begin_transaction():
            context.run_migrations()


run_migrations_online()
