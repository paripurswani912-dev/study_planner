"""Phase 2 academic and preparation models: tracks, subjects, topics, assessments, and GATE rotation."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.user import utc_now

DEFAULT_TRACKS = (
    {
        "slug": "gate",
        "name": "GATE Preparation",
        "color": "#3A405A",
        "target_hours_per_week": Decimal("20.00"),
    },
    {
        "slug": "college",
        "name": "College Academics",
        "color": "#AEC5EB",
        "target_hours_per_week": Decimal("12.00"),
    },
    {
        "slug": "ai_learning",
        "name": "AI Learning",
        "color": "#E9AFA3",
        "target_hours_per_week": Decimal("6.00"),
    },
    {
        "slug": "internship_prep",
        "name": "Internship Prep",
        "color": "#F9DEC9",
        "target_hours_per_week": Decimal("8.00"),
    },
    {
        "slug": "general",
        "name": "General",
        "color": "#685044",
        "target_hours_per_week": Decimal("0.00"),
    },
)

CONCEPT_STATUSES = ("not_started", "in_progress", "completed")
PYQ_STATUSES = ("not_started", "in_progress", "completed", "not_applicable")
REVISION_STATUSES = ("none", "due", "scheduled", "revised")
ASSESSMENT_TYPES = (
    "gate_mock",
    "gate_pyq_test",
    "college_exam",
    "college_assignment",
    "ai_project",
    "internship_oa",
    "internship_interview",
)
ASSESSMENT_STATUSES = ("upcoming", "in_progress", "completed", "missed")
SUBJECT_STATUSES = ("active", "completed", "archived")


def _to_float(val: Decimal | float | int | None) -> float | None:
    return float(val) if val is not None else None


class StudyTrack(db.Model):
    """Top-level learning pillar (GATE, College, AI Learning, Internship Prep, General)."""

    __tablename__ = "study_tracks"
    __table_args__ = (
        UniqueConstraint("user_id", "slug", name="uq_study_tracks_user_slug"),
        Index("ix_study_tracks_user_updated", "user_id", "updated_at"),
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
    slug: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    color: Mapped[str] = mapped_column(String(7), nullable=False, default="#3A405A")
    target_hours_per_week: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=Decimal("0.00")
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

    subjects: Mapped[list["Subject"]] = relationship(
        back_populates="track", lazy="select"
    )

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "slug": self.slug,
            "name": self.name,
            "color": self.color,
            "target_hours_per_week": _to_float(self.target_hours_per_week),
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }


class Subject(db.Model):
    """Subject, college course, AI domain, or internship prep category."""

    __tablename__ = "subjects"
    __table_args__ = (
        Index("ix_subjects_user_track", "user_id", "track_id"),
        Index("ix_subjects_user_updated", "user_id", "updated_at"),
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
    track_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("study_tracks.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    semester: Mapped[str | None] = mapped_column(String(32), nullable=True)
    credits: Mapped[Decimal | None] = mapped_column(Numeric(3, 1), nullable=True)
    weightage_marks: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    category: Mapped[str | None] = mapped_column(String(48), nullable=True)
    priority: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=2)
    target_hours: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active")
    metadata_json: Mapped[dict] = mapped_column(
        "metadata", JSONB, nullable=False, default=dict
    )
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

    track: Mapped["StudyTrack"] = relationship(back_populates="subjects")
    topics: Mapped[list["Topic"]] = relationship(
        back_populates="subject", lazy="select"
    )

    def compute_progress(self, active_topics: list["Topic"] | None = None) -> dict:
        """Compute independent concept, PYQ, weak-topic, and revision metrics."""
        topics = (
            active_topics
            if active_topics is not None
            else [t for t in self.topics if t.deleted_at is None]
        )
        total = len(topics)
        concept_done = sum(1 for t in topics if t.concept_status == "completed")
        pyq_applicable = [t for t in topics if t.pyq_status != "not_applicable"]
        pyq_done = sum(1 for t in pyq_applicable if t.pyq_status == "completed")
        weak_count = sum(1 for t in topics if t.is_weak)
        revision_due_count = sum(
            1 for t in topics if t.revision_status in ("due", "scheduled")
        )

        return {
            "topics_count": total,
            "concept_completed_count": concept_done,
            "concept_progress_pct": round((concept_done / total) * 100, 1) if total else 0.0,
            "pyq_applicable_count": len(pyq_applicable),
            "pyq_completed_count": pyq_done,
            "pyq_progress_pct": (
                round((pyq_done / len(pyq_applicable)) * 100, 1)
                if pyq_applicable
                else 0.0
            ),
            "weak_topics_count": weak_count,
            "revision_pending_count": revision_due_count,
        }

    def to_dict(self, include_progress: bool = True, active_topics: list["Topic"] | None = None) -> dict:
        payload = {
            "id": str(self.id),
            "track_id": str(self.track_id),
            "track_slug": self.track.slug if self.track else None,
            "name": self.name,
            "code": self.code,
            "semester": self.semester,
            "credits": _to_float(self.credits),
            "weightage_marks": _to_float(self.weightage_marks),
            "category": self.category,
            "priority": self.priority,
            "target_hours": _to_float(self.target_hours),
            "status": self.status,
            "metadata": self.metadata_json or {},
            "version": self.version or 1,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }
        if include_progress:
            payload["progress"] = self.compute_progress(active_topics=active_topics)
        return payload


class Topic(db.Model):
    """Syllabus unit or topic with independent concept, PYQ, revision, and confidence states."""

    __tablename__ = "topics"
    __table_args__ = (
        Index("ix_topics_user_subject", "user_id", "subject_id"),
        Index("ix_topics_user_updated", "user_id", "updated_at"),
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
    subject_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("subjects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    parent_topic_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("topics.id", ondelete="SET NULL"),
        nullable=True,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    estimated_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Independent Concept / Lecture Learning Tracking
    concept_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="not_started"
    )
    concept_completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Independent PYQ / Problem Completion Tracking
    pyq_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="not_started"
    )
    pyq_solved_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    pyq_target_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pyq_completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Independent User-Controlled Revision Tracking
    revision_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="none"
    )
    next_revision_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    last_revised_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    revision_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    # Mastery & Weakness Indicators
    confidence_level: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    is_weak: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # Practice Performance
    practice_accuracy_pct: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2), nullable=True
    )
    practice_attempts_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0
    )

    # Optional SM-2 Helper Metadata (nullable, never mandatory)
    ease_factor: Mapped[Decimal | None] = mapped_column(
        Numeric(4, 2), nullable=True
    )
    interval_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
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

    subject: Mapped["Subject"] = relationship(back_populates="topics")

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "subject_id": str(self.subject_id),
            "parent_topic_id": str(self.parent_topic_id) if self.parent_topic_id else None,
            "title": self.title,
            "sort_order": self.sort_order,
            "estimated_minutes": self.estimated_minutes,
            "notes": self.notes,
            "concept_status": self.concept_status,
            "concept_completed_at": (
                self.concept_completed_at.isoformat() if self.concept_completed_at else None
            ),
            "pyq_status": self.pyq_status,
            "pyq_solved_count": self.pyq_solved_count,
            "pyq_target_count": self.pyq_target_count,
            "pyq_completed_at": (
                self.pyq_completed_at.isoformat() if self.pyq_completed_at else None
            ),
            "revision_status": self.revision_status,
            "next_revision_date": (
                self.next_revision_date.isoformat() if self.next_revision_date else None
            ),
            "last_revised_at": (
                self.last_revised_at.isoformat() if self.last_revised_at else None
            ),
            "revision_count": self.revision_count,
            "confidence_level": self.confidence_level,
            "is_weak": self.is_weak,
            "practice_accuracy_pct": _to_float(self.practice_accuracy_pct),
            "practice_attempts_count": self.practice_attempts_count,
            "ease_factor": _to_float(self.ease_factor),
            "interval_days": self.interval_days,
            "version": self.version or 1,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }


class Assessment(db.Model):
    """GATE mocks/PYQ tests, college exams/assignments, AI projects, and internship OAs/interviews."""

    __tablename__ = "assessments"
    __table_args__ = (
        Index("ix_assessments_user_track", "user_id", "track_id"),
        Index("ix_assessments_user_due", "user_id", "due_at"),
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
    track_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("study_tracks.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    subject_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("subjects.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    assessment_type: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    scheduled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    due_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    score: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    max_score: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    accuracy_pct: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="upcoming")
    analysis_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict] = mapped_column(
        "metadata", JSONB, nullable=False, default=dict
    )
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

    track: Mapped["StudyTrack"] = relationship()
    subject: Mapped["Subject | None"] = relationship()

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "track_id": str(self.track_id),
            "track_slug": self.track.slug if self.track else None,
            "subject_id": str(self.subject_id) if self.subject_id else None,
            "subject_name": self.subject.name if self.subject else None,
            "assessment_type": self.assessment_type,
            "title": self.title,
            "scheduled_at": self.scheduled_at.isoformat() if self.scheduled_at else None,
            "due_at": self.due_at.isoformat() if self.due_at else None,
            "score": _to_float(self.score),
            "max_score": _to_float(self.max_score),
            "accuracy_pct": _to_float(self.accuracy_pct),
            "status": self.status,
            "analysis_notes": self.analysis_notes,
            "metadata": self.metadata_json or {},
            "version": self.version or 1,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }


class GateRotationSetting(db.Model):
    """Editable GATE subject rotation configuration with Mathematics as daily anchor."""

    __tablename__ = "gate_rotation_settings"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    anchor_subject_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("subjects.id", ondelete="SET NULL"),
        nullable=True,
    )
    anchor_daily_minutes: Mapped[int] = mapped_column(
        Integer, nullable=False, default=60
    )
    rotation_order: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    current_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    anchor_subject: Mapped["Subject | None"] = relationship()
