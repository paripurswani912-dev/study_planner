"""Phase 3 planning models: tasks, study patterns, daily plans, and schedule blocks."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.academics import StudyTrack, Subject, Topic
from app.models.user import utc_now

DAY_PROFILES = ("vacation", "college", "weekend", "internship", "examination")
ENERGY_LEVELS = ("high", "medium", "low")
TASK_STATUSES = ("todo", "in_progress", "done", "cancelled")
BLOCK_KINDS = (
    "fixed_commitment",
    "flexible_window",
    "planned_study",
    "revision",
    "exam",
    "break",
)
BLOCK_STATUSES = ("planned", "completed", "skipped")


class StudyPattern(db.Model):
    """Editable daily/weekly study pattern template tied to a day profile."""

    __tablename__ = "study_patterns"
    __table_args__ = (Index("ix_study_patterns_user_profile", "user_id", "day_profile"),)

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    day_profile: Mapped[str] = mapped_column(
        String(24), nullable=False, default="college"
    )
    target_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=240)
    template_slots: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "name": self.name,
            "day_profile": self.day_profile,
            "target_minutes": self.target_minutes,
            "template_slots": self.template_slots or [],
            "is_active": self.is_active,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }


class Task(db.Model):
    """Unscheduled pending/backlog task kept strictly separate from schedule_blocks."""

    __tablename__ = "tasks"
    __table_args__ = (
        Index("ix_tasks_user_status_due", "user_id", "status", "due_at"),
        Index("ix_tasks_user_updated", "user_id", "updated_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    track_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("study_tracks.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    subject_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("subjects.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    topic_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("topics.id", ondelete="SET NULL"),
        nullable=True,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    category: Mapped[str | None] = mapped_column(String(48), nullable=True)
    priority: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=2)
    energy_level: Mapped[str] = mapped_column(
        String(16), nullable=False, default="medium"
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="todo")
    due_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    estimated_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    tags: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    track: Mapped[StudyTrack | None] = relationship()
    subject: Mapped[Subject | None] = relationship()
    topic: Mapped[Topic | None] = relationship()

    def to_dict(self, scheduled_blocks_count: int = 0) -> dict:
        return {
            "id": str(self.id),
            "track_id": str(self.track_id) if self.track_id else None,
            "track_slug": self.track.slug if self.track else None,
            "track_name": self.track.name if self.track else None,
            "track_color": self.track.color if self.track else None,
            "subject_id": str(self.subject_id) if self.subject_id else None,
            "subject_name": self.subject.name if self.subject else None,
            "topic_id": str(self.topic_id) if self.topic_id else None,
            "topic_title": self.topic.title if self.topic else None,
            "title": self.title,
            "description": self.description,
            "category": self.category,
            "priority": self.priority,
            "energy_level": self.energy_level,
            "status": self.status,
            "due_at": self.due_at.isoformat() if self.due_at else None,
            "estimated_minutes": self.estimated_minutes,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "tags": self.tags or [],
            "scheduled_blocks_count": scheduled_blocks_count,
            "is_scheduled": scheduled_blocks_count > 0,
            "version": self.version or 1,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }


class DailyPlan(db.Model):
    """Per-date planning container supporting Day Profiles and evening reflections."""

    __tablename__ = "daily_plans"
    __table_args__ = (
        UniqueConstraint("user_id", "plan_date", name="uq_daily_plans_user_date"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    plan_date: Mapped[date] = mapped_column(Date, nullable=False)
    day_profile: Mapped[str] = mapped_column(
        String(24), nullable=False, default="college"
    )
    pattern_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("study_patterns.id", ondelete="SET NULL"),
        nullable=True,
    )
    daily_goal_minutes: Mapped[int] = mapped_column(
        Integer, nullable=False, default=240
    )
    anchor_note: Mapped[str | None] = mapped_column(String(200), nullable=True)
    top_priorities: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    reflection_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    mood_energy: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    pattern: Mapped[StudyPattern | None] = relationship()

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "plan_date": self.plan_date.isoformat(),
            "day_profile": self.day_profile,
            "pattern_id": str(self.pattern_id) if self.pattern_id else None,
            "daily_goal_minutes": self.daily_goal_minutes,
            "anchor_note": self.anchor_note,
            "top_priorities": self.top_priorities or [],
            "reflection_notes": self.reflection_notes,
            "mood_energy": self.mood_energy,
            "version": self.version or 1,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }


class ScheduleBlock(db.Model):
    """Explicit time-boxed calendar or daily-planner interval."""

    __tablename__ = "schedule_blocks"
    __table_args__ = (
        CheckConstraint("end_at > start_at", name="ck_schedule_blocks_end_after_start"),
        Index("ix_schedule_blocks_user_range", "user_id", "start_at", "end_at"),
        Index("ix_schedule_blocks_task", "task_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    daily_plan_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("daily_plans.id", ondelete="SET NULL"),
        nullable=True,
    )
    track_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("study_tracks.id", ondelete="SET NULL"),
        nullable=True,
    )
    subject_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("subjects.id", ondelete="SET NULL"),
        nullable=True,
    )
    topic_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("topics.id", ondelete="SET NULL"),
        nullable=True,
    )
    task_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tasks.id", ondelete="SET NULL"),
        nullable=True,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    block_kind: Mapped[str] = mapped_column(
        String(24), nullable=False, default="planned_study"
    )
    is_fixed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    energy_level: Mapped[str] = mapped_column(
        String(16), nullable=False, default="medium"
    )
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="planned")
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    track: Mapped[StudyTrack | None] = relationship()
    subject: Mapped[Subject | None] = relationship()
    task: Mapped[Task | None] = relationship()

    @property
    def duration_minutes(self) -> int:
        return max(0, int((self.end_at - self.start_at).total_seconds() // 60))

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "daily_plan_id": str(self.daily_plan_id) if self.daily_plan_id else None,
            "track_id": str(self.track_id) if self.track_id else None,
            "track_slug": self.track.slug if self.track else None,
            "track_color": self.track.color if self.track else None,
            "subject_id": str(self.subject_id) if self.subject_id else None,
            "subject_name": self.subject.name if self.subject else None,
            "topic_id": str(self.topic_id) if self.topic_id else None,
            "task_id": str(self.task_id) if self.task_id else None,
            "title": self.title,
            "block_kind": self.block_kind,
            "is_fixed": self.is_fixed,
            "energy_level": self.energy_level,
            "start_at": self.start_at.isoformat(),
            "end_at": self.end_at.isoformat(),
            "duration_minutes": self.duration_minutes,
            "status": self.status,
            "version": self.version or 1,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }
