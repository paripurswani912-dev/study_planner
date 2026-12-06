"""Phase 2 REST endpoints for Tracks, Subjects, Topics, Assessments, and GATE Rotation."""

from __future__ import annotations

import uuid

from flask import Blueprint, g, jsonify, request

from app.auth.security import require_auth
from app.extensions import db
from app.models.academics import (
    ASSESSMENT_STATUSES,
    ASSESSMENT_TYPES,
    CONCEPT_STATUSES,
    PYQ_STATUSES,
    REVISION_STATUSES,
    SUBJECT_STATUSES,
    Assessment,
    GateRotationSetting,
    StudyTrack,
    Subject,
    Topic,
)
from app.models.user import utc_now
from app.services.academics import (
    build_gate_rotation_payload,
    ensure_default_tracks,
    group_topics_by_subject,
    parse_decimal,
    parse_int,
    parse_iso_date,
    parse_iso_datetime,
    parse_uuid,
)

academics_bp = Blueprint("academics", __name__)

_HEX_COLOR_RE_CHARS = set("0123456789abcdefABCDEF")


def _bad_request(message: str):
    return jsonify({"error": message}), 400


def _resolve_track(
    user_id: uuid.UUID, *, track_id: object = None, track_slug: object = None
) -> StudyTrack | None:
    """Resolve an active StudyTrack owned by user_id from either ID or slug."""
    ensure_default_tracks(user_id)
    if track_id:
        tid = parse_uuid(track_id, "track_id")
        return StudyTrack.query.filter_by(
            id=tid, user_id=user_id, deleted_at=None
        ).first()
    if track_slug:
        return StudyTrack.query.filter_by(
            slug=str(track_slug).strip().lower(), user_id=user_id, deleted_at=None
        ).first()
    return None


def _resolve_subject(user_id: uuid.UUID, subject_id: uuid.UUID) -> Subject | None:
    return Subject.query.filter_by(
        id=subject_id, user_id=user_id, deleted_at=None
    ).first()


# ---------------------------------------------------------------------------
# Study Tracks
# ---------------------------------------------------------------------------


@academics_bp.get("/tracks")
@require_auth
def list_tracks():
    """Return user's study tracks (auto-seeding defaults on first access)."""
    tracks = ensure_default_tracks(g.current_user.id)
    return jsonify({"tracks": [t.to_dict() for t in tracks]}), 200


@academics_bp.patch("/tracks/<uuid:track_id>")
@require_auth
def update_track(track_id: uuid.UUID):
    """Update track display name, target weekly hours, or palette colour."""
    track = StudyTrack.query.filter_by(
        id=track_id, user_id=g.current_user.id, deleted_at=None
    ).first()
    if not track:
        return jsonify({"error": "Track not found."}), 404

    data = request.get_json(silent=True) or {}
    try:
        if "name" in data:
            name = (data["name"] or "").strip()
            if not name:
                return _bad_request("name cannot be empty.")
            track.name = name[:100]
        if "target_hours_per_week" in data:
            val = parse_decimal(
                data["target_hours_per_week"],
                "target_hours_per_week",
                min_value=0,
                max_value=168,
            )
            if val is not None:
                track.target_hours_per_week = val
        if "color" in data:
            color = (data["color"] or "").strip()
            if (
                len(color) != 7
                or not color.startswith("#")
                or not all(c in _HEX_COLOR_RE_CHARS for c in color[1:])
            ):
                return _bad_request("color must be a #RRGGBB hex code.")
            track.color = color.upper()
    except ValueError as exc:
        return _bad_request(str(exc))

    db.session.commit()
    return jsonify({"track": track.to_dict()}), 200


# ---------------------------------------------------------------------------
# Subjects / Courses / Domains / Prep Categories
# ---------------------------------------------------------------------------


@academics_bp.get("/subjects")
@require_auth
def list_subjects():
    """List subjects filtered optionally by track_slug, track_id, semester, or status."""
    user_id = g.current_user.id
    ensure_default_tracks(user_id)

    query = Subject.query.filter_by(user_id=user_id, deleted_at=None)

    track_slug = request.args.get("track_slug")
    track_id = request.args.get("track_id")
    if track_slug or track_id:
        try:
            track = _resolve_track(user_id, track_id=track_id, track_slug=track_slug)
        except ValueError as exc:
            return _bad_request(str(exc))
        if not track:
            return jsonify({"subjects": []}), 200
        query = query.filter(Subject.track_id == track.id)

    if semester := request.args.get("semester"):
        query = query.filter(Subject.semester == semester.strip())
    if status := request.args.get("status"):
        query = query.filter(Subject.status == status.strip())

    subjects = query.order_by(Subject.priority.desc(), Subject.name.asc()).all()
    grouped_topics = group_topics_by_subject(user_id, [s.id for s in subjects])

    return (
        jsonify(
            {
                "subjects": [
                    s.to_dict(active_topics=grouped_topics.get(s.id, []))
                    for s in subjects
                ]
            }
        ),
        200,
    )


@academics_bp.post("/subjects")
@require_auth
def create_subject():
    """Create a subject, college course, AI domain, or internship prep area."""
    user_id = g.current_user.id
    data = request.get_json(silent=True) or {}

    try:
        track = _resolve_track(
            user_id,
            track_id=data.get("track_id"),
            track_slug=data.get("track_slug"),
        )
        if not track:
            return _bad_request("Valid track_id or track_slug is required.")

        name = (data.get("name") or "").strip()
        if not name:
            return _bad_request("Subject name is required.")

        priority = parse_int(data.get("priority", 2), "priority", min_value=1, max_value=3)
        status = (data.get("status") or "active").strip()
        if status not in SUBJECT_STATUSES:
            return _bad_request(f"status must be one of {SUBJECT_STATUSES}.")

        credits = parse_decimal(data.get("credits"), "credits", min_value=0, max_value=30)
        weightage = parse_decimal(
            data.get("weightage_marks"), "weightage_marks", min_value=0, max_value=100
        )
        target_hours = parse_decimal(
            data.get("target_hours"), "target_hours", min_value=0, max_value=2000
        )
        metadata = data.get("metadata") or {}
        if not isinstance(metadata, dict):
            return _bad_request("metadata must be a JSON object.")
    except ValueError as exc:
        return _bad_request(str(exc))

    subject = Subject(
        user_id=user_id,
        track_id=track.id,
        name=name[:150],
        code=(data.get("code") or "").strip()[:32] or None,
        semester=(data.get("semester") or "").strip()[:32] or None,
        credits=credits,
        weightage_marks=weightage,
        category=(data.get("category") or "").strip()[:48] or None,
        priority=priority if priority is not None else 2,
        target_hours=target_hours,
        status=status,
        metadata_json=metadata,
    )
    db.session.add(subject)
    db.session.commit()
    return jsonify({"subject": subject.to_dict(active_topics=[])}), 201


@academics_bp.get("/subjects/<uuid:subject_id>")
@require_auth
def get_subject(subject_id: uuid.UUID):
    """Fetch a single subject with computed concept/PYQ/weak progress."""
    subject = _resolve_subject(g.current_user.id, subject_id)
    if not subject:
        return jsonify({"error": "Subject not found."}), 404
    return jsonify({"subject": subject.to_dict()}), 200


@academics_bp.patch("/subjects/<uuid:subject_id>")
@require_auth
def update_subject(subject_id: uuid.UUID):
    """Update subject attributes."""
    subject = _resolve_subject(g.current_user.id, subject_id)
    if not subject:
        return jsonify({"error": "Subject not found."}), 404

    data = request.get_json(silent=True) or {}
    try:
        if "name" in data:
            name = (data["name"] or "").strip()
            if not name:
                return _bad_request("name cannot be empty.")
            subject.name = name[:150]
        if "code" in data:
            subject.code = (data["code"] or "").strip()[:32] or None
        if "semester" in data:
            subject.semester = (data["semester"] or "").strip()[:32] or None
        if "category" in data:
            subject.category = (data["category"] or "").strip()[:48] or None
        if "credits" in data:
            subject.credits = parse_decimal(
                data["credits"], "credits", min_value=0, max_value=30
            )
        if "weightage_marks" in data:
            subject.weightage_marks = parse_decimal(
                data["weightage_marks"], "weightage_marks", min_value=0, max_value=100
            )
        if "target_hours" in data:
            subject.target_hours = parse_decimal(
                data["target_hours"], "target_hours", min_value=0, max_value=2000
            )
        if "priority" in data:
            p = parse_int(data["priority"], "priority", min_value=1, max_value=3)
            if p is not None:
                subject.priority = p
        if "status" in data:
            status = (data["status"] or "").strip()
            if status not in SUBJECT_STATUSES:
                return _bad_request(f"status must be one of {SUBJECT_STATUSES}.")
            subject.status = status
        if "metadata" in data:
            if not isinstance(data["metadata"], dict):
                return _bad_request("metadata must be a JSON object.")
            merged = dict(subject.metadata_json or {})
            merged.update(data["metadata"])
            subject.metadata_json = merged
    except ValueError as exc:
        return _bad_request(str(exc))

    db.session.commit()
    return jsonify({"subject": subject.to_dict()}), 200


@academics_bp.delete("/subjects/<uuid:subject_id>")
@require_auth
def delete_subject(subject_id: uuid.UUID):
    """Soft-delete a subject, its active topics, and clean GATE rotation references."""
    user_id = g.current_user.id
    subject = _resolve_subject(user_id, subject_id)
    if not subject:
        return jsonify({"error": "Subject not found."}), 404

    now = utc_now()
    subject.deleted_at = now
    Topic.query.filter_by(
        user_id=user_id, subject_id=subject.id, deleted_at=None
    ).update({"deleted_at": now})

    setting = GateRotationSetting.query.filter_by(user_id=user_id).first()
    if setting:
        if setting.anchor_subject_id == subject.id:
            setting.anchor_subject_id = None
        sid_str = str(subject.id)
        if sid_str in (setting.rotation_order or []):
            setting.rotation_order = [s for s in setting.rotation_order if s != sid_str]

    db.session.commit()
    return jsonify({"status": "deleted", "subject_id": str(subject.id)}), 200


# ---------------------------------------------------------------------------
# Topics (Independent Concept, PYQ, Revision, Confidence, Weak & Practice)
# ---------------------------------------------------------------------------


@academics_bp.get("/subjects/<uuid:subject_id>/topics")
@require_auth
def list_topics(subject_id: uuid.UUID):
    """List topics for a subject with optional filters for weak/revision/concept/pyq."""
    user_id = g.current_user.id
    subject = _resolve_subject(user_id, subject_id)
    if not subject:
        return jsonify({"error": "Subject not found."}), 404

    query = Topic.query.filter_by(
        user_id=user_id, subject_id=subject.id, deleted_at=None
    )

    if request.args.get("weak_only") == "true":
        query = query.filter(Topic.is_weak.is_(True))
    if request.args.get("revision_due") == "true":
        query = query.filter(Topic.revision_status.in_(("due", "scheduled")))
    if concept_status := request.args.get("concept_status"):
        query = query.filter(Topic.concept_status == concept_status.strip())
    if pyq_status := request.args.get("pyq_status"):
        query = query.filter(Topic.pyq_status == pyq_status.strip())

    topics = query.order_by(Topic.sort_order.asc(), Topic.created_at.asc()).all()
    return jsonify({"topics": [t.to_dict() for t in topics]}), 200


@academics_bp.post("/subjects/<uuid:subject_id>/topics")
@require_auth
def create_topic(subject_id: uuid.UUID):
    """Create a topic under a subject with independent status tracking."""
    user_id = g.current_user.id
    subject = _resolve_subject(user_id, subject_id)
    if not subject:
        return jsonify({"error": "Subject not found."}), 404

    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    if not title:
        return _bad_request("Topic title is required.")

    try:
        concept_status = (data.get("concept_status") or "not_started").strip()
        if concept_status not in CONCEPT_STATUSES:
            return _bad_request(f"concept_status must be one of {CONCEPT_STATUSES}.")

        default_pyq = "not_started" if subject.track and subject.track.slug == "gate" else "not_applicable"
        pyq_status = (data.get("pyq_status") or default_pyq).strip()
        if pyq_status not in PYQ_STATUSES:
            return _bad_request(f"pyq_status must be one of {PYQ_STATUSES}.")

        revision_status = (data.get("revision_status") or "none").strip()
        if revision_status not in REVISION_STATUSES:
            return _bad_request(f"revision_status must be one of {REVISION_STATUSES}.")

        pyq_solved = parse_int(data.get("pyq_solved_count", 0), "pyq_solved_count", min_value=0)
        pyq_target = parse_int(data.get("pyq_target_count"), "pyq_target_count", min_value=0)
        confidence = parse_int(data.get("confidence_level", 0), "confidence_level", min_value=0, max_value=5)
        sort_order = parse_int(data.get("sort_order", 0), "sort_order", min_value=0)
        estimated_minutes = parse_int(data.get("estimated_minutes"), "estimated_minutes", min_value=1, max_value=6000)
        next_revision_date = parse_iso_date(data.get("next_revision_date"), "next_revision_date")
        practice_acc = parse_decimal(data.get("practice_accuracy_pct"), "practice_accuracy_pct", min_value=0, max_value=100)
        practice_attempts = parse_int(data.get("practice_attempts_count", 0), "practice_attempts_count", min_value=0)

        parent_topic_id = None
        if data.get("parent_topic_id"):
            parent_topic_id = parse_uuid(data["parent_topic_id"], "parent_topic_id")
            parent = Topic.query.filter_by(
                id=parent_topic_id, user_id=user_id, subject_id=subject.id, deleted_at=None
            ).first()
            if not parent:
                return _bad_request("parent_topic_id does not belong to this subject.")
    except ValueError as exc:
        return _bad_request(str(exc))

    now = utc_now()
    topic = Topic(
        user_id=user_id,
        subject_id=subject.id,
        parent_topic_id=parent_topic_id,
        title=title[:200],
        sort_order=sort_order or 0,
        estimated_minutes=estimated_minutes,
        notes=data.get("notes"),
        concept_status=concept_status,
        concept_completed_at=now if concept_status == "completed" else None,
        pyq_status=pyq_status,
        pyq_solved_count=pyq_solved or 0,
        pyq_target_count=pyq_target,
        pyq_completed_at=now if pyq_status == "completed" else None,
        revision_status=revision_status,
        next_revision_date=next_revision_date,
        confidence_level=confidence or 0,
        is_weak=bool(data.get("is_weak", False)),
        practice_accuracy_pct=practice_acc,
        practice_attempts_count=practice_attempts or 0,
    )
    db.session.add(topic)
    db.session.commit()
    return jsonify({"topic": topic.to_dict(), "subject_progress": subject.compute_progress()}), 201


@academics_bp.patch("/topics/<uuid:topic_id>")
@require_auth
def update_topic(topic_id: uuid.UUID):
    """Independently update concept, PYQ, revision, confidence, weak flag, or practice metrics."""
    user_id = g.current_user.id
    topic = Topic.query.filter_by(
        id=topic_id, user_id=user_id, deleted_at=None
    ).first()
    if not topic:
        return jsonify({"error": "Topic not found."}), 404

    data = request.get_json(silent=True) or {}
    now = utc_now()

    try:
        if "title" in data:
            title = (data["title"] or "").strip()
            if not title:
                return _bad_request("title cannot be empty.")
            topic.title = title[:200]
        if "notes" in data:
            topic.notes = data["notes"]
        if "sort_order" in data:
            val = parse_int(data["sort_order"], "sort_order", min_value=0)
            if val is not None:
                topic.sort_order = val
        if "estimated_minutes" in data:
            topic.estimated_minutes = parse_int(
                data["estimated_minutes"], "estimated_minutes", min_value=1, max_value=6000
            )
        if "concept_status" in data:
            cs = (data["concept_status"] or "").strip()
            if cs not in CONCEPT_STATUSES:
                return _bad_request(f"concept_status must be one of {CONCEPT_STATUSES}.")
            topic.concept_status = cs
            topic.concept_completed_at = (
                topic.concept_completed_at or now if cs == "completed" else None
            )
        if "pyq_status" in data:
            ps = (data["pyq_status"] or "").strip()
            if ps not in PYQ_STATUSES:
                return _bad_request(f"pyq_status must be one of {PYQ_STATUSES}.")
            topic.pyq_status = ps
            topic.pyq_completed_at = (
                topic.pyq_completed_at or now if ps == "completed" else None
            )
        if "pyq_solved_count" in data:
            val = parse_int(data["pyq_solved_count"], "pyq_solved_count", min_value=0)
            if val is not None:
                topic.pyq_solved_count = val
        if "pyq_target_count" in data:
            topic.pyq_target_count = parse_int(
                data["pyq_target_count"], "pyq_target_count", min_value=0
            )
        if "revision_status" in data:
            rs = (data["revision_status"] or "").strip()
            if rs not in REVISION_STATUSES:
                return _bad_request(f"revision_status must be one of {REVISION_STATUSES}.")
            topic.revision_status = rs
            if rs == "revised":
                topic.last_revised_at = now
                topic.revision_count += 1
        if "next_revision_date" in data:
            topic.next_revision_date = parse_iso_date(
                data["next_revision_date"], "next_revision_date"
            )
        if "confidence_level" in data:
            conf = parse_int(
                data["confidence_level"], "confidence_level", min_value=0, max_value=5
            )
            if conf is not None:
                topic.confidence_level = conf
        if "is_weak" in data:
            topic.is_weak = bool(data["is_weak"])
        if "practice_accuracy_pct" in data:
            topic.practice_accuracy_pct = parse_decimal(
                data["practice_accuracy_pct"],
                "practice_accuracy_pct",
                min_value=0,
                max_value=100,
            )
        if "practice_attempts_count" in data:
            attempts = parse_int(
                data["practice_attempts_count"], "practice_attempts_count", min_value=0
            )
            if attempts is not None:
                topic.practice_attempts_count = attempts
    except ValueError as exc:
        return _bad_request(str(exc))

    db.session.commit()
    subject = _resolve_subject(user_id, topic.subject_id)
    return (
        jsonify(
            {
                "topic": topic.to_dict(),
                "subject_progress": subject.compute_progress() if subject else None,
            }
        ),
        200,
    )


@academics_bp.delete("/topics/<uuid:topic_id>")
@require_auth
def delete_topic(topic_id: uuid.UUID):
    """Soft-delete a topic."""
    user_id = g.current_user.id
    topic = Topic.query.filter_by(
        id=topic_id, user_id=user_id, deleted_at=None
    ).first()
    if not topic:
        return jsonify({"error": "Topic not found."}), 404

    topic.deleted_at = utc_now()
    db.session.commit()
    subject = _resolve_subject(user_id, topic.subject_id)
    return (
        jsonify(
            {
                "status": "deleted",
                "topic_id": str(topic.id),
                "subject_progress": subject.compute_progress() if subject else None,
            }
        ),
        200,
    )


# ---------------------------------------------------------------------------
# Assessments (GATE Mocks/PYQs, College Exams/Assignments, AI Projects, OAs)
# ---------------------------------------------------------------------------


@academics_bp.get("/assessments")
@require_auth
def list_assessments():
    """List assessments filtered optionally by track, subject, type, or status."""
    user_id = g.current_user.id
    query = Assessment.query.filter_by(user_id=user_id, deleted_at=None)

    track_slug = request.args.get("track_slug")
    track_id = request.args.get("track_id")
    if track_slug or track_id:
        try:
            track = _resolve_track(user_id, track_id=track_id, track_slug=track_slug)
        except ValueError as exc:
            return _bad_request(str(exc))
        if not track:
            return jsonify({"assessments": []}), 200
        query = query.filter(Assessment.track_id == track.id)

    if subject_id := request.args.get("subject_id"):
        try:
            sid = parse_uuid(subject_id, "subject_id")
        except ValueError as exc:
            return _bad_request(str(exc))
        query = query.filter(Assessment.subject_id == sid)

    if assessment_type := request.args.get("assessment_type"):
        query = query.filter(Assessment.assessment_type == assessment_type.strip())
    if status := request.args.get("status"):
        query = query.filter(Assessment.status == status.strip())

    items = query.order_by(
        Assessment.due_at.asc().nullslast(),
        Assessment.scheduled_at.desc().nullslast(),
        Assessment.created_at.desc(),
    ).all()
    return jsonify({"assessments": [a.to_dict() for a in items]}), 200


@academics_bp.post("/assessments")
@require_auth
def create_assessment():
    """Create a GATE mock, college exam/assignment, AI project, or internship OA/interview."""
    user_id = g.current_user.id
    data = request.get_json(silent=True) or {}

    try:
        track = _resolve_track(
            user_id,
            track_id=data.get("track_id"),
            track_slug=data.get("track_slug"),
        )
        if not track:
            return _bad_request("Valid track_id or track_slug is required.")

        subject_id = None
        if data.get("subject_id"):
            sid = parse_uuid(data["subject_id"], "subject_id")
            subj = _resolve_subject(user_id, sid)
            if not subj:
                return _bad_request("subject_id not found.")
            subject_id = subj.id

        assessment_type = (data.get("assessment_type") or "").strip()
        if assessment_type not in ASSESSMENT_TYPES:
            return _bad_request(f"assessment_type must be one of {ASSESSMENT_TYPES}.")

        title = (data.get("title") or "").strip()
        if not title:
            return _bad_request("title is required.")

        status = (data.get("status") or "upcoming").strip()
        if status not in ASSESSMENT_STATUSES:
            return _bad_request(f"status must be one of {ASSESSMENT_STATUSES}.")

        scheduled_at = parse_iso_datetime(data.get("scheduled_at"), "scheduled_at")
        due_at = parse_iso_datetime(data.get("due_at"), "due_at")
        score = parse_decimal(data.get("score"), "score")
        max_score = parse_decimal(data.get("max_score"), "max_score", min_value=0)
        accuracy = parse_decimal(
            data.get("accuracy_pct"), "accuracy_pct", min_value=0, max_value=100
        )
        metadata = data.get("metadata") or {}
        if not isinstance(metadata, dict):
            return _bad_request("metadata must be a JSON object.")
    except ValueError as exc:
        return _bad_request(str(exc))

    assessment = Assessment(
        user_id=user_id,
        track_id=track.id,
        subject_id=subject_id,
        assessment_type=assessment_type,
        title=title[:200],
        scheduled_at=scheduled_at,
        due_at=due_at,
        score=score,
        max_score=max_score,
        accuracy_pct=accuracy,
        status=status,
        analysis_notes=data.get("analysis_notes"),
        metadata_json=metadata,
    )
    db.session.add(assessment)
    db.session.commit()
    return jsonify({"assessment": assessment.to_dict()}), 201


@academics_bp.patch("/assessments/<uuid:assessment_id>")
@require_auth
def update_assessment(assessment_id: uuid.UUID):
    """Update assessment score, accuracy, status, due date, or analysis notes."""
    user_id = g.current_user.id
    assessment = Assessment.query.filter_by(
        id=assessment_id, user_id=user_id, deleted_at=None
    ).first()
    if not assessment:
        return jsonify({"error": "Assessment not found."}), 404

    data = request.get_json(silent=True) or {}
    try:
        if "title" in data:
            title = (data["title"] or "").strip()
            if not title:
                return _bad_request("title cannot be empty.")
            assessment.title = title[:200]
        if "status" in data:
            status = (data["status"] or "").strip()
            if status not in ASSESSMENT_STATUSES:
                return _bad_request(f"status must be one of {ASSESSMENT_STATUSES}.")
            assessment.status = status
        if "scheduled_at" in data:
            assessment.scheduled_at = parse_iso_datetime(
                data["scheduled_at"], "scheduled_at"
            )
        if "due_at" in data:
            assessment.due_at = parse_iso_datetime(data["due_at"], "due_at")
        if "score" in data:
            assessment.score = parse_decimal(data["score"], "score")
        if "max_score" in data:
            assessment.max_score = parse_decimal(
                data["max_score"], "max_score", min_value=0
            )
        if "accuracy_pct" in data:
            assessment.accuracy_pct = parse_decimal(
                data["accuracy_pct"], "accuracy_pct", min_value=0, max_value=100
            )
        if "analysis_notes" in data:
            assessment.analysis_notes = data["analysis_notes"]
        if "metadata" in data:
            if not isinstance(data["metadata"], dict):
                return _bad_request("metadata must be a JSON object.")
            merged = dict(assessment.metadata_json or {})
            merged.update(data["metadata"])
            assessment.metadata_json = merged
    except ValueError as exc:
        return _bad_request(str(exc))

    db.session.commit()
    return jsonify({"assessment": assessment.to_dict()}), 200


@academics_bp.delete("/assessments/<uuid:assessment_id>")
@require_auth
def delete_assessment(assessment_id: uuid.UUID):
    """Soft-delete an assessment."""
    assessment = Assessment.query.filter_by(
        id=assessment_id, user_id=g.current_user.id, deleted_at=None
    ).first()
    if not assessment:
        return jsonify({"error": "Assessment not found."}), 404

    assessment.deleted_at = utc_now()
    db.session.commit()
    return jsonify({"status": "deleted", "assessment_id": str(assessment.id)}), 200


# ---------------------------------------------------------------------------
# GATE Subject Rotation & Mathematics Daily Anchor
# ---------------------------------------------------------------------------


@academics_bp.get("/gate/rotation")
@require_auth
def get_gate_rotation():
    """Return editable GATE rotation order and Mathematics daily anchor configuration."""
    return jsonify(build_gate_rotation_payload(g.current_user.id)), 200


@academics_bp.put("/gate/rotation")
@require_auth
def update_gate_rotation():
    """Save GATE daily anchor subject, anchor minutes, and ordered rotating subject list."""
    user_id = g.current_user.id
    data = request.get_json(silent=True) or {}

    ensure_default_tracks(user_id)
    gate_track = StudyTrack.query.filter_by(
        user_id=user_id, slug="gate", deleted_at=None
    ).first()
    valid_gate_ids = {
        str(s.id)
        for s in Subject.query.filter_by(
            user_id=user_id, track_id=gate_track.id, deleted_at=None
        ).all()
    }

    setting = GateRotationSetting.query.filter_by(user_id=user_id).first()
    if not setting:
        setting = GateRotationSetting(
            user_id=user_id,
            anchor_daily_minutes=60,
            rotation_order=[],
            current_index=0,
        )
        db.session.add(setting)

    try:
        if "anchor_subject_id" in data:
            raw_anchor = data["anchor_subject_id"]
            if raw_anchor is None or raw_anchor == "":
                setting.anchor_subject_id = None
            else:
                anchor_uuid = parse_uuid(raw_anchor, "anchor_subject_id")
                if str(anchor_uuid) not in valid_gate_ids:
                    return _bad_request(
                        "anchor_subject_id must reference an active GATE subject."
                    )
                setting.anchor_subject_id = anchor_uuid

        if "anchor_daily_minutes" in data:
            mins = parse_int(
                data["anchor_daily_minutes"],
                "anchor_daily_minutes",
                min_value=10,
                max_value=360,
            )
            if mins is not None:
                setting.anchor_daily_minutes = mins

        if "rotation_order" in data:
            raw_order = data["rotation_order"]
            if not isinstance(raw_order, list):
                return _bad_request("rotation_order must be a list of subject IDs.")
            cleaned_order = []
            seen = set()
            for item in raw_order:
                sid = str(parse_uuid(item, "rotation_order item"))
                if sid not in valid_gate_ids:
                    return _bad_request(
                        f"Subject {sid} is not an active GATE subject."
                    )
                if sid not in seen:
                    cleaned_order.append(sid)
                    seen.add(sid)
            setting.rotation_order = cleaned_order
            if (setting.current_index or 0) >= len(cleaned_order):
                setting.current_index = 0

        if "current_index" in data:
            idx = parse_int(data["current_index"], "current_index", min_value=0)
            if idx is not None:
                setting.current_index = idx
    except ValueError as exc:
        return _bad_request(str(exc))

    db.session.commit()
    return jsonify(build_gate_rotation_payload(user_id)), 200


@academics_bp.post("/gate/rotation/advance")
@require_auth
def advance_gate_rotation():
    """Advance the rotating GATE subject pointer to the next subject."""
    user_id = g.current_user.id
    setting = GateRotationSetting.query.filter_by(user_id=user_id).first()
    if setting and setting.rotation_order:
        setting.current_index = (setting.current_index + 1) % len(
            setting.rotation_order
        )
        db.session.commit()
    return jsonify(build_gate_rotation_payload(user_id)), 200
