"""Database models registry for SQLAlchemy and Alembic discovery."""

from app.models.academics import (
    Assessment,
    GateRotationSetting,
    StudyTrack,
    Subject,
    Topic,
)
from app.models.planning import DailyPlan, ScheduleBlock, StudyPattern, Task
from app.models.user import User, UserSession

__all__ = [
    "Assessment",
    "DailyPlan",
    "GateRotationSetting",
    "ScheduleBlock",
    "StudyPattern",
    "StudyTrack",
    "Subject",
    "Task",
    "Topic",
    "User",
    "UserSession",
]
