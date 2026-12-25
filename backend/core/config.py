"""Application configuration management via environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed application settings loaded from environment and .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "Sentinel AI"
    environment: Literal["development", "test", "staging", "production"] = "development"
    debug: bool = False
    log_level: str = "INFO"
    api_v1_prefix: str = "/api/v1"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # Database & Cache
    database_url: str = "sqlite:///./sentinel_dev.db"
    migration_database_url: str = ""
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend: str = "redis://localhost:6379/1"
    redis_ssl_cert_reqs: str = ""
    redis_ssl_ca_certs: str = ""
    redis_ssl_certfile: str = ""
    redis_ssl_keyfile: str = ""

    # Security & JWT
    jwt_secret_key: str = "dev-only-insecure-secret-change-in-production-32chars"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7

    # Storage & Limits
    storage_root: str = "./storage"
    max_upload_mb: int = 50

    # GitHub OAuth / App (Stage 6)
    github_client_id: str = ""
    github_client_secret: str = ""
    github_app_id: str = ""
    github_webhook_secret: str = ""
    github_token: str = ""

    # LLM Router (Stage 3)
    llm_provider: str = "openai"
    llm_api_key: str = ""
    llm_fast_model: str = "gpt-4o-mini"
    llm_reasoning_model: str = "gpt-4o"

    # Rate Limiting
    rate_limit_enabled: bool = True
    rate_limit_auth_requests: int = 10
    rate_limit_auth_window_seconds: int = 60
    rate_limit_chat_requests: int = 20
    rate_limit_chat_window_seconds: int = 60
    rate_limit_reviews_requests: int = 10
    rate_limit_reviews_window_seconds: int = 60

    @field_validator("database_url", "migration_database_url", mode="before")
    @classmethod
    def normalize_postgres_url(cls, value: object) -> object:
        """Normalize postgres:// and postgresql:// URLs (e.g. Render) to psycopg v3 driver."""
        if not isinstance(value, str):
            return value
        stripped = value.strip()
        if stripped.startswith("postgres://"):
            return "postgresql+psycopg://" + stripped[len("postgres://") :]
        if stripped.startswith("postgresql://"):
            return "postgresql+psycopg://" + stripped[len("postgresql://") :]
        return stripped

    @field_validator("jwt_algorithm")
    @classmethod
    def validate_jwt_algorithm(cls, value: str) -> str:
        allowed = {"HS256", "HS384", "HS512"}
        algo = value.strip().upper()
        if algo not in allowed:
            raise ValueError(f"JWT_ALGORITHM must be one of {sorted(allowed)}.")
        return algo

    @field_validator("jwt_secret_key")
    @classmethod
    def validate_secret_length(cls, value: str) -> str:
        if len(value) < 32:
            raise ValueError("JWT_SECRET_KEY must be at least 32 characters long.")
        return value

    def validate_production_security(self) -> None:
        """Fail fast if insecure defaults are active in staging or production."""
        if self.environment in {"staging", "production"}:
            insecure_markers = (
                "dev-only-",
                "replace-with-",
                "change_me",
                "changeme",
                "insecure",
            )
            jwt_lower = self.jwt_secret_key.strip().lower()
            if any(marker in jwt_lower for marker in insecure_markers):
                raise ValueError(
                    f"{self.environment.capitalize()} requires a unique, secure JWT_SECRET_KEY."
                )
            if self.debug:
                raise ValueError(f"DEBUG must be false in {self.environment}.")

            db_lower = self.database_url.strip().lower()
            if any(marker in db_lower for marker in ("change_me", "changeme", "sentinel_dev_password")):
                raise ValueError(
                    f"{self.environment.capitalize()} requires a secure DATABASE_URL credential."
                )
            if self.environment == "production" and db_lower.startswith("postgresql"):
                # Prevent running production app runtime with superuser or migrator roles
                from urllib.parse import urlparse

                parsed_db = urlparse(self.database_url.replace("postgresql+psycopg://", "postgresql://"))
                db_user = (parsed_db.username or "").strip().lower()
                if db_user in {"postgres", "rdsadmin", "cloudsqlsuperuser", "sentinel_migrator"}:
                    raise ValueError(
                        "Production DATABASE_URL must use the non-superuser runtime role (e.g. sentinel_app), not a superuser or migrator role."
                    )

            mig_lower = self.migration_database_url.strip().lower()
            if mig_lower and any(
                marker in mig_lower
                for marker in ("replace-with-", "change_me", "changeme", "sentinel_dev_password")
            ):
                raise ValueError(
                    f"{self.environment.capitalize()} requires a secure MIGRATION_DATABASE_URL credential."
                )

            redis_urls = {
                "REDIS_URL": self.redis_url.strip(),
                "CELERY_BROKER_URL": self.celery_broker_url.strip(),
                "CELERY_RESULT_BACKEND": self.celery_result_backend.strip(),
            }
            for field_name, r_url in redis_urls.items():
                r_low = r_url.lower()
                if any(marker in r_low for marker in ("replace-with-", "change_me", "changeme")):
                    raise ValueError(
                        f"{self.environment.capitalize()} requires a secure {field_name} credential."
                    )

            if self.environment == "production":
                from urllib.parse import parse_qs, urlparse

                rediss_flags = {k: v.lower().startswith("rediss://") for k, v in redis_urls.items()}
                if any(rediss_flags.values()) and not all(rediss_flags.values()):
                    raise ValueError(
                        "Production Redis TLS mismatch: REDIS_URL, CELERY_BROKER_URL, and CELERY_RESULT_BACKEND must all use rediss:// when TLS is enabled."
                    )
                if all(rediss_flags.values()):
                    global_reqs = self.redis_ssl_cert_reqs.strip().lower()
                    if global_reqs in {"none", "cert_none", "optional", "cert_optional"}:
                        raise ValueError(
                            "Production Redis TLS requires strict certificate verification (ssl_cert_reqs=required)."
                        )
                    for field_name, r_url in redis_urls.items():
                        q = parse_qs(urlparse(r_url).query)
                        req = (q.get("ssl_cert_reqs", [""])[0] or global_reqs or "required").strip().lower()
                        if req in {"none", "cert_none", "optional", "cert_optional"}:
                            raise ValueError(
                                f"{field_name} must enforce ssl_cert_reqs=required in production."
                            )
                        certfile = q.get("ssl_certfile", [""])[0] or self.redis_ssl_certfile.strip()
                        keyfile = q.get("ssl_keyfile", [""])[0] or self.redis_ssl_keyfile.strip()
                        if bool(certfile) != bool(keyfile):
                            raise ValueError(
                                f"{field_name} mTLS requires both ssl_certfile and ssl_keyfile."
                            )

            for field_name, secret_val in (
                ("GITHUB_WEBHOOK_SECRET", self.github_webhook_secret),
                ("GITHUB_CLIENT_SECRET", self.github_client_secret),
                ("GITHUB_TOKEN", self.github_token),
                ("LLM_API_KEY", self.llm_api_key),
            ):
                val_lower = secret_val.strip().lower()
                if val_lower and any(marker in val_lower for marker in insecure_markers):
                    raise ValueError(
                        f"{self.environment.capitalize()} requires a secure {field_name}."
                    )

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def storage_path(self) -> Path:
        return Path(self.storage_root).resolve()


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""
    settings = Settings()
    settings.validate_production_security()
    return settings
