"""Flask application factory."""

from __future__ import annotations

import os
from typing import Any

from dotenv import load_dotenv
from flask import Flask

from app.api import api_v1_bp
from app.config import CONFIG_MAP, BaseConfig
from app.extensions import db, migrate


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

    app.register_blueprint(api_v1_bp)
    return app
