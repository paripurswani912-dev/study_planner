"""Phase 0 tests for config separation, PostgreSQL URL normalization, and /api/v1/health."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from sqlalchemy.exc import OperationalError

from app import create_app
from app.config import normalize_postgres_url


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


def test_production_config_requires_valid_secrets(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SECRET_KEY", "change-me-in-local-env-only")
    monkeypatch.setenv(
        "DATABASE_URL", "postgresql+psycopg://user:pass@host:5432/prod_db"
    )
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        create_app("production")

    monkeypatch.setenv("SECRET_KEY", "a-strong-unique-production-secret-key-32b")
    monkeypatch.setenv("JWT_SECRET_KEY", "too-short")
    with pytest.raises(RuntimeError, match="JWT_SECRET_KEY"):
        create_app("production")

    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        create_app("production")

    monkeypatch.setenv("DATABASE_URL", "sqlite:///local.db")
    with pytest.raises(RuntimeError, match="PostgreSQL"):
        create_app("production")


def test_production_config_accepts_valid_postgres(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "a-strong-unique-production-secret-key-32b")
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgres://user:pass@host:5432/prod_db")
    prod_app = create_app("production")
    assert prod_app.config["APP_ENV"] == "production"
    assert prod_app.config["DEBUG"] is False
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
