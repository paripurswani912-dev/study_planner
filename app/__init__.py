"""Flask application factory."""

from __future__ import annotations

import os
from typing import Any

from dotenv import load_dotenv
from flask import Flask

import app.models  # noqa: F401 - Ensure SQLAlchemy models are registered for Alembic.
from app.api import api_v1_bp
from app.config import CONFIG_MAP, BaseConfig
from app.extensions import db, limiter, migrate
from app.web import web_bp


def create_app(
    config_name: str | None = None,
    config_overrides: dict[str, Any] | None = None,
) -> Flask:
    """Create and configure a Flask application instance."""
    env_key = (config_name or os.getenv("APP_ENV", "development")).lower()
    if env_key != "production":
        # Load local .env only for development/testing; production uses real env vars.
        load_dotenv()
        env_key = (config_name or os.getenv("APP_ENV", "development")).lower()

    if env_key not in CONFIG_MAP:
        raise ValueError(
            f"Unsupported APP_ENV '{env_key}'. Expected one of: {', '.join(CONFIG_MAP)}"
        )

    config_cls: type[BaseConfig] = CONFIG_MAP[env_key]
    config_values = config_cls.to_dict()
    if config_overrides:
        config_values.update(config_overrides)

    config_cls.validate(config_values)

    app = Flask(__name__)
    app.config.update(config_values)

    db.init_app(app)
    migrate.init_app(app, db)
    limiter.init_app(app)

    app.register_blueprint(api_v1_bp)
    app.register_blueprint(web_bp)

    @app.after_request
    def apply_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault(
            "Referrer-Policy", "strict-origin-when-cross-origin"
        )
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; "
            "script-src 'self'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; "
            "font-src 'self' data:; "
            "connect-src 'self'; "
            "frame-ancestors 'self';",
        )
        return response

    return app
