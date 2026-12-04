"""Password hashing and JWT handling.

Passwords use bcrypt via passlib. Tokens are short-lived HS256 JWTs; the signing secret is
validated at startup so a production deployment cannot boot with the development default.
"""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from app.config import get_settings

try:  # pragma: no cover - import guard
    from passlib.context import CryptContext

    _pwd = CryptContext(schemes=["bcrypt"], deprecated="auto")
    _HAS_PASSLIB = True
except Exception:  # pragma: no cover
    _HAS_PASSLIB = False


def hash_password(password: str) -> str:
    if len(password) < 8:
        raise ValueError("password must be at least 8 characters")
    if _HAS_PASSLIB:
        return _pwd.hash(password)
    # fallback: PBKDF2-HMAC-SHA256, still a sound KDF
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 260_000)
    return f"pbkdf2_sha256$260000${salt}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    if stored.startswith("pbkdf2_sha256$"):
        try:
            _, iters, salt, digest = stored.split("$")
            dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), int(iters))
            return secrets.compare_digest(dk.hex(), digest)
        except ValueError:
            return False
    if _HAS_PASSLIB:
        try:
            return _pwd.verify(password, stored)
        except Exception:
            return False
    return False


def create_token(subject: str, *, role: str, minutes: int | None = None,
                 token_type: str = "access") -> tuple[str, datetime]:
    import jwt

    s = get_settings()
    expires = datetime.now(timezone.utc) + timedelta(minutes=minutes or s.access_token_minutes)
    payload: dict[str, Any] = {
        "sub": subject, "role": role, "type": token_type,
        "iat": int(datetime.now(timezone.utc).timestamp()), "exp": int(expires.timestamp()),
        "jti": secrets.token_hex(8),
    }
    return jwt.encode(payload, s.jwt_secret, algorithm=s.jwt_algorithm), expires


def decode_token(token: str) -> dict:
    import jwt

    s = get_settings()
    return jwt.decode(token, s.jwt_secret, algorithms=[s.jwt_algorithm])


def refresh_token(subject: str, *, role: str) -> tuple[str, datetime]:
    s = get_settings()
    return create_token(subject, role=role, minutes=s.refresh_token_days * 24 * 60, token_type="refresh")
