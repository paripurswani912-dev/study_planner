"""Phase 4 models: server-persisted study sessions (timer + history) and user-controlled revision logs."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from sqlalchemy import (
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.academics import StudyTrack, Subject, Topic
from app.models.planning import ScheduleBlock, Task
from app.models.user import utc_now

SESSION_MODES = ("stopwatch", "countdown", "manual")
SESSION_STATUSES = ("running", "paused", "completed", "abandoned")


class StudySession(db.Model):
    """Server-persisted study session supporting synced stopwatch/countdown timers and history."""

    __tablename__ = "study_sessions"
    __table_args__ = (
        Index("ix_study_sessions_user_started", "user_id", "started_at"),
        Index("ix_study_sessions_user_status", "user_id", "status"),
        Index(
            "uq_study_sessions_one_active_per_user",
            "user_id",
            unique=True,
            postgresql_where=text("status IN ('running', 'paused') AND deleted_at IS NULL"),
        ),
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
        index=True,
    )
    task_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tasks.id", ondelete="SET NULL"),
        nullable=True,
    )
    schedule_block_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("schedule_blocks.id", ondelete="SET NULL"),
        nullable=True,
    )

    mode: Mapped[str] = mapped_column(String(16), nullable=False, default="stopwatch")
    planned_duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    actual_duration_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    paused_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="running")

    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    last_state_changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    ended_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    focus_rating: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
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

    track: Mapped["StudyTrack | None"] = relationship()
    subject: Mapped["Subject | None"] = relationship()
    topic: Mapped["Topic | None"] = relationship()
    task: Mapped["Task | None"] = relationship()
    schedule_block: Mapped["ScheduleBlock | None"] = relationship()

    def effective_elapsed_seconds(self, at_time: datetime | None = None) -> int:
        """Compute exact elapsed active study seconds including live running delta."""
        base = self.actual_duration_seconds or 0
        if self.status == "running":
            ref = at_time or utc_now()
            delta = int((ref - self.last_state_changed_at).total_seconds())
            return max(0, base + max(0, delta))
        return max(0, base)

    def to_dict(self, at_time: datetime | None = None) -> dict:
        ref = at_time or utc_now()
        elapsed = self.effective_elapsed_seconds(ref)
        remaining = (
            max(0, (self.planned_duration_seconds or 0) - elapsed)
            if self.mode == "countdown" and self.planned_duration_seconds
            else None
        )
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
            "task_id": str(self.task_id) if self.task_id else None,
            "task_title": self.task.title if self.task else None,
            "schedule_block_id": (
                str(self.schedule_block_id) if self.schedule_block_id else None
            ),
            "mode": self.mode,
            "status": self.status,
            "planned_duration_seconds": self.planned_duration_seconds,
            "actual_duration_seconds": self.actual_duration_seconds,
            "effective_elapsed_seconds": elapsed,
            "remaining_seconds": remaining,
            "paused_seconds": self.paused_seconds,
            "started_at": self.started_at.isoformat(),
            "last_state_changed_at": self.last_state_changed_at.isoformat(),
            "ended_at": self.ended_at.isoformat() if self.ended_at else None,
            "notes": self.notes,
            "focus_rating": self.focus_rating,
            "version": self.version or 1,
            "server_now": ref.isoformat(),
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }


class RevisionLog(db.Model):
    """User-controlled revision event log tied to a syllabus Topic."""

    __tablename__ = "revision_logs"
    __table_args__ = (
        Index("ix_revision_logs_user_reviewed", "user_id", "reviewed_at"),
        Index("ix_revision_logs_topic", "topic_id", "reviewed_at"),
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
    topic_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("topics.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    subject_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("subjects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    reviewed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    confidence_after: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    next_revision_date_set: Mapped[date | None] = mapped_column(Date, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    topic: Mapped["Topic"] = relationship()
    subject: Mapped["Subject"] = relationship()

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "topic_id": str(self.topic_id),
            "topic_title": self.topic.title if self.topic else None,
            "subject_id": str(self.subject_id),
            "subject_name": self.subject.name if self.subject else None,
            "track_slug": (
                self.subject.track.slug
                if self.subject and self.subject.track
                else None
            ),
            "reviewed_at": self.reviewed_at.isoformat(),
            "duration_seconds": self.duration_seconds,
            "confidence_after": self.confidence_after,
            "next_revision_date_set": (
                self.next_revision_date_set.isoformat()
                if self.next_revision_date_set
                else None
            ),
            "notes": self.notes,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }
