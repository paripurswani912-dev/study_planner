"""Academic tracks seeding, validation helpers, and GATE rotation logic."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation

from app.extensions import db
from app.models.academics import (
    DEFAULT_TRACKS,
    GateRotationSetting,
    StudyTrack,
    Subject,
    Topic,
)


def ensure_default_tracks(user_id: uuid.UUID) -> list[StudyTrack]:
    """Ensure the user has the core learning tracks seeded."""
    existing = (
        StudyTrack.query.filter_by(user_id=user_id, deleted_at=None)
        .order_by(StudyTrack.created_at.asc())
        .all()
    )
    existing_slugs = {t.slug for t in existing}
    created = False

    for spec in DEFAULT_TRACKS:
        if spec["slug"] not in existing_slugs:
            track = StudyTrack(
                user_id=user_id,
                slug=spec["slug"],
                name=spec["name"],
                color=spec["color"],
                target_hours_per_week=spec["target_hours_per_week"],
            )
            db.session.add(track)
            existing.append(track)
            created = True

    if created:
        db.session.commit()

    order_map = {spec["slug"]: idx for idx, spec in enumerate(DEFAULT_TRACKS)}
    existing.sort(key=lambda t: order_map.get(t.slug, 99))
    return existing


def parse_uuid(value: object, field_name: str) -> uuid.UUID:
    """Parse UUID string or raise ValueError with clean field context."""
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError) as exc:
        raise ValueError(f"{field_name} must be a valid UUID.") from exc


def parse_decimal(
    value: object,
    field_name: str,
    *,
    min_value: float | None = None,
    max_value: float | None = None,
) -> Decimal | None:
    """Parse optional numeric field into Decimal with optional range bounds."""
    if value is None or value == "":
        return None
    try:
        dec = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"{field_name} must be a valid number.") from exc
    if min_value is not None and dec < Decimal(str(min_value)):
        raise ValueError(f"{field_name} must be >= {min_value}.")
    if max_value is not None and dec > Decimal(str(max_value)):
        raise ValueError(f"{field_name} must be <= {max_value}.")
    return dec


def parse_int(
    value: object,
    field_name: str,
    *,
    min_value: int | None = None,
    max_value: int | None = None,
) -> int | None:
    """Parse optional integer field with optional range bounds."""
    if value is None or value == "":
        return None
    try:
        num = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field_name} must be an integer.") from exc
    if min_value is not None and num < min_value:
        raise ValueError(f"{field_name} must be >= {min_value}.")
    if max_value is not None and num > max_value:
        raise ValueError(f"{field_name} must be <= {max_value}.")
    return num


def parse_iso_date(value: object, field_name: str) -> date | None:
    """Parse optional ISO-8601 YYYY-MM-DD date string."""
    if value is None or value == "":
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError as exc:
        raise ValueError(f"{field_name} must be YYYY-MM-DD.") from exc


def parse_iso_datetime(value: object, field_name: str) -> datetime | None:
    """Parse optional ISO-8601 timestamp, assuming UTC if naive."""
    if value is None or value == "":
        return None
    try:
        raw = str(value).replace("Z", "+00:00")
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError as exc:
        raise ValueError(f"{field_name} must be a valid ISO-8601 datetime.") from exc


def build_gate_rotation_payload(user_id: uuid.UUID) -> dict:
    """Load GATE rotation settings and resolve valid anchor/rotating subjects."""
    gate_track = StudyTrack.query.filter_by(
        user_id=user_id, slug="gate", deleted_at=None
    ).first()
    if not gate_track:
        ensure_default_tracks(user_id)
        gate_track = StudyTrack.query.filter_by(
            user_id=user_id, slug="gate", deleted_at=None
        ).first()

    gate_subjects = (
        Subject.query.filter_by(
            user_id=user_id, track_id=gate_track.id, deleted_at=None
        )
        .order_by(Subject.priority.desc(), Subject.name.asc())
        .all()
        if gate_track
        else []
    )
    subject_map = {str(s.id): s for s in gate_subjects}

    setting = GateRotationSetting.query.filter_by(user_id=user_id).first()
    if not setting:
        setting = GateRotationSetting(user_id=user_id, rotation_order=[], current_index=0)
        db.session.add(setting)
        db.session.commit()

    # Keep only valid active GATE subject IDs in rotation_order
    clean_order = [sid for sid in (setting.rotation_order or []) if sid in subject_map]
    rotation_subjects = [subject_map[sid].to_dict(include_progress=False) for sid in clean_order]

    anchor_subject = None
    if setting.anchor_subject_id and str(setting.anchor_subject_id) in subject_map:
        anchor_subject = subject_map[str(setting.anchor_subject_id)].to_dict(
            include_progress=False
        )

    idx = setting.current_index % len(clean_order) if clean_order else 0
    current_subject = rotation_subjects[idx] if rotation_subjects else None
    next_subject = (
        rotation_subjects[(idx + 1) % len(rotation_subjects)]
        if len(rotation_subjects) > 1
        else current_subject
    )

    return {
        "anchor_subject_id": anchor_subject["id"] if anchor_subject else None,
        "anchor_subject": anchor_subject,
        "anchor_daily_minutes": setting.anchor_daily_minutes,
        "rotation_order": clean_order,
        "rotation_subjects": rotation_subjects,
        "current_index": idx,
        "current_subject": current_subject,
        "next_subject": next_subject,
        "available_subjects": [
            s.to_dict(include_progress=False) for s in gate_subjects
        ],
    }


def group_topics_by_subject(
    user_id: uuid.UUID, subject_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[Topic]]:
    """Fetch active topics for multiple subjects in one query to avoid N+1 loads."""
    if not subject_ids:
        return {}
    topics = (
        Topic.query.filter(
            Topic.user_id == user_id,
            Topic.subject_id.in_(subject_ids),
            Topic.deleted_at.is_(None),
        )
        .order_by(Topic.sort_order.asc(), Topic.created_at.asc())
        .all()
    )
    grouped: dict[uuid.UUID, list[Topic]] = {sid: [] for sid in subject_ids}
    for topic in topics:
        grouped.setdefault(topic.subject_id, []).append(topic)
    return grouped
