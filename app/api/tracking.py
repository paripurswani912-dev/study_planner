"""Phase 4 REST endpoints: Server-Synced Study Timer, Study History (PDF/TXT) & User Revisions."""

from __future__ import annotations

from decimal import Decimal
import uuid
from datetime import date, timedelta

from flask import Blueprint, Response, g, jsonify, request
from sqlalchemy.exc import IntegrityError

from app.auth.security import require_auth
from app.extensions import db
from app.models.academics import REVISION_STATUSES, StudyTrack, Subject, Topic
from app.models.planning import ScheduleBlock, Task
from app.models.tracking import SESSION_MODES, RevisionLog, StudySession
from app.models.user import utc_now
from app.services.academics import (
    ensure_default_tracks,
    parse_int,
    parse_iso_date,
    parse_uuid,
)
from app.services.history_export import export_sessions_pdf, export_sessions_txt
from app.services.sm2 import compute_sm2
from app.services.timeutils import (
    get_user_zone,
    local_day_bounds_utc,
    parse_iso_datetime_in_tz,
    user_today,
)

tracking_bp = Blueprint("tracking", __name__)


def _bad_request(message: str):
    return jsonify({"error": message}), 400


def _resolve_session_links(user_id: uuid.UUID, data: dict) -> dict:
    """Resolve optional track, subject, topic, task, and schedule_block ownership links."""
    ensure_default_tracks(user_id)
    track = None
    if data.get("track_id"):
        tid = parse_uuid(data["track_id"], "track_id")
        track = StudyTrack.query.filter_by(id=tid, user_id=user_id, deleted_at=None).first()
        if not track:
            raise ValueError("track_id not found.")
    elif data.get("track_slug"):
        track = StudyTrack.query.filter_by(
            slug=str(data["track_slug"]).strip().lower(), user_id=user_id, deleted_at=None
        ).first()
        if not track:
            raise ValueError("track_slug not found.")

    subject = None
    if data.get("subject_id"):
        sid = parse_uuid(data["subject_id"], "subject_id")
        subject = Subject.query.filter_by(id=sid, user_id=user_id, deleted_at=None).first()
        if not subject:
            raise ValueError("subject_id not found.")
        if not track:
            track = subject.track

    topic = None
    if data.get("topic_id"):
        top_id = parse_uuid(data["topic_id"], "topic_id")
        topic = Topic.query.filter_by(id=top_id, user_id=user_id, deleted_at=None).first()
        if not topic:
            raise ValueError("topic_id not found.")
        if not subject:
            subject = topic.subject
        if not track and subject:
            track = subject.track

    task = None
    if data.get("task_id"):
        tk_id = parse_uuid(data["task_id"], "task_id")
        task = Task.query.filter_by(id=tk_id, user_id=user_id, deleted_at=None).first()
        if not task:
            raise ValueError("task_id not found.")
        if not track and task.track_id:
            track = task.track
        if not subject and task.subject_id:
            subject = task.subject
        if not topic and task.topic_id:
            topic = task.topic

    block = None
    if data.get("schedule_block_id"):
        bid = parse_uuid(data["schedule_block_id"], "schedule_block_id")
        block = ScheduleBlock.query.filter_by(id=bid, user_id=user_id, deleted_at=None).first()
        if not block:
            raise ValueError("schedule_block_id not found.")
        if not track and block.track_id:
            track = block.track
        if not subject and block.subject_id:
            subject = block.subject
        if not topic and block.topic_id:
            topic = block.topic

    return {
        "track_id": track.id if track else None,
        "subject_id": subject.id if subject else None,
        "topic_id": topic.id if topic else None,
        "task_id": task.id if task else None,
        "schedule_block_id": block.id if block else None,
    }


def _get_active_session(user_id: uuid.UUID) -> StudySession | None:
    return StudySession.query.filter(
        StudySession.user_id == user_id,
        StudySession.deleted_at.is_(None),
        StudySession.status.in_(("running", "paused")),
    ).first()


# ---------------------------------------------------------------------------
# Server-Synced Study Timer (Stopwatch, Countdown, Manual)
# ---------------------------------------------------------------------------


@tracking_bp.get("/sessions/active")
@require_auth
def get_active_session():
    """Fetch the single active running/paused timer session across devices."""
    sess = _get_active_session(g.current_user.id)
    now = utc_now()
    return jsonify({"session": sess.to_dict(at_time=now) if sess else None}), 200


@tracking_bp.post("/sessions/start")
@require_auth
def start_session():
    """Start a server-persisted stopwatch or countdown timer (single active per user)."""
    user_id = g.current_user.id
    existing = _get_active_session(user_id)
    if existing:
        return (
            jsonify(
                {
                    "error": "An active study timer is already running or paused.",
                    "active_session": existing.to_dict(),
                }
            ),
            409,
        )

    data = request.get_json(silent=True) or {}
    mode = (data.get("mode") or "stopwatch").strip().lower()
    if mode not in ("stopwatch", "countdown"):
        return _bad_request("mode for live timer must be 'stopwatch' or 'countdown'.")

    try:
        planned_secs = parse_int(
            data.get("planned_duration_seconds"),
            "planned_duration_seconds",
            min_value=60,
            max_value=43200,
        )
        if mode == "countdown" and not planned_secs:
            planned_mins = parse_int(
                data.get("planned_minutes"),
                "planned_minutes",
                min_value=1,
                max_value=720,
            )
            planned_secs = planned_mins * 60 if planned_mins else 1500

        links = _resolve_session_links(user_id, data)
    except ValueError as exc:
        return _bad_request(str(exc))

    now = utc_now()
    sess = StudySession(
        user_id=user_id,
        track_id=links["track_id"],
        subject_id=links["subject_id"],
        topic_id=links["topic_id"],
        task_id=links["task_id"],
        schedule_block_id=links["schedule_block_id"],
        mode=mode,
        planned_duration_seconds=planned_secs,
        actual_duration_seconds=0,
        paused_seconds=0,
        status="running",
        started_at=now,
        last_state_changed_at=now,
        notes=data.get("notes"),
    )
    db.session.add(sess)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        conflict = _get_active_session(user_id)
        return (
            jsonify(
                {
                    "error": "An active study timer is already running or paused.",
                    "active_session": conflict.to_dict() if conflict else None,
                }
            ),
            409,
        )

    return jsonify({"session": sess.to_dict(at_time=now)}), 201


@tracking_bp.post("/sessions/<uuid:session_id>/pause")
@require_auth
def pause_session(session_id: uuid.UUID):
    """Pause a running study timer, persisting accrued study seconds."""
    sess = StudySession.query.filter_by(
        id=session_id, user_id=g.current_user.id, deleted_at=None
    ).first()
    if not sess:
        return jsonify({"error": "Study session not found."}), 404
    if sess.status != "running":
        return (
            jsonify({"error": f"Cannot pause session in status '{sess.status}'."}),
            409,
        )

    now = utc_now()
    delta = max(0, int((now - sess.last_state_changed_at).total_seconds()))
    sess.actual_duration_seconds = (sess.actual_duration_seconds or 0) + delta
    sess.status = "paused"
    sess.last_state_changed_at = now
    db.session.commit()
    return jsonify({"session": sess.to_dict(at_time=now)}), 200


@tracking_bp.post("/sessions/<uuid:session_id>/resume")
@require_auth
def resume_session(session_id: uuid.UUID):
    """Resume a paused study timer."""
    sess = StudySession.query.filter_by(
        id=session_id, user_id=g.current_user.id, deleted_at=None
    ).first()
    if not sess:
        return jsonify({"error": "Study session not found."}), 404
    if sess.status != "paused":
        return (
            jsonify({"error": f"Cannot resume session in status '{sess.status}'."}),
            409,
        )

    now = utc_now()
    paused_delta = max(0, int((now - sess.last_state_changed_at).total_seconds()))
    sess.paused_seconds = (sess.paused_seconds or 0) + paused_delta
    sess.status = "running"
    sess.last_state_changed_at = now
    db.session.commit()
    return jsonify({"session": sess.to_dict(at_time=now)}), 200


def _finalize_session(sess: StudySession, target_status: str, data: dict):
    now = utc_now()
    delta = max(0, int((now - sess.last_state_changed_at).total_seconds()))
    if sess.status == "running":
        sess.actual_duration_seconds = (sess.actual_duration_seconds or 0) + delta
    elif sess.status == "paused":
        sess.paused_seconds = (sess.paused_seconds or 0) + delta

    if "notes" in data:
        sess.notes = data["notes"]
    if "focus_rating" in data and data["focus_rating"] is not None:
        rating = parse_int(data["focus_rating"], "focus_rating", min_value=1, max_value=5)
        sess.focus_rating = rating

    sess.status = target_status
    sess.ended_at = now
    sess.last_state_changed_at = now

    if target_status == "completed":
        if data.get("mark_block_completed") and sess.schedule_block:
            sess.schedule_block.status = "completed"
        if data.get("mark_task_done") and sess.task:
            sess.task.status = "done"
            sess.task.completed_at = sess.task.completed_at or now


@tracking_bp.post("/sessions/<uuid:session_id>/complete")
@require_auth
def complete_session(session_id: uuid.UUID):
    """Complete a running or paused study timer and commit actual seconds to History."""
    sess = StudySession.query.filter_by(
        id=session_id, user_id=g.current_user.id, deleted_at=None
    ).first()
    if not sess:
        return jsonify({"error": "Study session not found."}), 404
    if sess.status not in ("running", "paused"):
        return (
            jsonify({"error": f"Cannot complete session in status '{sess.status}'."}),
            409,
        )

    data = request.get_json(silent=True) or {}
    try:
        _finalize_session(sess, "completed", data)
    except ValueError as exc:
        return _bad_request(str(exc))

    db.session.commit()
    return jsonify({"session": sess.to_dict(at_time=sess.ended_at)}), 200


@tracking_bp.post("/sessions/<uuid:session_id>/abandon")
@require_auth
def abandon_session(session_id: uuid.UUID):
    """Abandon a running or paused study timer without losing the audit record."""
    sess = StudySession.query.filter_by(
        id=session_id, user_id=g.current_user.id, deleted_at=None
    ).first()
    if not sess:
        return jsonify({"error": "Study session not found."}), 404
    if sess.status not in ("running", "paused"):
        return (
            jsonify({"error": f"Cannot abandon session in status '{sess.status}'."}),
            409,
        )

    data = request.get_json(silent=True) or {}
    try:
        _finalize_session(sess, "abandoned", data)
    except ValueError as exc:
        return _bad_request(str(exc))

    db.session.commit()
    return jsonify({"session": sess.to_dict(at_time=sess.ended_at)}), 200


@tracking_bp.post("/sessions/manual")
@require_auth
def create_manual_session():
    """Log a retrospective manual study session into History."""
    user_id = g.current_user.id
    data = request.get_json(silent=True) or {}
    now = utc_now()

    try:
        user_tz = get_user_zone(g.current_user)
        links = _resolve_session_links(user_id, data)
        started_at = parse_iso_datetime_in_tz(
            data.get("started_at"), "started_at", default_tz=user_tz
        )
        ended_at = parse_iso_datetime_in_tz(
            data.get("ended_at"), "ended_at", default_tz=user_tz
        )
        duration_minutes = parse_int(
            data.get("duration_minutes"), "duration_minutes", min_value=1, max_value=960
        )

        if started_at and ended_at:
            if ended_at <= started_at:
                return _bad_request("ended_at must be strictly after started_at.")
            actual_secs = int((ended_at - started_at).total_seconds())
        elif duration_minutes:
            actual_secs = duration_minutes * 60
            ended_at = ended_at or now
            started_at = started_at or (ended_at - timedelta(seconds=actual_secs))
        else:
            return _bad_request(
                "Provide either duration_minutes or both started_at and ended_at."
            )

        focus_rating = parse_int(
            data.get("focus_rating"), "focus_rating", min_value=1, max_value=5
        )
    except ValueError as exc:
        return _bad_request(str(exc))

    sess = StudySession(
        user_id=user_id,
        track_id=links["track_id"],
        subject_id=links["subject_id"],
        topic_id=links["topic_id"],
        task_id=links["task_id"],
        schedule_block_id=links["schedule_block_id"],
        mode="manual",
        planned_duration_seconds=actual_secs,
        actual_duration_seconds=actual_secs,
        paused_seconds=0,
        status="completed",
        started_at=started_at,
        last_state_changed_at=ended_at,
        ended_at=ended_at,
        notes=data.get("notes"),
        focus_rating=focus_rating,
    )
    db.session.add(sess)
    db.session.commit()
    return jsonify({"session": sess.to_dict(at_time=now)}), 201


def _build_filtered_session_query(user_id: uuid.UUID, args):
    query = StudySession.query.filter_by(user_id=user_id, deleted_at=None)

    if args.get("status"):
        statuses = [s.strip() for s in args["status"].split(",") if s.strip()]
        query = query.filter(StudySession.status.in_(statuses))
    elif args.get("include_active") != "true":
        query = query.filter(StudySession.status.in_(("completed", "abandoned")))

    if mode := args.get("mode"):
        mode_val = mode.strip().lower()
        if mode_val not in SESSION_MODES:
            raise ValueError(f"mode must be one of {SESSION_MODES}.")
        query = query.filter(StudySession.mode == mode_val)

    if track_slug := args.get("track_slug"):
        ensure_default_tracks(user_id)
        tr = StudyTrack.query.filter_by(
            slug=track_slug.strip().lower(), user_id=user_id, deleted_at=None
        ).first()
        if not tr:
            raise ValueError("track_slug not found.")
        query = query.filter(StudySession.track_id == tr.id)

    if subject_id_raw := args.get("subject_id"):
        sid = parse_uuid(subject_id_raw, "subject_id")
        query = query.filter(StudySession.subject_id == sid)

    user_tz = get_user_zone(g.current_user)
    if from_raw := args.get("from"):
        from_date = parse_iso_date(from_raw, "from")
        if from_date:
            from_dt, _ = local_day_bounds_utc(from_date, user_tz)
            query = query.filter(StudySession.started_at >= from_dt)

    if to_raw := args.get("to"):
        to_date = parse_iso_date(to_raw, "to")
        if to_date:
            _, to_end_dt = local_day_bounds_utc(to_date, user_tz)
            query = query.filter(StudySession.started_at < to_end_dt)

    return query


@tracking_bp.get("/sessions")
@require_auth
def list_sessions():
    """List chronological study history with filters and summary totals."""
    user_id = g.current_user.id
    try:
        query = _build_filtered_session_query(user_id, request.args)
    except ValueError as exc:
        return _bad_request(str(exc))

    sessions = query.order_by(StudySession.started_at.desc()).all()
    now = utc_now()

    total_seconds = sum(s.effective_elapsed_seconds(now) for s in sessions)
    ratings = [s.focus_rating for s in sessions if s.focus_rating is not None]
    avg_rating = round(sum(ratings) / len(ratings), 2) if ratings else None
    by_track: dict[str, int] = {}
    for s in sessions:
        key = s.track.name if s.track else "General"
        by_track[key] = by_track.get(key, 0) + s.effective_elapsed_seconds(now)

    return (
        jsonify(
            {
                "sessions": [s.to_dict(at_time=now) for s in sessions],
                "summary": {
                    "session_count": len(sessions),
                    "total_seconds": total_seconds,
                    "avg_focus_rating": avg_rating,
                    "by_track_seconds": by_track,
                },
            }
        ),
        200,
    )


@tracking_bp.delete("/sessions/<uuid:session_id>")
@require_auth
def delete_session(session_id: uuid.UUID):
    """Soft-delete a study session from History."""
    sess = StudySession.query.filter_by(
        id=session_id, user_id=g.current_user.id, deleted_at=None
    ).first()
    if not sess:
        return jsonify({"error": "Study session not found."}), 404

    sess.deleted_at = utc_now()
    db.session.commit()
    return jsonify({"status": "deleted", "session_id": str(sess.id)}), 200


@tracking_bp.get("/sessions/export")
@require_auth
def export_sessions():
    """Export filtered study history summary to ReportLab PDF or UTF-8 TXT."""
    user_id = g.current_user.id
    fmt = (request.args.get("format") or "pdf").strip().lower()
    if fmt not in ("pdf", "txt"):
        return _bad_request("format must be 'pdf' or 'txt'.")

    try:
        query = _build_filtered_session_query(user_id, request.args)
    except ValueError as exc:
        return _bad_request(str(exc))

    sessions = query.order_by(StudySession.started_at.desc()).all()
    total_seconds = sum(s.actual_duration_seconds or 0 for s in sessions)
    by_track: dict[str, int] = {}
    for s in sessions:
        key = s.track.name if s.track else "General"
        by_track[key] = by_track.get(key, 0) + (s.actual_duration_seconds or 0)

    parts = [
        f"{k}={request.args.get(k)}"
        for k in ("track_slug", "mode", "from", "to")
        if request.args.get(k)
    ]
    filter_summary = ", ".join(parts) if parts else "all_completed_sessions"

    if fmt == "txt":
        payload = export_sessions_txt(sessions, filter_summary, total_seconds)
        return Response(
            payload,
            status=200,
            mimetype="text/plain; charset=utf-8",
            headers={
                "Content-Disposition": 'attachment; filename="study_history_summary.txt"',
                "Cache-Control": "no-store",
            },
        )

    payload = export_sessions_pdf(sessions, filter_summary, total_seconds, by_track)
    return Response(
        payload,
        status=200,
        mimetype="application/pdf",
        headers={
            "Content-Disposition": 'attachment; filename="study_history_summary.pdf"',
            "Cache-Control": "no-store",
        },
    )


# ---------------------------------------------------------------------------
# User-Controlled Revision Manager (No Mandatory SM-2)
# ---------------------------------------------------------------------------


@tracking_bp.get("/revisions/queue")
@require_auth
def get_revision_queue():
    """Return user-controlled revision queues (overdue, due today, upcoming, weak topics) + recent logs."""
    user_id = g.current_user.id
    today = user_today(get_user_zone(g.current_user), utc_now())

    topics_q = (
        Topic.query.join(Subject, Topic.subject_id == Subject.id)
        .filter(
            Topic.user_id == user_id,
            Topic.deleted_at.is_(None),
            Subject.deleted_at.is_(None),
        )
    )
    if track_slug := request.args.get("track_slug"):
        ensure_default_tracks(user_id)
        tr = StudyTrack.query.filter_by(
            slug=track_slug.strip().lower(), user_id=user_id, deleted_at=None
        ).first()
        if not tr:
            return _bad_request("track_slug not found.")
        topics_q = topics_q.filter(Subject.track_id == tr.id)

    all_topics = topics_q.order_by(
        Topic.next_revision_date.asc().nullslast(), Topic.updated_at.desc()
    ).all()

    def _serialize_rev_topic(topic: Topic) -> dict:
        d = topic.to_dict()
        d["subject_name"] = topic.subject.name if topic.subject else None
        d["track_slug"] = (
            topic.subject.track.slug if topic.subject and topic.subject.track else None
        )
        d["track_name"] = (
            topic.subject.track.name if topic.subject and topic.subject.track else None
        )
        return d

    overdue = []
    due_today = []
    upcoming = []
    weak_topics = []
    all_tracked = []

    for topic in all_topics:
        item = _serialize_rev_topic(topic)
        all_tracked.append(item)
        if topic.is_weak:
            weak_topics.append(item)
        is_pending = topic.revision_status in ("due", "scheduled")
        if topic.next_revision_date and is_pending:
            if topic.next_revision_date < today:
                overdue.append(item)
            elif topic.next_revision_date == today:
                due_today.append(item)
            else:
                upcoming.append(item)
        elif topic.revision_status == "due":
            due_today.append(item)

    recent_logs = (
        RevisionLog.query.filter_by(user_id=user_id, deleted_at=None)
        .order_by(RevisionLog.reviewed_at.desc())
        .limit(30)
        .all()
    )

    return (
        jsonify(
            {
                "today": today.isoformat(),
                "summary": {
                    "overdue_count": len(overdue),
                    "due_today_count": len(due_today),
                    "upcoming_count": len(upcoming),
                    "weak_count": len(weak_topics),
                },
                "overdue": overdue,
                "due_today": due_today,
                "upcoming": upcoming,
                "weak_topics": weak_topics,
                "all_topics": all_tracked,
                "recent_logs": [log.to_dict() for log in recent_logs],
            }
        ),
        200,
    )


@tracking_bp.post("/revisions/sm2-preview")
@require_auth
def sm2_preview():
    """Optional SM-2 interval preview for a topic without mutating database state."""
    user_id = g.current_user.id
    data = request.get_json(silent=True) or {}
    try:
        topic_id = parse_uuid(data.get("topic_id"), "topic_id")
        topic = Topic.query.filter_by(id=topic_id, user_id=user_id, deleted_at=None).first()
        if not topic:
            return jsonify({"error": "Topic not found."}), 404
        quality = parse_int(data.get("quality", 4), "quality", min_value=0, max_value=5)
        today_local = user_today(get_user_zone(g.current_user), utc_now())
        preview = compute_sm2(
            quality=quality if quality is not None else 4,
            current_ef=float(topic.ease_factor) if topic.ease_factor is not None else None,
            current_interval=topic.interval_days,
            revision_count=topic.revision_count or 0,
            today_local=today_local,
        )
    except ValueError as exc:
        return _bad_request(str(exc))
    return jsonify({"preview": preview}), 200


@tracking_bp.post("/revisions/log")
@require_auth
def log_revision():
    """Record a manual revision event (with optional SM-2 interval helper)."""
    user_id = g.current_user.id
    data = request.get_json(silent=True) or {}

    try:
        topic_id = parse_uuid(data.get("topic_id"), "topic_id")
        topic = Topic.query.filter_by(id=topic_id, user_id=user_id, deleted_at=None).first()
        if not topic:
            return jsonify({"error": "Topic not found."}), 404

        duration_seconds = parse_int(
            data.get("duration_seconds"),
            "duration_seconds",
            min_value=1,
            max_value=43200,
        )
        if duration_seconds is None and data.get("duration_minutes") is not None:
            mins = parse_int(
                data.get("duration_minutes"), "duration_minutes", min_value=1, max_value=720
            )
            duration_seconds = mins * 60 if mins else None

        confidence_after = parse_int(
            data.get("confidence_after"), "confidence_after", min_value=0, max_value=5
        )
        next_rev_date = parse_iso_date(
            data.get("next_revision_date_set"), "next_revision_date_set"
        )
        use_sm2 = bool(data.get("use_sm2", False))
        sm2_result = None
        if use_sm2:
            quality = parse_int(
                data.get("quality", confidence_after if confidence_after is not None else 4),
                "quality",
                min_value=0,
                max_value=5,
            )
            today_local = user_today(get_user_zone(g.current_user), utc_now())
            sm2_result = compute_sm2(
                quality=quality if quality is not None else 4,
                current_ef=float(topic.ease_factor) if topic.ease_factor is not None else None,
                current_interval=topic.interval_days,
                revision_count=topic.revision_count or 0,
                today_local=today_local,
            )
            if next_rev_date is None:
                next_rev_date = date.fromisoformat(sm2_result["suggested_next_date"])

        rev_status = data.get("revision_status")
        if rev_status is not None:
            rev_status = str(rev_status).strip()
            if rev_status not in REVISION_STATUSES:
                return _bad_request(f"revision_status must be one of {REVISION_STATUSES}.")
        else:
            rev_status = "scheduled" if next_rev_date else "revised"
    except ValueError as exc:
        return _bad_request(str(exc))

    now = utc_now()
    log = RevisionLog(
        user_id=user_id,
        topic_id=topic.id,
        subject_id=topic.subject_id,
        reviewed_at=now,
        duration_seconds=duration_seconds,
        confidence_after=confidence_after,
        next_revision_date_set=next_rev_date,
        notes=data.get("notes"),
    )
    db.session.add(log)

    topic.revision_count = (topic.revision_count or 0) + 1
    topic.last_revised_at = now
    topic.revision_status = rev_status
    topic.next_revision_date = next_rev_date
    if sm2_result is not None:
        topic.ease_factor = Decimal(str(sm2_result["ease_factor"]))
        topic.interval_days = sm2_result["interval_days"]
    if confidence_after is not None:
        topic.confidence_level = confidence_after
    if "is_weak" in data:
        topic.is_weak = bool(data["is_weak"])

    db.session.commit()
    return (
        jsonify(
            {
                "revision_log": log.to_dict(),
                "topic": topic.to_dict(),
            }
        ),
        201,
    )


@tracking_bp.get("/revisions/logs")
@require_auth
def list_revision_logs():
    """List user's revision log entries with optional topic/subject filter."""
    user_id = g.current_user.id
    query = RevisionLog.query.filter_by(user_id=user_id, deleted_at=None)
    try:
        if topic_id := request.args.get("topic_id"):
            query = query.filter_by(topic_id=parse_uuid(topic_id, "topic_id"))
        if subject_id := request.args.get("subject_id"):
            query = query.filter_by(subject_id=parse_uuid(subject_id, "subject_id"))
    except ValueError as exc:
        return _bad_request(str(exc))

    logs = query.order_by(RevisionLog.reviewed_at.desc()).limit(100).all()
    return jsonify({"revision_logs": [l.to_dict() for l in logs]}), 200
