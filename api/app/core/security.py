"""Hash de senhas (PBKDF2/stdlib) + JWT (PyJWT).

Formato do hash: ``pbkdf2_sha256$<iterações>$<salt_hex>$<hash_hex>``
"""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta

import jwt
from app.core.config import get_settings

_ALGORITHM = "pbkdf2_sha256"
_ITERATIONS = 260_000


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), _ITERATIONS)
    return f"{_ALGORITHM}${_ITERATIONS}${salt}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algorithm, iterations, salt, expected = stored_hash.split("$", 3)
    except ValueError:
        return False
    if algorithm != _ALGORITHM:
        return False
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(iterations))
    return secrets.compare_digest(digest.hex(), expected)


def _create_token(subject: str, token_type: str, expires_delta: timedelta, **extra: str) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    payload = {"sub": subject, "type": token_type, "exp": now + expires_delta, "iat": now, **extra}
    return jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm)


def create_access_token(subject: str, role: str | None = None) -> str:
    settings = get_settings()
    extra = {"role": role} if role else {}
    return _create_token(
        subject, "access", timedelta(minutes=settings.access_token_expire_minutes), **extra
    )


def create_refresh_token(subject: str) -> str:
    settings = get_settings()
    return _create_token(subject, "refresh", timedelta(days=settings.refresh_token_expire_days))


def decode_token(token: str, expected_type: str) -> str | None:
    """Retorna o `sub` se o token é válido E do tipo esperado (access|refresh)."""
    settings = get_settings()
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError:
        return None
    if payload.get("type") != expected_type:
        return None
    return payload.get("sub")


def decode_access_token(token: str) -> str | None:
    return decode_token(token, "access")
