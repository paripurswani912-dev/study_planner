"""Environment-specific Flask application configurations."""

from __future__ import annotations

import os
from typing import Any


def normalize_postgres_url(raw_url: str | None) -> str | None:
    """Normalize PostgreSQL URLs to use the psycopg v3 SQLAlchemy dialect."""
    if not raw_url:
        return None
    if raw_url.startswith("postgres://"):
        return "postgresql+psycopg://" + raw_url[len("postgres://") :]
    if raw_url.startswith("postgresql://"):
        return "postgresql+psycopg://" + raw_url[len("postgresql://") :]
    return raw_url


def _parse_bool(raw: str | None, default: bool) -> bool:
    """Parse boolean environment flags cleanly."""
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


class BaseConfig:
    """Shared defaults across all application environments."""

    APP_ENV = "base"
    DEBUG = False
    TESTING = False
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
        "connect_args": {"connect_timeout": 5},
    }
    JSON_SORT_KEYS = False
    JWT_ACCESS_EXPIRES_MINUTES = 15
    REFRESH_TOKEN_EXPIRES_DAYS = 30
    REFRESH_COOKIE_NAME = "sp_refresh_token"
    COOKIE_SAMESITE = "Lax"
    COOKIE_SECURE = False
    RATELIMIT_ENABLED = True
    RATELIMIT_STORAGE_URI = "memory://"

    @classmethod
    def to_dict(cls) -> dict[str, Any]:
        """Build runtime configuration values from current environment variables."""
        secret_key = os.getenv("SECRET_KEY", "dev-only-insecure-key")
        return {
            "APP_ENV": cls.APP_ENV,
            "DEBUG": cls.DEBUG,
            "TESTING": cls.TESTING,
            "SECRET_KEY": secret_key,
            "JWT_SECRET_KEY": os.getenv("JWT_SECRET_KEY", secret_key),
            "JWT_ACCESS_EXPIRES_MINUTES": int(
                os.getenv("JWT_ACCESS_EXPIRES_MINUTES", cls.JWT_ACCESS_EXPIRES_MINUTES)
            ),
            "REFRESH_TOKEN_EXPIRES_DAYS": int(
                os.getenv("REFRESH_TOKEN_EXPIRES_DAYS", cls.REFRESH_TOKEN_EXPIRES_DAYS)
            ),
            "REFRESH_COOKIE_NAME": cls.REFRESH_COOKIE_NAME,
            "COOKIE_SAMESITE": cls.COOKIE_SAMESITE,
            "COOKIE_SECURE": cls.COOKIE_SECURE,
            "ALLOW_REGISTRATION": _parse_bool(os.getenv("ALLOW_REGISTRATION"), True),
            "RATELIMIT_ENABLED": cls.RATELIMIT_ENABLED,
            "RATELIMIT_STORAGE_URI": os.getenv(
                "RATELIMIT_STORAGE_URI", cls.RATELIMIT_STORAGE_URI
            ),
            "SQLALCHEMY_TRACK_MODIFICATIONS": cls.SQLALCHEMY_TRACK_MODIFICATIONS,
            "SQLALCHEMY_ENGINE_OPTIONS": cls.SQLALCHEMY_ENGINE_OPTIONS,
            "JSON_SORT_KEYS": cls.JSON_SORT_KEYS,
            "MAX_CONTENT_LENGTH": 16 * 1024 * 1024,
            "STORAGE_BACKEND": os.getenv("STORAGE_BACKEND", "local"),
            "UPLOAD_LOCAL_DIR": os.getenv("UPLOAD_LOCAL_DIR", "instance/local_uploads"),
            "S3_BUCKET_NAME": os.getenv("S3_BUCKET_NAME"),
            "S3_REGION": os.getenv("S3_REGION", "auto"),
            "S3_ENDPOINT_URL": os.getenv("S3_ENDPOINT_URL"),
            "S3_ACCESS_KEY_ID": os.getenv("S3_ACCESS_KEY_ID"),
            "S3_SECRET_ACCESS_KEY": os.getenv("S3_SECRET_ACCESS_KEY"),
            "S3_KEY_PREFIX": os.getenv("S3_KEY_PREFIX", "resources"),
        }

    @classmethod
    def validate(cls, config_values: dict[str, Any]) -> None:
        """Hook for environment-specific startup validation."""


class DevelopmentConfig(BaseConfig):
    """Local development configuration backed by PostgreSQL."""

    APP_ENV = "development"
    DEBUG = True

    @classmethod
    def to_dict(cls) -> dict[str, Any]:
        values = super().to_dict()
        values["SQLALCHEMY_DATABASE_URI"] = normalize_postgres_url(
            os.getenv(
                "DATABASE_URL",
                "postgresql+psycopg://study_planner:study_planner_dev@localhost:5432/study_planner_dev",
            )
        )
        return values


class TestingConfig(BaseConfig):
    """Automated test suite configuration."""

    APP_ENV = "testing"
    TESTING = True
    RATELIMIT_ENABLED = False

    @classmethod
    def to_dict(cls) -> dict[str, Any]:
        values = super().to_dict()
        values["SQLALCHEMY_DATABASE_URI"] = normalize_postgres_url(
            os.getenv(
                "TEST_DATABASE_URL",
                "postgresql+psycopg://study_planner:study_planner_dev@localhost:5432/study_planner_test",
            )
        )
        return values


class ProductionConfig(BaseConfig):
    """Production configuration requiring explicit environment secrets."""

    APP_ENV = "production"
    COOKIE_SECURE = True

    @classmethod
    def to_dict(cls) -> dict[str, Any]:
        values = super().to_dict()
        secret_key = os.getenv("SECRET_KEY")
        values["SECRET_KEY"] = secret_key
        values["JWT_SECRET_KEY"] = os.getenv("JWT_SECRET_KEY", secret_key)
        values["ALLOW_REGISTRATION"] = _parse_bool(
            os.getenv("ALLOW_REGISTRATION"), False
        )
        values["SQLALCHEMY_DATABASE_URI"] = normalize_postgres_url(
            os.getenv("DATABASE_URL")
        )
        return values

    @classmethod
    def validate(cls, config_values: dict[str, Any]) -> None:
        """Fail fast if required production credentials are missing or unsafe."""
        secret_key = config_values.get("SECRET_KEY")
        if not secret_key or secret_key.startswith("change-me") or secret_key.startswith("dev-only"):
            raise RuntimeError("SECRET_KEY must be set to a strong value in production.")
        jwt_secret = config_values.get("JWT_SECRET_KEY")
        if (
            not jwt_secret
            or jwt_secret.startswith("change-me")
            or jwt_secret.startswith("dev-only")
            or len(jwt_secret.encode("utf-8")) < 32
        ):
            raise RuntimeError(
                "JWT_SECRET_KEY must be set to a strong value (>=32 bytes) in production."
            )
        db_uri = config_values.get("SQLALCHEMY_DATABASE_URI")
        if not db_uri:
            raise RuntimeError("DATABASE_URL must be set in production.")
        if not db_uri.startswith("postgresql+psycopg://"):
            raise RuntimeError("Production DATABASE_URL must target PostgreSQL.")
        if (config_values.get("STORAGE_BACKEND") or "local").strip().lower() == "s3":
            for required_key in (
                "S3_BUCKET_NAME",
                "S3_ACCESS_KEY_ID",
                "S3_SECRET_ACCESS_KEY",
            ):
                if not config_values.get(required_key):
                    raise RuntimeError(
                        f"{required_key} must be set when STORAGE_BACKEND=s3 in production."
                    )


CONFIG_MAP: dict[str, type[BaseConfig]] = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}
