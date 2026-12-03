"""Alembic environment: URL from ``DATABASE_URL`` (Settings), metadata from the ORM models."""

from alembic import context
from sqlalchemy import create_engine

from energy_platform.config import get_settings
from energy_platform.database.models import Base

target_metadata = Base.metadata


def run_migrations_online() -> None:
    engine = create_engine(get_settings().database_url)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


run_migrations_online()
