"""Database models registry for SQLAlchemy and Alembic discovery."""

from app.models.academics import (
    Assessment,
    GateRotationSetting,
    StudyTrack,
    Subject,
    Topic,
)
from app.models.user import User, UserSession

__all__ = [
    "Assessment",
    "GateRotationSetting",
    "StudyTrack",
    "Subject",
    "Topic",
    "User",
    "UserSession",
]
