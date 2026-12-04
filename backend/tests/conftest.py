"""Test fixtures. Tests never touch the network unless marked `integration`."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

os.environ.setdefault("TERP_ENV", "test")
os.environ.setdefault("TERP_ALLOW_NETWORK", "0")          # offline by default
os.environ.setdefault("TERP_JWT_SECRET", "test-secret-key-that-is-long-enough-32b")
os.environ.setdefault("TERP_DATA_MODE", "auto")


@pytest.fixture(scope="session")
def tmp_root():
    with tempfile.TemporaryDirectory() as d:
        yield Path(d)


@pytest.fixture(autouse=True)
def _reset_rate_limiters():
    from app.api.deps import reset_limiters

    reset_limiters()
    yield
    reset_limiters()


@pytest.fixture()
def db(tmp_root, monkeypatch):
    """Fresh database per test, with the full migration schema applied."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.db.base import Base
    from app.db import models  # noqa: F401  (register metadata)

    path = tmp_root / f"t{os.urandom(4).hex()}.db"
    engine = create_engine(f"sqlite+pysqlite:///{path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    session = Session()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def client(db, monkeypatch):
    """FastAPI TestClient wired to the test database."""
    from fastapi.testclient import TestClient

    from app.db.session import get_db
    from app.main import create_app

    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def user_token(client):
    r = client.post("/api/v1/auth/register", json={
        "email": "fixture@example.com", "password": "fixture-pass-123",
        "display_name": "Fixture", "role": "public",
    })
    assert r.status_code == 201, r.text
    return r.json()["access_token"]


@pytest.fixture()
def admin_token(client, db):
    from app.core.security import create_token, hash_password
    from app.db.models import User

    u = User(email="admin-fixture@example.com", password_hash=hash_password("admin-pass-123"),
             display_name="Admin", role="admin", is_verified=True)
    db.add(u)
    db.commit()
    return create_token(u.id, role="admin")[0]
