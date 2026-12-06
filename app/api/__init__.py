"""API v1 blueprint registration."""

from flask import Blueprint

from app.api.academics import academics_bp
from app.api.analytics import analytics_bp
from app.api.auth import auth_bp
from app.api.health import health_bp
from app.api.planning import planning_bp
from app.api.resources import resources_bp
from app.api.sync import sync_bp
from app.api.tracking import tracking_bp

api_v1_bp = Blueprint("api_v1", __name__, url_prefix="/api/v1")
api_v1_bp.register_blueprint(health_bp)
api_v1_bp.register_blueprint(auth_bp)
api_v1_bp.register_blueprint(academics_bp)
api_v1_bp.register_blueprint(planning_bp)
api_v1_bp.register_blueprint(tracking_bp)
api_v1_bp.register_blueprint(analytics_bp)
api_v1_bp.register_blueprint(resources_bp)
api_v1_bp.register_blueprint(sync_bp)
