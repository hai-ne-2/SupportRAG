"""Alembic đọc URL từ môi trường, không mở kết nối ở chế độ offline."""

from __future__ import annotations

from alembic import context

from support_rag.storage.db import database_url, make_engine
from support_rag.storage.models import Base


config = context.config
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    url = database_url(config.attributes.get("database_url"))
    context.configure(url=url, target_metadata=target_metadata, literal_binds=True,
                      dialect_opts={"paramstyle": "named"}, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = make_engine(config.attributes.get("database_url"))
    try:
        with engine.connect() as connection:
            context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
