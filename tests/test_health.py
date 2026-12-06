"""Phase 0 + Pre-Deployment tests for config separation, secret/storage enforcement, and /api/v1/health."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from sqlalchemy.exc import OperationalError

from app import create_app
from app.config import normalize_postgres_url

STRONG_APP_SECRET = "prod-app-secret-8f2a9c4b71e04d65a9c8f11e2b3d4e5f"
STRONG_JWT_SECRET = "prod-jwt-secret-1d9e4f6a20c84b1793e5d7a1c4f8b290"


def test_normalize_postgres_url_variants():
    assert (
        normalize_postgres_url("postgres://user:pass@host:5432/db")
        == "postgresql+psycopg://user:pass@host:5432/db"
    )
    assert (
        normalize_postgres_url("postgresql://user:pass@host:5432/db")
        == "postgresql+psycopg://user:pass@host:5432/db"
    )
    assert (
        normalize_postgres_url("postgresql+psycopg://user:pass@host:5432/db")
        == "postgresql+psycopg://user:pass@host:5432/db"
    )
    assert normalize_postgres_url(None) is None


def test_production_config_requires_valid_secrets_and_persistent_storage(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://user:pass@host:5432/prod_db")
    monkeypatch.setenv("STORAGE_BACKEND", "s3")
    monkeypatch.setenv("S3_BUCKET_NAME", "study-assets")
    monkeypatch.setenv("S3_ACCESS_KEY_ID", "ak-prod")
    monkeypatch.setenv("S3_SECRET_ACCESS_KEY", "sk-prod")

    # Reject placeholder / weak / short SECRET_KEY without echoing value
    weak_secret = "change-me-in-local-env-only-placeholder"
    monkeypatch.setenv("SECRET_KEY", weak_secret)
    monkeypatch.setenv("JWT_SECRET_KEY", STRONG_JWT_SECRET)
    with pytest.raises(RuntimeError, match="SECRET_KEY") as exc_info:
        create_app("production")
    assert weak_secret not in str(exc_info.value)

    monkeypatch.setenv("SECRET_KEY", "a" * 40)
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        create_app("production")

    # Reject missing, short, or identical JWT_SECRET_KEY (no silent fallback)
    monkeypatch.setenv("SECRET_KEY", STRONG_APP_SECRET)
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    with pytest.raises(RuntimeError, match="JWT_SECRET_KEY"):
        create_app("production")

    monkeypatch.setenv("JWT_SECRET_KEY", "too-short")
    with pytest.raises(RuntimeError, match="JWT_SECRET_KEY"):
        create_app("production")

    monkeypatch.setenv("JWT_SECRET_KEY", STRONG_APP_SECRET)
    with pytest.raises(RuntimeError, match="independent"):
        create_app("production")

    # Reject missing or non-Postgres DATABASE_URL
    monkeypatch.setenv("JWT_SECRET_KEY", STRONG_JWT_SECRET)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        create_app("production")

    monkeypatch.setenv("DATABASE_URL", "sqlite:///local.db")
    with pytest.raises(RuntimeError, match="PostgreSQL"):
        create_app("production")

    # Reject ephemeral STORAGE_BACKEND=local in production by default
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://user:pass@host:5432/prod_db")
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    monkeypatch.delenv("ALLOW_LOCAL_STORAGE_IN_PROD", raising=False)
    with pytest.raises(RuntimeError, match="STORAGE_BACKEND=s3"):
        create_app("production")

    # Allow temporary override only when explicit ALLOW_LOCAL_STORAGE_IN_PROD=true is set
    monkeypatch.setenv("ALLOW_LOCAL_STORAGE_IN_PROD", "true")
    staging_app = create_app("production")
    assert staging_app.config["STORAGE_BACKEND"] == "local"


def test_production_config_accepts_valid_postgres_and_s3(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", STRONG_APP_SECRET)
    monkeypatch.setenv("JWT_SECRET_KEY", STRONG_JWT_SECRET)
    monkeypatch.setenv("DATABASE_URL", "postgres://user:pass@host:5432/prod_db")
    monkeypatch.setenv("STORAGE_BACKEND", "s3")
    monkeypatch.setenv("S3_BUCKET_NAME", "study-assets")
    monkeypatch.setenv("S3_ACCESS_KEY_ID", "ak-prod")
    monkeypatch.setenv("S3_SECRET_ACCESS_KEY", "sk-prod")

    prod_app = create_app("production")
    assert prod_app.config["APP_ENV"] == "production"
    assert prod_app.config["DEBUG"] is False
    assert prod_app.config["STORAGE_BACKEND"] == "s3"
    assert (
        prod_app.config["SQLALCHEMY_DATABASE_URI"]
        == "postgresql+psycopg://user:pass@host:5432/prod_db"
    )


def test_health_endpoint_ok_when_db_responds(client):
    with patch("app.api.health.db.session.execute") as mock_execute:
        mock_execute.return_value = 1
        response = client.get("/api/v1/health")

    assert response.status_code == 200
    payload = response.get_json()
    assert payload == {
        "status": "ok",
        "database": "connected",
        "environment": "testing",
    }


def test_health_endpoint_degraded_when_db_unavailable(client):
    with patch(
        "app.api.health.db.session.execute",
        side_effect=OperationalError("SELECT 1", {}, Exception("connection refused")),
    ):
        response = client.get("/api/v1/health")

    assert response.status_code == 503
    payload = response.get_json()
    assert payload == {
        "status": "degraded",
        "database": "unavailable",
        "environment": "testing",
    }
