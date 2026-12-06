"""Phase 5 REST endpoints: Dashboard Summary & Progress Analytics (Planned vs. Actual, Tracks, GATE Mocks, Weak Topics)."""

from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta, timezone

from flask import Blueprint, g, jsonify, request

from app.auth.security import require_auth
from app.extensions import db
from app.models.academics import Assessment, StudyTrack, Subject, Topic
from app.models.planning import DailyPlan, ScheduleBlock, Task
from app.models.tracking import StudySession
from app.models.user import utc_now
from app.services.academics import build_gate_rotation_payload, ensure_default_tracks, parse_int

analytics_bp = Blueprint("analytics", __name__)


def _utc_day_bounds(d: date) -> tuple[datetime, datetime]:
    start = datetime.combine(d, time.min, tzinfo=timezone.utc)
    return start, start + timedelta(days=1)


def _compute_planned_and_actual(
    user_id: uuid.UUID, start_date: date, end_date: date, at_time: datetime
) -> tuple[dict[date, float], dict[date, float], dict[uuid.UUID | None, int], dict[uuid.UUID | None, int], int]:
    """Aggregate planned block minutes and actual session seconds per day, track, and subject."""
    range_start = datetime.combine(start_date, time.min, tzinfo=timezone.utc)
    range_end = datetime.combine(end_date + timedelta(days=1), time.min, tzinfo=timezone.utc)

    blocks = ScheduleBlock.query.filter(
        ScheduleBlock.user_id == user_id,
        ScheduleBlock.deleted_at.is_(None),
        ScheduleBlock.block_kind != "break",
        ScheduleBlock.status != "skipped",
        ScheduleBlock.start_at < range_end,
        ScheduleBlock.end_at > range_start,
    ).all()

    sessions = StudySession.query.filter(
        StudySession.user_id == user_id,
        StudySession.deleted_at.is_(None),
        StudySession.status != "abandoned",
        StudySession.started_at >= range_start,
        StudySession.started_at < range_end,
    ).all()

    planned_by_day: dict[date, int] = {}
    planned_by_track_secs: dict[uuid.UUID | None, int] = {}
    for b in blocks:
        b_day = b.start_at.astimezone(timezone.utc).date()
        mins = b.duration_minutes
        planned_by_day[b_day] = planned_by_day.get(b_day, 0) + mins
        planned_by_track_secs[b.track_id] = (
            planned_by_track_secs.get(b.track_id, 0) + mins * 60
        )

    actual_by_day: dict[date, int] = {}
    actual_by_track_secs: dict[uuid.UUID | None, int] = {}
    actual_by_subj_secs: dict[uuid.UUID | None, int] = {}
    for s in sessions:
        s_day = s.started_at.astimezone(timezone.utc).date()
        secs = s.effective_elapsed_seconds(at_time)
        actual_by_day[s_day] = actual_by_day.get(s_day, 0) + secs
        actual_by_track_secs[s.track_id] = (
            actual_by_track_secs.get(s.track_id, 0) + secs
        )
        if s.subject_id:
            actual_by_subj_secs[s.subject_id] = (
                actual_by_subj_secs.get(s.subject_id, 0) + secs
            )

    planned_hours_day = {d: round(m / 60.0, 2) for d, m in planned_by_day.items()}
    actual_hours_day = {d: round(secs / 3600.0, 2) for d, secs in actual_by_day.items()}
    return (
        planned_hours_day,
        actual_hours_day,
        actual_by_track_secs,
        actual_by_subj_secs,
        len(sessions),
    )


@analytics_bp.get("/dashboard/summary")
@require_auth
def dashboard_summary():
    """Return Pattern 1 Analytics Dashboard cards, charts, and study panels."""
    user_id = g.current_user.id
    now = utc_now()
    today = now.date()
    tracks = ensure_default_tracks(user_id)

    # Today's plan + schedule blocks
    today_plan = DailyPlan.query.filter_by(
        user_id=user_id, plan_date=today, deleted_at=None
    ).first()
    day_profile = today_plan.day_profile if today_plan else "college"
    daily_goal_minutes = (
        today_plan.daily_goal_minutes
        if today_plan
        else g.current_user.daily_study_goal_minutes
    )

    today_start, today_end = _utc_day_bounds(today)
    today_blocks = (
        ScheduleBlock.query.filter(
            ScheduleBlock.user_id == user_id,
            ScheduleBlock.deleted_at.is_(None),
            ScheduleBlock.start_at < today_end,
            ScheduleBlock.end_at > today_start,
        )
        .order_by(ScheduleBlock.start_at.asc())
        .all()
    )
    today_planned_minutes = sum(
        b.duration_minutes
        for b in today_blocks
        if b.block_kind != "break" and b.status != "skipped"
    )

    today_sessions = StudySession.query.filter(
        StudySession.user_id == user_id,
        StudySession.deleted_at.is_(None),
        StudySession.status != "abandoned",
        StudySession.started_at >= today_start,
        StudySession.started_at < today_end,
    ).all()
    today_actual_seconds = sum(s.effective_elapsed_seconds(now) for s in today_sessions)

    # Pending & Overdue Tasks
    pending_tasks = (
        Task.query.filter(
            Task.user_id == user_id,
            Task.deleted_at.is_(None),
            Task.status.in_(("todo", "in_progress")),
        )
        .order_by(Task.priority.desc(), Task.due_at.asc().nullslast())
        .all()
    )
    overdue_tasks = [t for t in pending_tasks if t.due_at and t.due_at < now]

    # Upcoming Assessments & Task Deadlines
    upcoming_assessments = (
        Assessment.query.filter(
            Assessment.user_id == user_id,
            Assessment.deleted_at.is_(None),
            Assessment.status.in_(("upcoming", "in_progress")),
            Assessment.due_at.is_not(None),
            Assessment.due_at >= today_start,
        )
        .order_by(Assessment.due_at.asc())
        .limit(8)
        .all()
    )
    deadlines = [
        {
            "kind": "assessment",
            "title": a.title,
            "due_at": a.due_at.isoformat(),
            "track_slug": a.track.slug if a.track else None,
            "assessment_type": a.assessment_type,
        }
        for a in upcoming_assessments
    ]
    for t in pending_tasks:
        if t.due_at and t.due_at >= today_start:
            deadlines.append(
                {
                    "kind": "task",
                    "title": t.title,
                    "due_at": t.due_at.isoformat(),
                    "track_slug": t.track.slug if t.track else None,
                    "energy_level": t.energy_level,
                }
            )
    deadlines.sort(key=lambda d: d["due_at"])

    # Due Revisions (overdue + due today) + weak count
    rev_topics = Topic.query.filter_by(user_id=user_id, deleted_at=None).all()
    due_rev_count = 0
    overdue_rev_count = 0
    weak_count = 0
    for topic in rev_topics:
        if topic.is_weak:
            weak_count += 1
        if topic.revision_status in ("due", "scheduled"):
            if topic.next_revision_date and topic.next_revision_date < today:
                overdue_rev_count += 1
                due_rev_count += 1
            elif topic.next_revision_date == today or topic.revision_status == "due":
                due_rev_count += 1

    # 7-Day Planned vs. Actual Bar Series + Track Distribution Donut
    week_start = today - timedelta(days=6)
    (
        planned_day,
        actual_day,
        actual_by_track_secs,
        _,
        _,
    ) = _compute_planned_and_actual(user_id, week_start, today, now)

    weekly_series = []
    for offset in range(7):
        d = week_start + timedelta(days=offset)
        weekly_series.append(
            {
                "date": d.isoformat(),
                "label": d.strftime("%a"),
                "planned_hours": planned_day.get(d, 0.0),
                "actual_hours": actual_day.get(d, 0.0),
            }
        )

    track_distribution = [
        {
            "slug": tr.slug,
            "name": tr.name,
            "color": tr.color,
            "actual_hours": round(actual_by_track_secs.get(tr.id, 0) / 3600.0, 2),
        }
        for tr in tracks
    ]

    active_sess = StudySession.query.filter(
        StudySession.user_id == user_id,
        StudySession.deleted_at.is_(None),
        StudySession.status.in_(("running", "paused")),
    ).first()

    return (
        jsonify(
            {
                "today": today.isoformat(),
                "day_profile": day_profile,
                "daily_goal_minutes": daily_goal_minutes,
                "today_planned_minutes": today_planned_minutes,
                "today_actual_seconds": today_actual_seconds,
                "tasks_summary": {
                    "pending_count": len(pending_tasks),
                    "overdue_count": len(overdue_tasks),
                    "items": [t.to_dict() for t in pending_tasks[:6]],
                },
                "deadlines": deadlines[:6],
                "revisions_summary": {
                    "due_count": due_rev_count,
                    "overdue_count": overdue_rev_count,
                    "weak_count": weak_count,
                },
                "today_schedule": [b.to_dict() for b in today_blocks],
                "gate_rotation": build_gate_rotation_payload(user_id),
                "active_timer": active_sess.to_dict(at_time=now) if active_sess else None,
                "weekly_planned_vs_actual": weekly_series,
                "track_distribution": track_distribution,
            }
        ),
        200,
    )


@analytics_bp.get("/analytics/overview")
@require_auth
def analytics_overview():
    """Return multi-chart Progress Analytics dataset across N days."""
    user_id = g.current_user.id
    try:
        days = parse_int(request.args.get("days", 14), "days", min_value=7, max_value=90) or 14
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    now = utc_now()
    today = now.date()
    start_date = today - timedelta(days=days - 1)
    tracks = ensure_default_tracks(user_id)

    (
        planned_day,
        actual_day,
        actual_by_track_secs,
        actual_by_subj_secs,
        session_count,
    ) = _compute_planned_and_actual(user_id, start_date, today, now)

    daily_series = []
    total_planned_h = 0.0
    total_actual_h = 0.0
    for offset in range(days):
        d = start_date + timedelta(days=offset)
        p_h = planned_day.get(d, 0.0)
        a_h = actual_day.get(d, 0.0)
        total_planned_h += p_h
        total_actual_h += a_h
        daily_series.append(
            {
                "date": d.isoformat(),
                "label": d.strftime("%b %d"),
                "planned_hours": p_h,
                "actual_hours": a_h,
            }
        )

    adherence_pct = (
        round((total_actual_h / total_planned_h) * 100, 1)
        if total_planned_h > 0
        else 0.0
    )

    by_track = [
        {
            "slug": tr.slug,
            "name": tr.name,
            "color": tr.color,
            "target_hours_per_week": float(tr.target_hours_per_week or 0),
            "actual_hours": round(actual_by_track_secs.get(tr.id, 0) / 3600.0, 2),
        }
        for tr in tracks
    ]

    subject_rows = (
        Subject.query.filter_by(user_id=user_id, deleted_at=None).all()
    )
    subject_map = {s.id: s for s in subject_rows}
    by_subject = []
    for sid, secs in sorted(actual_by_subj_secs.items(), key=lambda item: item[1], reverse=True):
        subj = subject_map.get(sid)
        if not subj:
            continue
        by_subject.append(
            {
                "subject_id": str(subj.id),
                "subject_name": subj.name,
                "track_slug": subj.track.slug if subj.track else None,
                "track_color": subj.track.color if subj.track else "#AEC5EB",
                "actual_hours": round(secs / 3600.0, 2),
            }
        )

    gate_track = next((t for t in tracks if t.slug == "gate"), None)
    gate_mocks = []
    if gate_track:
        mock_rows = (
            Assessment.query.filter(
                Assessment.user_id == user_id,
                Assessment.track_id == gate_track.id,
                Assessment.deleted_at.is_(None),
                Assessment.assessment_type.in_(("gate_mock", "gate_pyq_test")),
                Assessment.status == "completed",
            )
            .order_by(Assessment.updated_at.asc())
            .all()
        )
        for m in mock_rows:
            gate_mocks.append(
                {
                    "id": str(m.id),
                    "title": m.title,
                    "score": float(m.score) if m.score is not None else None,
                    "max_score": float(m.max_score) if m.max_score is not None else None,
                    "accuracy_pct": float(m.accuracy_pct) if m.accuracy_pct is not None else None,
                    "date": m.updated_at.date().isoformat(),
                }
            )

    weak_topics_rows = (
        Topic.query.join(Subject, Topic.subject_id == Subject.id)
        .filter(
            Topic.user_id == user_id,
            Topic.deleted_at.is_(None),
            Subject.deleted_at.is_(None),
            Topic.is_weak.is_(True),
        )
        .order_by(Topic.confidence_level.asc(), Topic.updated_at.desc())
        .all()
    )
    weak_topics = [
        {
            "id": str(t.id),
            "title": t.title,
            "subject_name": t.subject.name if t.subject else None,
            "track_slug": t.subject.track.slug if t.subject and t.subject.track else None,
            "confidence_level": t.confidence_level,
            "revision_status": t.revision_status,
            "next_revision_date": t.next_revision_date.isoformat() if t.next_revision_date else None,
            "concept_status": t.concept_status,
            "pyq_status": t.pyq_status,
        }
        for t in weak_topics_rows
    ]

    return (
        jsonify(
            {
                "range_days": days,
                "totals": {
                    "planned_hours": round(total_planned_h, 2),
                    "actual_hours": round(total_actual_h, 2),
                    "adherence_pct": adherence_pct,
                    "session_count": session_count,
                },
                "daily_series": daily_series,
                "by_track": by_track,
                "by_subject": by_subject[:10],
                "gate_mocks": gate_mocks,
                "weak_topics": weak_topics,
            }
        ),
        200,
    )
