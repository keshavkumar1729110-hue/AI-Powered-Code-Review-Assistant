"""Unit tests for configuration validation, cryptographic auth helpers, logging, and schemas."""

import json
import logging
import uuid
from datetime import timedelta

import pytest
from pydantic import ValidationError

from backend.authentication.security import (
    create_access_token,
    create_refresh_token,
    create_token,
    decode_token,
    hash_password,
    verify_password,
)
from backend.core.config import Settings
from backend.core.errors import AuthenticationError
from backend.core.logging import JsonFormatter
from backend.db.models import Severity, VerificationStatus
from backend.findings.schemas import StandardFindingSchema


def test_settings_rejects_short_jwt_secret() -> None:
    with pytest.raises(ValidationError):
        Settings(jwt_secret_key="too-short")


def test_settings_rejects_insecure_production_defaults() -> None:
    settings = Settings(
        environment="production",
        jwt_secret_key="dev-only-insecure-secret-change-in-production-32chars",
    )
    with pytest.raises(ValueError, match="JWT_SECRET_KEY"):
        settings.validate_production_security()

    debug_settings = Settings(
        environment="production",
        debug=True,
        jwt_secret_key="super-strong-unique-production-key-at-least-64-chars-long-abc",
    )
    with pytest.raises(ValueError, match="DEBUG"):
        debug_settings.validate_production_security()


def test_settings_enforces_secure_secrets_and_debug_false_in_staging() -> None:
    bad_jwt = Settings(
        environment="staging",
        debug=False,
        jwt_secret_key="dev-only-insecure-secret-change-in-production-32chars",
    )
    with pytest.raises(ValueError, match="JWT_SECRET_KEY"):
        bad_jwt.validate_production_security()

    bad_debug = Settings(
        environment="staging",
        debug=True,
        jwt_secret_key="super-strong-unique-staging-key-at-least-64-chars-long-xyz123",
    )
    with pytest.raises(ValueError, match="DEBUG"):
        bad_debug.validate_production_security()

    bad_db = Settings(
        environment="staging",
        debug=False,
        jwt_secret_key="super-strong-unique-staging-key-at-least-64-chars-long-xyz123",
        database_url="postgresql+psycopg://sentinel:change_me_db_password@postgres:5432/sentinel_ai",
    )
    with pytest.raises(ValueError, match="DATABASE_URL"):
        bad_db.validate_production_security()

    bad_webhook = Settings(
        environment="staging",
        debug=False,
        jwt_secret_key="super-strong-unique-staging-key-at-least-64-chars-long-xyz123",
        github_webhook_secret="replace-with-real-secret",
    )
    with pytest.raises(ValueError, match="GITHUB_WEBHOOK_SECRET"):
        bad_webhook.validate_production_security()

    valid_staging = Settings(
        environment="staging",
        debug=False,
        jwt_secret_key="super-strong-unique-staging-key-at-least-64-chars-long-xyz123",
        database_url="postgresql+psycopg://sentinel:strong_unique_pw_99@postgres:5432/sentinel_ai",
    )
    valid_staging.validate_production_security()

    for forbidden_role in ("postgres", "sentinel_migrator"):
        bad_role = Settings(
            environment="production",
            debug=False,
            jwt_secret_key="super-strong-unique-prod-key-at-least-64-chars-long-xyz123",
            database_url=f"postgresql+psycopg://{forbidden_role}:strong_unique_pw_99@pg:5432/sentinel_ai_prod",
        )
        with pytest.raises(ValueError, match="non-superuser runtime role"):
            bad_role.validate_production_security()

    valid_prod = Settings(
        environment="production",
        debug=False,
        jwt_secret_key="super-strong-unique-prod-key-at-least-64-chars-long-xyz123",
        database_url="postgresql+psycopg://sentinel_app:strong_unique_pw_99@pg:5432/sentinel_ai_prod?sslmode=require",
    )
    valid_prod.validate_production_security()


def test_redis_mtls_alignment_across_settings_and_celery() -> None:
    import ssl

    from backend.core.redis_client import resolve_redis_ssl_options

    mismatch = Settings(
        environment="production",
        debug=False,
        jwt_secret_key="super-strong-unique-prod-key-at-least-64-chars-long-xyz123",
        database_url="postgresql+psycopg://sentinel_app:strong_unique_pw_99@pg:5432/sentinel_ai_prod?sslmode=require",
        redis_url="rediss://:pw@redis:6379/0?ssl_cert_reqs=required",
        celery_broker_url="redis://:pw@redis:6379/0",
        celery_result_backend="rediss://:pw@redis:6379/1?ssl_cert_reqs=required",
    )
    with pytest.raises(ValueError, match="TLS mismatch"):
        mismatch.validate_production_security()

    weak_reqs = Settings(
        environment="production",
        debug=False,
        jwt_secret_key="super-strong-unique-prod-key-at-least-64-chars-long-xyz123",
        database_url="postgresql+psycopg://sentinel_app:strong_unique_pw_99@pg:5432/sentinel_ai_prod?sslmode=require",
        redis_url="rediss://:pw@redis:6379/0?ssl_cert_reqs=none",
        celery_broker_url="rediss://:pw@redis:6379/0?ssl_cert_reqs=required",
        celery_result_backend="rediss://:pw@redis:6379/1?ssl_cert_reqs=required",
    )
    with pytest.raises(ValueError, match="ssl_cert_reqs=required"):
        weak_reqs.validate_production_security()

    unpaired_mtls = Settings(
        environment="production",
        debug=False,
        jwt_secret_key="super-strong-unique-prod-key-at-least-64-chars-long-xyz123",
        database_url="postgresql+psycopg://sentinel_app:strong_unique_pw_99@pg:5432/sentinel_ai_prod?sslmode=require",
        redis_url="rediss://:pw@redis:6379/0?ssl_cert_reqs=required",
        celery_broker_url="rediss://:pw@redis:6379/0?ssl_cert_reqs=required",
        celery_result_backend="rediss://:pw@redis:6379/1?ssl_cert_reqs=required",
        redis_ssl_certfile="/etc/redis/certs/client.crt",
    )
    with pytest.raises(ValueError, match="both ssl_certfile and ssl_keyfile"):
        unpaired_mtls.validate_production_security()

    aligned = Settings(
        environment="production",
        debug=False,
        jwt_secret_key="super-strong-unique-prod-key-at-least-64-chars-long-xyz123",
        database_url="postgresql+psycopg://sentinel_app:strong_unique_pw_99@pg:5432/sentinel_ai_prod?sslmode=require",
        redis_url="rediss://:pw@redis:6379/0?ssl_cert_reqs=required&ssl_ca_certs=/etc/redis/certs/ca.crt&ssl_certfile=/etc/redis/certs/client.crt&ssl_keyfile=/etc/redis/certs/client.key",
        celery_broker_url="rediss://:pw@redis:6379/0?ssl_cert_reqs=required&ssl_ca_certs=/etc/redis/certs/ca.crt&ssl_certfile=/etc/redis/certs/client.crt&ssl_keyfile=/etc/redis/certs/client.key",
        celery_result_backend="rediss://:pw@redis:6379/1?ssl_cert_reqs=required&ssl_ca_certs=/etc/redis/certs/ca.crt&ssl_certfile=/etc/redis/certs/client.crt&ssl_keyfile=/etc/redis/certs/client.key",
    )
    aligned.validate_production_security()
    broker_ssl = resolve_redis_ssl_options(aligned.celery_broker_url, aligned)
    backend_ssl = resolve_redis_ssl_options(aligned.celery_result_backend, aligned)
    assert broker_ssl == {
        "ssl_cert_reqs": ssl.CERT_REQUIRED,
        "ssl_ca_certs": "/etc/redis/certs/ca.crt",
        "ssl_certfile": "/etc/redis/certs/client.crt",
        "ssl_keyfile": "/etc/redis/certs/client.key",
    }
    assert backend_ssl == broker_ssl


def test_password_hashing_and_verification() -> None:
    hashed = hash_password("CorrectHorseBatteryStaple!")
    assert hashed.startswith("scrypt$")
    assert verify_password("CorrectHorseBatteryStaple!", hashed) is True
    assert verify_password("WrongPassword!", hashed) is False
    assert verify_password("anything", None) is False


def test_jwt_access_and_refresh_token_isolation() -> None:
    uid = uuid.uuid4()
    access = create_access_token(uid, "dev@sentinel.ai")
    refresh = create_refresh_token(uid)

    decoded_access = decode_token(access, expected_type="access")
    assert decoded_access["sub"] == str(uid)
    assert decoded_access["email"] == "dev@sentinel.ai"

    with pytest.raises(AuthenticationError):
        decode_token(access, expected_type="refresh")

    decoded_refresh = decode_token(refresh, expected_type="refresh")
    assert decoded_refresh["sub"] == str(uid)


def test_expired_jwt_is_rejected() -> None:
    uid = uuid.uuid4()
    expired = create_token(
        subject=uid,
        token_type="access",
        expires_delta=timedelta(seconds=-5),
    )
    with pytest.raises(AuthenticationError, match="expired"):
        decode_token(expired, expected_type="access")


def test_settings_rejects_disallowed_jwt_algorithm() -> None:
    with pytest.raises(ValidationError, match="JWT_ALGORITHM"):
        Settings(jwt_algorithm="none")
    with pytest.raises(ValidationError, match="JWT_ALGORITHM"):
        Settings(jwt_algorithm="RS256")
    assert Settings(jwt_algorithm="hs256").jwt_algorithm == "HS256"


def test_jwt_requires_exp_iat_sub_type_and_protects_reserved_claims() -> None:
    import jwt

    from backend.authentication.security import verify_dummy_password
    from backend.core.config import get_settings

    uid = uuid.uuid4()
    with pytest.raises(ValueError, match="reserved JWT claim"):
        create_token(
            subject=uid,
            token_type="access",
            expires_delta=timedelta(minutes=5),
            extra_claims={"sub": "attacker"},
        )

    settings = get_settings()
    token_without_exp = jwt.encode(
        {"sub": str(uid), "type": "access", "iat": 1700000000, "jti": str(uuid.uuid4())},
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    with pytest.raises(AuthenticationError):
        decode_token(token_without_exp, expected_type="access")

    # Malformed scrypt parameters are safely rejected
    assert verify_password("StrongPassword123!", "scrypt$999$8$1$AAAA$BBBB") is False
    assert verify_password("StrongPassword123!", "scrypt$16384$999$1$AAAA$BBBB") is False
    # Constant-cost dummy check executes without error
    verify_dummy_password("AnyPassword123!")


def test_revocation_consume_once_prevents_replay_race(monkeypatch: pytest.MonkeyPatch) -> None:
    from backend.authentication.revocation import TokenRevocationStore

    store = TokenRevocationStore()
    monkeypatch.setattr(TokenRevocationStore, "_redis_client", staticmethod(lambda: None))
    jti = f"jti-{uuid.uuid4()}"
    assert store.consume_once(jti, ttl_seconds=60) is True
    assert store.consume_once(jti, ttl_seconds=60) is False
    assert store.is_revoked(jti) is True

    # Redis-backed atomic SET NX EX behavior
    fake_data: dict[str, str] = {}

    class _FakeRedisSetNx:
        def ping(self) -> bool:
            return True

        def set(self, key: str, value: str, ex: int | None = None, nx: bool = False) -> bool:
            if nx and key in fake_data:
                return False
            fake_data[key] = value
            return True

        def exists(self, key: str) -> int:
            return 1 if key in fake_data else 0

        def close(self) -> None:
            return None

    monkeypatch.setattr(TokenRevocationStore, "_redis_client", staticmethod(lambda: _FakeRedisSetNx()))
    jti_redis = f"jti-r-{uuid.uuid4()}"
    assert store.consume_once(jti_redis, ttl_seconds=60) is True
    assert store.consume_once(jti_redis, ttl_seconds=60) is False
    assert store.is_revoked(jti_redis) is True


def test_json_logger_redacts_sensitive_fields() -> None:
    formatter = JsonFormatter()
    record = logging.LogRecord(
        name="sentinel.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=10,
        msg="Auth test",
        args=(),
        exc_info=None,
    )
    record.extra_data = {
        "email": "user@example.com",
        "password": "my-secret-password",
        "github_webhook_secret": "whsec_live_12345",
        "github_client_secret": "ghcs_live_12345",
        "github_token": "ghp_live_12345",
        "database_url": "postgresql+psycopg://sentinel_app:DbSecret99@pg:5432/sentinel_ai_prod",
        "redis_url": "rediss://:RedisSecret99@redis:6379/0",
        "inline_uri": "Connect failed on postgresql+psycopg://sentinel_app:InlineSecret!@pg:5432/db",
        "nested": {"api_key": "sk-12345", "safe": "ok"},
    }
    parsed = json.loads(formatter.format(record))
    assert parsed["context"]["email"] == "user@example.com"
    assert parsed["context"]["password"] == "[REDACTED]"
    assert parsed["context"]["github_webhook_secret"] == "[REDACTED]"
    assert parsed["context"]["github_client_secret"] == "[REDACTED]"
    assert parsed["context"]["github_token"] == "[REDACTED]"
    assert parsed["context"]["database_url"] == "[REDACTED]"
    assert parsed["context"]["redis_url"] == "[REDACTED]"
    assert "InlineSecret!" not in parsed["context"]["inline_uri"]
    assert "[REDACTED]@" in parsed["context"]["inline_uri"]
    assert parsed["context"]["nested"]["api_key"] == "[REDACTED]"
    assert parsed["context"]["nested"]["safe"] == "ok"


def test_json_logger_redacts_credentials_in_message_and_exception() -> None:
    formatter = JsonFormatter()
    record = logging.LogRecord(
        name="sentinel.test",
        level=logging.ERROR,
        pathname=__file__,
        lineno=20,
        msg="Failed connecting to rediss://:RedisSecret42@redis.internal:6379/0",
        args=(),
        exc_info=None,
    )
    formatted = formatter.format(record)
    assert "RedisSecret42" not in formatted
    assert "rediss://:[REDACTED]@redis.internal:6379/0" in formatted


def test_standard_finding_schema_requires_evidence_and_separates_axes() -> None:
    finding = StandardFindingSchema(
        id="FIND-001",
        engine="bug_detection",
        category="logic_error",
        title="Off-by-one boundary condition",
        severity=Severity.HIGH,
        confidence=0.94,
        file="src/tiers.py",
        start_line=24,
        end_line=27,
        description="Strict '<' omits exact boundary 100.",
        evidence=[{"source": "ast", "summary": "Condition omits equality"}],
        impact="Accounts at 100 seats are misclassified.",
        verification={"status": VerificationStatus.EVIDENCE_SUPPORTED},
    )
    assert finding.severity == Severity.HIGH
    assert finding.confidence == 0.94
    assert finding.verification.status == VerificationStatus.EVIDENCE_SUPPORTED

    with pytest.raises(ValidationError):
        StandardFindingSchema(
            id="FIND-002",
            engine="bug_detection",
            category="logic_error",
            title="Missing evidence",
            severity=Severity.LOW,
            confidence=0.5,
            file="a.py",
            start_line=1,
            end_line=1,
            description="desc",
            evidence=[],
            impact="impact",
        )
