"""Phase 7 offline sync mutation log model & automatic optimistic version listeners."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    event,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db
from app.models.academics import Assessment, Subject, Topic
from app.models.planning import DailyPlan, ScheduleBlock, Task
from app.models.resources import Resource
from app.models.tracking import StudySession
from app.models.user import utc_now

SYNC_ENTITY_TYPES = (
    "subject",
    "topic",
    "task",
    "daily_plan",
    "schedule_block",
    "study_session",
    "resource",
)


class SyncMutationLog(db.Model):
    """Idempotency and conflict-audit ledger for queued offline outbox mutations."""

    __tablename__ = "sync_mutation_log"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "client_mutation_id",
            name="uq_sync_mutation_user_client_id",
        ),
        Index("ix_sync_mutation_user_created", "user_id", "created_at"),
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
    client_mutation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    device_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    operation: Mapped[str] = mapped_column(String(16), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    base_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    conflict_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "client_mutation_id": str(self.client_mutation_id),
            "device_id": str(self.device_id) if self.device_id else None,
            "entity_type": self.entity_type,
            "entity_id": str(self.entity_id),
            "operation": self.operation,
            "base_version": self.base_version,
            "status": self.status,
            "conflict_reason": self.conflict_reason,
            "created_at": self.created_at.isoformat(),
        }


def _bump_sync_version(mapper, connection, target) -> None:
    """Increment record version automatically on every ORM update."""
    target.version = (target.version or 1) + 1


for _sync_model in (
    Assessment,
    Subject,
    Topic,
    Task,
    DailyPlan,
    ScheduleBlock,
    StudySession,
    Resource,
):
    event.listen(_sync_model, "before_update", _bump_sync_version)
