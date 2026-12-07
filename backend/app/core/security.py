import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

import bcrypt
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from app.core.config import get_settings

_ARGON2_HASHER = PasswordHasher()


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def hash_password(password: str) -> str:
    """Hash new passwords with Argon2id (memory-hard, OWASP recommended)."""
    return _ARGON2_HASHER.hash(password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify both Argon2id and legacy bcrypt hashes without breaking existing accounts."""
    if not password_hash:
        return False
    if password_hash.startswith("$argon2"):
        try:
            return _ARGON2_HASHER.verify(password_hash, plain_password)
        except VerifyMismatchError:
            return False
        except Exception:
            return False
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8"))
    except Exception:
        return False


def password_needs_rehash(password_hash: str) -> bool:
    """Return True if a legacy bcrypt or outdated Argon2id hash should be upgraded on login."""
    if not password_hash.startswith("$argon2id$"):
        return True
    return _ARGON2_HASHER.check_needs_rehash(password_hash)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_access_token(
    subject_id: UUID,
    role: str,
    scopes: list[str],
    device_id: UUID | None = None,
    child_id: UUID | None = None,
) -> str:
    settings = get_settings()
    now = utc_now()
    payload: dict[str, Any] = {
        "sub": str(subject_id),
        "role": role,
        "scopes": scopes,
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.jwt_access_token_minutes)).timestamp()),
    }
    if device_id:
        payload["device_id"] = str(device_id)
    if child_id:
        payload["child_id"] = str(child_id)
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, Any]:
    settings = get_settings()
    payload = jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
    if payload.get("type") != "access":
        raise jwt.InvalidTokenError("Invalid token type")
    return payload


def generate_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def generate_pairing_code() -> str:
    """Generate an easy-to-type 6-character pairing code (excludes confusing 0/O/1/I)."""
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alphabet) for _ in range(6))


def _to_utc_epoch(dt: datetime) -> int:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.astimezone(timezone.utc).timestamp())


def sign_unlock_grant(
    grant_id: UUID,
    child_id: UUID,
    app_group: str,
    minutes: int,
    issued_at: datetime,
    expires_at: datetime,
) -> str:
    """Create a deterministic HMAC-SHA256 signature for offline grant verification."""
    settings = get_settings()
    canonical = (
        f"{grant_id}|{child_id}|{app_group}|{minutes}|"
        f"{_to_utc_epoch(issued_at)}|{_to_utc_epoch(expires_at)}"
    )
    return hmac.new(
        settings.grant_hmac_secret.encode("utf-8"),
        canonical.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def verify_unlock_grant_signature(
    grant_id: UUID,
    child_id: UUID,
    app_group: str,
    minutes: int,
    issued_at: datetime,
    expires_at: datetime,
    signature: str,
) -> bool:
    expected = sign_unlock_grant(grant_id, child_id, app_group, minutes, issued_at, expires_at)
    return hmac.compare_digest(expected, signature)
