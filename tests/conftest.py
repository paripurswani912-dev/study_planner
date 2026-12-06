"""Pytest fixtures for Phase 0 application and configuration tests."""

from __future__ import annotations

import pytest

from app import create_app


@pytest.fixture()
def app():
    """Create a Flask application configured for testing."""
    application = create_app(
        "testing",
        config_overrides={
            "TESTING": True,
            "SECRET_KEY": "test-secret-key",
            "SQLALCHEMY_DATABASE_URI": "postgresql+psycopg://study_planner:study_planner_dev@localhost:5432/study_planner_test",
        },
    )
    return application


@pytest.fixture()
def client(app):
    """Return a Flask test client."""
    return app.test_client()
