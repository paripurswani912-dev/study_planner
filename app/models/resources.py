"""Phase 5 Resource Library model (links, Markdown notes, and cloud/local object metadata)."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.academics import StudyTrack, Subject, Topic
from app.models.user import utc_now

RESOURCE_TYPES = ("pdf", "document", "link", "note", "video")


class Resource(db.Model):
    """Learning resource item (URL, Markdown note, or stored PDF/document)."""

    __tablename__ = "resources"
    __table_args__ = (
        Index("ix_resources_user_track", "user_id", "track_id"),
        Index("ix_resources_user_subject", "user_id", "subject_id"),
        Index("ix_resources_user_updated", "user_id", "updated_at"),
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

    title: Mapped[str] = mapped_column(String(200), nullable=False)
    resource_type: Mapped[str] = mapped_column(
        String(24), nullable=False, default="link"
    )
    external_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    markdown_content: Mapped[str | None] = mapped_column(Text, nullable=True)

    storage_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    original_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    mime_type: Mapped[str | None] = mapped_column(String(128), nullable=True)
    file_size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    checksum_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)

    tags: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    is_favorite: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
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

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "track_id": str(self.track_id) if self.track_id else None,
            "track_slug": self.track.slug if self.track else None,
            "track_name": self.track.name if self.track else None,
            "subject_id": str(self.subject_id) if self.subject_id else None,
            "subject_name": self.subject.name if self.subject else None,
            "topic_id": str(self.topic_id) if self.topic_id else None,
            "topic_title": self.topic.title if self.topic else None,
            "title": self.title,
            "resource_type": self.resource_type,
            "external_url": self.external_url,
            "markdown_content": self.markdown_content,
            "has_file": bool(self.storage_key),
            "original_filename": self.original_filename,
            "mime_type": self.mime_type,
            "file_size_bytes": self.file_size_bytes,
            "checksum_sha256": self.checksum_sha256,
            "tags": self.tags or [],
            "is_favorite": self.is_favorite,
            "version": self.version or 1,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }
