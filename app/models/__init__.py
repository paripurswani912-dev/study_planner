"""Database models registry for SQLAlchemy and Alembic discovery."""

from app.models.academics import (
    Assessment,
    GateRotationSetting,
    StudyTrack,
    Subject,
    Topic,
)
from app.models.planning import DailyPlan, ScheduleBlock, StudyPattern, Task
from app.models.resources import Resource
from app.models.sync import SyncMutationLog
from app.models.tracking import RevisionLog, StudySession
from app.models.user import User, UserSession

__all__ = [
    "Assessment",
    "DailyPlan",
    "GateRotationSetting",
    "Resource",
    "RevisionLog",
    "ScheduleBlock",
    "StudyPattern",
    "StudySession",
    "StudyTrack",
    "Subject",
    "SyncMutationLog",
    "Task",
    "Topic",
    "User",
    "UserSession",
]
