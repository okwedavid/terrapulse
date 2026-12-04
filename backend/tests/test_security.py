"""Authentication, password hashing, token handling and RBAC."""
from __future__ import annotations

import pytest


def test_password_hash_is_not_reversible_and_salted():
    from app.core.security import hash_password, verify_password

    a, b = hash_password("same-password-here"), hash_password("same-password-here")
    assert a != b, "identical passwords must produce different hashes (unique salt)"
    assert "same-password-here" not in a
    assert verify_password("same-password-here", a)
    assert verify_password("same-password-here", b)
    assert not verify_password("wrong-password", a)


def test_short_passwords_rejected():
    from app.core.security import hash_password

    with pytest.raises(ValueError):
        hash_password("short")


def test_token_roundtrip_and_type():
    from app.core.security import create_token, decode_token, refresh_token

    at, exp = create_token("user-1", role="farmer")
    claims = decode_token(at)
    assert claims["sub"] == "user-1"
    assert claims["role"] == "farmer"
    assert claims["type"] == "access"
    rt, _ = refresh_token("user-1", role="farmer")
    assert decode_token(rt)["type"] == "refresh"


def test_tampered_token_rejected():
    from app.core.security import create_token, decode_token

    at, _ = create_token("user-1", role="public")
    with pytest.raises(Exception):
        decode_token(at[:-3] + "abc")


def test_expired_token_rejected():
    from app.core.security import create_token, decode_token

    at, _ = create_token("user-1", role="public", minutes=-5)
    with pytest.raises(Exception):
        decode_token(at)


class TestAuthEndpoints:
    def test_register_and_login(self, client):
        r = client.post("/api/v1/auth/register", json={
            "email": "a@example.com", "password": "password123", "display_name": "A"})
        assert r.status_code == 201
        body = r.json()
        assert body["user"]["email"] == "a@example.com"
        assert "password" not in str(body).lower() or "password_hash" not in body["user"]

        r2 = client.post("/api/v1/auth/login", json={"email": "a@example.com", "password": "password123"})
        assert r2.status_code == 200
        assert r2.json()["access_token"]

    def test_duplicate_email_conflict(self, client):
        payload = {"email": "dup@example.com", "password": "password123"}
        assert client.post("/api/v1/auth/register", json=payload).status_code == 201
        assert client.post("/api/v1/auth/register", json=payload).status_code == 409

    def test_wrong_password_rejected(self, client):
        client.post("/api/v1/auth/register", json={"email": "b@example.com", "password": "password123"})
        r = client.post("/api/v1/auth/login", json={"email": "b@example.com", "password": "wrongpass123"})
        assert r.status_code == 401

    def test_role_escalation_blocked_at_registration(self, client):
        """A self-registered user must not be able to grant themselves admin."""
        r = client.post("/api/v1/auth/register", json={
            "email": "sneaky@example.com", "password": "password123", "role": "admin"})
        # admin is not in the permitted pattern, so the request is rejected outright
        assert r.status_code == 422

    def test_me_requires_auth(self, client):
        assert client.get("/api/v1/auth/me").status_code == 401

    def test_me_returns_profile(self, client, user_token):
        r = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {user_token}"})
        assert r.status_code == 200
        assert r.json()["email"] == "fixture@example.com"

    def test_account_export_has_no_password_material(self, client, user_token):
        """The export must contain no hash material, only an explanatory note."""
        r = client.get("/api/v1/auth/me/export", headers={"Authorization": f"Bearer {user_token}"})
        assert r.status_code == 200
        body = r.json()
        assert "password_hash" not in body["account"]
        flat = str(body).lower()
        assert "$2b$" not in flat, "bcrypt hash leaked into export"
        assert "pbkdf2_sha256" not in flat

    def test_rate_limiting_on_auth(self, client, monkeypatch):
        """The limiter is disabled in test mode; enable it explicitly to exercise it."""
        from app.api import deps

        monkeypatch.setattr(deps, "LIMITER_DISABLED", False)
        deps.reset_limiters()
        codes = [client.post("/api/v1/auth/login",
                             json={"email": "x@example.com", "password": "nope12345"}).status_code
                 for _ in range(14)]
        assert 429 in codes, f"auth rate limiter never triggered: {codes}"


class TestAuthorization:
    def test_locations_require_auth(self, client):
        assert client.get("/api/v1/locations").status_code == 401

    def test_moderation_queue_admin_only(self, client, user_token):
        r = client.get("/api/v1/community/moderation/queue",
                       headers={"Authorization": f"Bearer {user_token}"})
        assert r.status_code == 403

    def test_moderation_queue_allows_admin(self, client, admin_token):
        r = client.get("/api/v1/community/moderation/queue",
                       headers={"Authorization": f"Bearer {admin_token}"})
        assert r.status_code == 200

    def test_cross_user_location_access_is_hidden(self, client, user_token):
        created = client.post("/api/v1/locations", headers={"Authorization": f"Bearer {user_token}"},
                              json={"name": "Mine", "latitude": 5.0, "longitude": 6.0})
        assert created.status_code == 201
        loc_id = created.json()["id"]
        other = client.post("/api/v1/auth/register",
                            json={"email": "other@example.com", "password": "password123"}).json()
        r = client.get(f"/api/v1/locations/{loc_id}",
                       headers={"Authorization": f"Bearer {other['access_token']}"})
        # 404 rather than 403: another user's location ids must not be enumerable
        assert r.status_code == 404
