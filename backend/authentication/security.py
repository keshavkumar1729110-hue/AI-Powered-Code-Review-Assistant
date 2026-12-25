"""Cryptographic password hashing (scrypt) and JWT token management."""

import base64
import binascii
import hashlib
import hmac
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt

from backend.authentication.revocation import is_token_revoked
from backend.core.config import get_settings
from backend.core.errors import AuthenticationError

_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_DKLEN = 32
_MAX_SCRYPT_N = 2**20
_MAX_SCRYPT_R = 32
_MAX_SCRYPT_P = 16
_RESERVED_JWT_CLAIMS = frozenset({"sub", "type", "iat", "exp", "jti"})


def hash_password(password: str) -> str:
    """Hash a plaintext password using salted scrypt."""
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_DKLEN,
    )
    salt_b64 = base64.b64encode(salt).decode("ascii")
    hash_b64 = base64.b64encode(derived).decode("ascii")
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt_b64}${hash_b64}"


def verify_password(password: str, stored_hash: str | None) -> bool:
    """Verify a password against a stored scrypt hash in constant time."""
    if not stored_hash:
        return False
    try:
        algo, n_s, r_s, p_s, salt_b64, hash_b64 = stored_hash.split("$")
        if algo != "scrypt":
            return False
        n_val, r_val, p_val = int(n_s), int(r_s), int(p_s)
        if (
            n_val < 2
            or n_val > _MAX_SCRYPT_N
            or (n_val & (n_val - 1)) != 0
            or r_val < 1
            or r_val > _MAX_SCRYPT_R
            or p_val < 1
            or p_val > _MAX_SCRYPT_P
        ):
            return False
        salt = base64.b64decode(salt_b64.encode("ascii"))
        expected = base64.b64decode(hash_b64.encode("ascii"))
        if not salt or not expected:
            return False
        derived = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=n_val,
            r=r_val,
            p=p_val,
            dklen=len(expected),
        )
        return hmac.compare_digest(derived, expected)
    except (ValueError, binascii.Error, TypeError):
        return False


_DUMMY_PASSWORD_HASH = hash_password("SentinelTimingMitigation!Dummy#2026")


def verify_dummy_password(password: str) -> None:
    """Run constant-cost scrypt work when an account is missing to reduce timing leaks."""
    verify_password(password, _DUMMY_PASSWORD_HASH)


def create_token(
    *,
    subject: uuid.UUID,
    token_type: str,
    expires_delta: timedelta,
    extra_claims: dict[str, Any] | None = None,
) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": str(subject),
        "type": token_type,
        "iat": int(now.timestamp()),
        "exp": int((now + expires_delta).timestamp()),
        "jti": str(uuid.uuid4()),
    }
    if extra_claims:
        for key in extra_claims:
            if key in _RESERVED_JWT_CLAIMS:
                raise ValueError(f"Cannot override reserved JWT claim '{key}'.")
        payload.update(extra_claims)
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def create_access_token(user_id: uuid.UUID, email: str) -> str:
    settings = get_settings()
    return create_token(
        subject=user_id,
        token_type="access",
        expires_delta=timedelta(minutes=settings.access_token_expire_minutes),
        extra_claims={"email": email},
    )


def create_refresh_token(user_id: uuid.UUID) -> str:
    settings = get_settings()
    return create_token(
        subject=user_id,
        token_type="refresh",
        expires_delta=timedelta(days=settings.refresh_token_expire_days),
    )


def decode_token(
    token: str,
    expected_type: str = "access",
    check_revocation: bool = True,
) -> dict[str, Any]:
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["exp", "sub", "iat", "type"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationError("Token has expired.") from exc
    except jwt.InvalidTokenError as exc:
        raise AuthenticationError("Invalid authentication token.") from exc

    if payload.get("type") != expected_type:
        raise AuthenticationError("Invalid token type.")
    if not payload.get("sub"):
        raise AuthenticationError("Token subject is missing.")
    jti = payload.get("jti")
    if check_revocation:
        if not jti:
            raise AuthenticationError("Token identifier is missing.")
        if is_token_revoked(str(jti)):
            raise AuthenticationError("Authentication token has been revoked.")
    return payload
