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

    @classmethod
    def to_dict(cls) -> dict[str, Any]:
        """Build runtime configuration values from current environment variables."""
        return {
            "APP_ENV": cls.APP_ENV,
            "DEBUG": cls.DEBUG,
            "TESTING": cls.TESTING,
            "SECRET_KEY": os.getenv("SECRET_KEY", "dev-only-insecure-key"),
            "SQLALCHEMY_TRACK_MODIFICATIONS": cls.SQLALCHEMY_TRACK_MODIFICATIONS,
            "SQLALCHEMY_ENGINE_OPTIONS": cls.SQLALCHEMY_ENGINE_OPTIONS,
            "JSON_SORT_KEYS": cls.JSON_SORT_KEYS,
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

    @classmethod
    def to_dict(cls) -> dict[str, Any]:
        values = super().to_dict()
        values["SECRET_KEY"] = os.getenv("SECRET_KEY")
        values["SQLALCHEMY_DATABASE_URI"] = normalize_postgres_url(os.getenv("DATABASE_URL"))
        return values

    @classmethod
    def validate(cls, config_values: dict[str, Any]) -> None:
        """Fail fast if required production credentials are missing or unsafe."""
        secret_key = config_values.get("SECRET_KEY")
        if not secret_key or secret_key == "change-me-in-local-env-only":
            raise RuntimeError("SECRET_KEY must be set to a strong value in production.")
        db_uri = config_values.get("SQLALCHEMY_DATABASE_URI")
        if not db_uri:
            raise RuntimeError("DATABASE_URL must be set in production.")
        if not db_uri.startswith("postgresql+psycopg://"):
            raise RuntimeError("Production DATABASE_URL must target PostgreSQL.")


CONFIG_MAP: dict[str, type[BaseConfig]] = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}
