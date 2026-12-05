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


def _patch_geoalchemy2_for_alembic() -> None:
    """Make GeoAlchemy2's table events safe under Alembic.

    Alembic compiles ``CreateTable`` and executes it directly rather than calling
    ``table.create()``. That means GeoAlchemy2's ``before_create`` listener never fires, but
    Alembic *does* dispatch ``after_create`` explicitly. GeoAlchemy2's PostgreSQL handler then
    does ``table.info.pop("_saved_columns")`` — a key that only ``before_create`` would have
    set — and the whole migration dies with ``KeyError: '_saved_columns'``.

    SQLite hides this because its handler is a no-op, which is why the suite never caught it.

    Seeding the two keys the handler expects restores the invariant: the column list was never
    stripped, so the compiled CREATE TABLE already contains the geometry columns, and because
    our Geometry columns are unmanaged (use_typmod is not False) the handler correctly skips
    AddGeometryColumn rather than adding them twice.
    """
    try:
        import geoalchemy2.admin.dialects.postgresql as pg
    except Exception:  # pragma: no cover - geoalchemy2 is optional for SQLite-only setups
        return

    original = pg.after_create
    if getattr(original, "_terrapulse_patched", False):
        return

    def after_create(table, bind, **kw):  # type: ignore[no-untyped-def]
        table.info.setdefault("_saved_columns", table.columns)
        table.info.setdefault("_after_create_indexes", [])
        return original(table, bind, **kw)

    after_create._terrapulse_patched = True  # type: ignore[attr-defined]
    pg.after_create = after_create


def run_migrations_online() -> None:
    _patch_geoalchemy2_for_alembic()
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
