"""Alembic environment. Reads TERP_DATABASE_URL and enables PostGIS when available."""
from __future__ import annotations

import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import engine_from_config, pool

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.models import ALL_MODELS  # noqa: E402,F401  (import registers metadata)
from app.db.session import _build_url  # noqa: E402

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

settings = get_settings()
config.set_main_option("sqlalchemy.url", _build_url(settings.database_url))
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        is_pg = connection.dialect.name == "postgresql"
        if is_pg:
            from sqlalchemy import text

            # A failed CREATE EXTENSION aborts the transaction, which would then make every
            # following statement fail. Each extension is therefore attempted in its own
            # transaction, and a failure is reported rather than swallowed. `vector` is
            # optional (only used for pgvector-backed retrieval); PostGIS is not, because the
            # schema declares real geometry columns.
            for ext in ("postgis", "vector"):
                try:
                    with connection.begin_nested():
                        connection.execute(text(f"CREATE EXTENSION IF NOT EXISTS {ext}"))
                    print(f"[alembic] extension {ext}: ok")
                except Exception as exc:  # pragma: no cover
                    print(f"[alembic] extension {ext} unavailable: {str(exc).splitlines()[0][:160]}")
                    if ext == "postgis":
                        raise
            connection.commit()
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            render_as_batch=not is_pg,   # SQLite needs batch mode for ALTERs
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
