"""Engine and session management, with SQLite/Postgres awareness."""
from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings

_settings = get_settings()


def _build_url(url: str) -> str:
    # Render/Heroku style postgres:// -> postgresql+psycopg://
    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://") :]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


DATABASE_URL = _build_url(_settings.database_url)
_is_sqlite = DATABASE_URL.startswith("sqlite")


def make_engine(url: str | None = None, **kwargs) -> Engine:
    url = url or DATABASE_URL
    sqlite = url.startswith("sqlite")
    connect_args = {"check_same_thread": False, "timeout": 30} if sqlite else {}
    eng = create_engine(
        url,
        echo=False,
        future=True,
        pool_pre_ping=True,
        connect_args=connect_args,
        **({} if sqlite else {"pool_size": _settings.db_pool_size, "max_overflow": _settings.db_max_overflow}),
        **kwargs,
    )
    if sqlite:
        @event.listens_for(eng, "connect")
        def _sqlite_pragmas(dbapi_conn, _rec):  # pragma: no cover - driver glue
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA journal_mode=WAL")
            cur.close()
    return eng


engine = make_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def check_database() -> dict:
    """Readiness probe: connectivity + PostGIS availability."""
    out = {"database": "down", "postgis": False}
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            out["database"] = "up"
            if not _is_sqlite:
                try:
                    ver = conn.execute(text("SELECT postgis_version()")).scalar()
                    out["postgis"] = ver
                except Exception:
                    out["postgis"] = False
    except Exception as exc:  # pragma: no cover
        out["error"] = str(exc)[:200]
    return out
