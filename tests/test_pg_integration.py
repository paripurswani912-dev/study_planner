"""Live PostgreSQL integration tests for Phase 0."""

from __future__ import annotations

import os

import pytest
from sqlalchemy import text

from app import create_app
from app.extensions import db

RUN_PG_TESTS = os.getenv("RUN_PG_INTEGRATION_TESTS") == "1"


@pytest.mark.skipif(
    not RUN_PG_TESTS,
    reason="Set RUN_PG_INTEGRATION_TESTS=1 to run against live PostgreSQL.",
)
def test_live_postgres_health_endpoint():
    """Verify /api/v1/health returns HTTP 200 against a live PostgreSQL instance."""
    app = create_app("testing")
    client = app.test_client()

    with app.app_context():
        result = db.session.execute(text("SELECT 1")).scalar_one()
        assert result == 1

    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.get_json() == {
        "status": "ok",
        "database": "connected",
        "environment": "testing",
    }
