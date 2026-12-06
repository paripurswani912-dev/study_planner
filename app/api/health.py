"""Health check endpoint verifying application and PostgreSQL readiness."""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db

health_bp = Blueprint("health", __name__)


@health_bp.get("/health")
def health_check():
    """Verify Flask readiness and PostgreSQL connectivity via SELECT 1."""
    env_name = current_app.config.get("APP_ENV", "unknown")
    try:
        db.session.execute(text("SELECT 1"))
    except SQLAlchemyError:
        current_app.logger.exception("Database health check failed.")
        return (
            jsonify(
                {
                    "status": "degraded",
                    "database": "unavailable",
                    "environment": env_name,
                }
            ),
            503,
        )

    return (
        jsonify(
            {
                "status": "ok",
                "database": "connected",
                "environment": env_name,
            }
        ),
        200,
    )
