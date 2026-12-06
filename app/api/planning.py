"""Phase 3 REST endpoints: Tasks (with PDF/TXT export), Study Patterns, Daily Plans, Schedule Blocks & Calendar."""

from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta, timezone

from flask import Blueprint, Response, g, jsonify, request
from sqlalchemy import func

from app.auth.security import require_auth
from app.extensions import db
from app.models.academics import Assessment, StudyTrack, Subject, Topic
from app.models.planning import (
    BLOCK_KINDS,
    BLOCK_STATUSES,
    DAY_PROFILES,
    ENERGY_LEVELS,
    TASK_STATUSES,
    DailyPlan,
    ScheduleBlock,
    StudyPattern,
    Task,
)
from app.models.user import utc_now
from app.services.academics import (
    build_gate_rotation_payload,
    ensure_default_tracks,
    parse_int,
    parse_iso_date,
    parse_iso_datetime,
    parse_uuid,
)
from app.services.task_export import export_tasks_pdf, export_tasks_txt
from app.services.timeutils import (
    get_user_zone,
    local_day_bounds_utc,
    parse_iso_datetime_in_tz,
)

planning_bp = Blueprint("planning", __name__)


def _bad_request(message: str):
    return jsonify({"error": message}), 400


def _resolve_track_optional(
    user_id: uuid.UUID, *, track_id: object = None, track_slug: object = None
) -> StudyTrack | None:
    if not track_id and not track_slug:
        return None
    ensure_default_tracks(user_id)
    if track_id:
        tid = parse_uuid(track_id, "track_id")
        track = StudyTrack.query.filter_by(
            id=tid, user_id=user_id, deleted_at=None
        ).first()
        if not track:
            raise ValueError("track_id not found.")
        return track
    track = StudyTrack.query.filter_by(
        slug=str(track_slug).strip().lower(), user_id=user_id, deleted_at=None
    ).first()
    if not track:
        raise ValueError("track_slug not found.")
    return track


def _scheduled_block_counts(user_id: uuid.UUID, task_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    if not task_ids:
        return {}
    rows = (
        db.session.query(ScheduleBlock.task_id, func.count(ScheduleBlock.id))
        .filter(
            ScheduleBlock.user_id == user_id,
            ScheduleBlock.deleted_at.is_(None),
            ScheduleBlock.task_id.in_(task_ids),
        )
        .group_by(ScheduleBlock.task_id)
        .all()
    )
    return {tid: cnt for tid, cnt in rows if tid is not None}


def _apply_task_filters(query, user_id: uuid.UUID, args):
    """Apply shared query filters for /tasks and /tasks/export."""
    if ids_raw := args.get("ids"):
        parsed_ids = [
            parse_uuid(item.strip(), "ids")
            for item in ids_raw.split(",")
            if item.strip()
        ]
        if parsed_ids:
            query = query.filter(Task.id.in_(parsed_ids))

    if status_raw := args.get("status"):
        statuses = [s.strip() for s in status_raw.split(",") if s.strip()]
        query = query.filter(Task.status.in_(statuses))
    elif args.get("pending_only") == "true":
        query = query.filter(Task.status.in_(("todo", "in_progress")))

    if track_slug := args.get("track_slug"):
        track = _resolve_track_optional(user_id, track_slug=track_slug)
        if track:
            query = query.filter(Task.track_id == track.id)
    elif track_id := args.get("track_id"):
        track = _resolve_track_optional(user_id, track_id=track_id)
        if track:
            query = query.filter(Task.track_id == track.id)

    if category := args.get("category"):
        query = query.filter(Task.category == category.strip())
    if priority := args.get("priority"):
        prio = parse_int(priority, "priority", min_value=1, max_value=4)
        if prio is not None:
            query = query.filter(Task.priority == prio)
    if energy := args.get("energy_level"):
        energy_val = energy.strip().lower()
        if energy_val not in ENERGY_LEVELS:
            raise ValueError(f"energy_level must be one of {ENERGY_LEVELS}.")
        query = query.filter(Task.energy_level == energy_val)
    if args.get("overdue") == "true":
        query = query.filter(
            Task.due_at.is_not(None),
            Task.due_at < utc_now(),
            Task.status.in_(("todo", "in_progress")),
        )
    if args.get("unscheduled") == "true":
        scheduled_task_subq = (
            db.session.query(ScheduleBlock.task_id)
            .filter(
                ScheduleBlock.user_id == user_id,
                ScheduleBlock.deleted_at.is_(None),
                ScheduleBlock.task_id.is_not(None),
            )
            .subquery()
        )
        query = query.filter(~Task.id.in_(db.session.query(scheduled_task_subq.c.task_id)))

    return query


# ---------------------------------------------------------------------------
# Tasks (Unscheduled Backlog + PDF/TXT Export)
# ---------------------------------------------------------------------------


@planning_bp.get("/tasks")
@require_auth
def list_tasks():
    """List tasks with optional status, track, category, priority, energy, overdue, and unscheduled filters."""
    user_id = g.current_user.id
    query = Task.query.filter_by(user_id=user_id, deleted_at=None)
    try:
        query = _apply_task_filters(query, user_id, request.args)
    except ValueError as exc:
        return _bad_request(str(exc))

    tasks = query.order_by(
        Task.priority.desc(),
        Task.due_at.asc().nullslast(),
        Task.created_at.desc(),
    ).all()
    counts = _scheduled_block_counts(user_id, [t.id for t in tasks])
    return (
        jsonify(
            {"tasks": [t.to_dict(scheduled_blocks_count=counts.get(t.id, 0)) for t in tasks]}
        ),
        200,
    )


@planning_bp.post("/tasks")
@require_auth
def create_task():
    """Create an unscheduled task (never auto-creates a calendar time block)."""
    user_id = g.current_user.id
    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    if not title:
        return _bad_request("Task title is required.")

    try:
        track = _resolve_track_optional(
            user_id,
            track_id=data.get("track_id"),
            track_slug=data.get("track_slug"),
        )
        subject_id = None
        if data.get("subject_id"):
            sid = parse_uuid(data["subject_id"], "subject_id")
            subj = Subject.query.filter_by(
                id=sid, user_id=user_id, deleted_at=None
            ).first()
            if not subj:
                return _bad_request("subject_id not found.")
            subject_id = subj.id
            if not track:
                track = subj.track

        topic_id = None
        if data.get("topic_id"):
            tid = parse_uuid(data["topic_id"], "topic_id")
            topic = Topic.query.filter_by(
                id=tid, user_id=user_id, deleted_at=None
            ).first()
            if not topic:
                return _bad_request("topic_id not found.")
            topic_id = topic.id

        priority = parse_int(data.get("priority", 2), "priority", min_value=1, max_value=4)
        energy = (data.get("energy_level") or "medium").strip().lower()
        if energy not in ENERGY_LEVELS:
            return _bad_request(f"energy_level must be one of {ENERGY_LEVELS}.")

        status = (data.get("status") or "todo").strip()
        if status not in TASK_STATUSES:
            return _bad_request(f"status must be one of {TASK_STATUSES}.")

        due_at = parse_iso_datetime_in_tz(
            data.get("due_at"), "due_at", default_tz=get_user_zone(g.current_user)
        )
        estimated_minutes = parse_int(
            data.get("estimated_minutes"), "estimated_minutes", min_value=1, max_value=1440
        )
        tags = data.get("tags") or []
        if not isinstance(tags, list):
            return _bad_request("tags must be a list.")
    except ValueError as exc:
        return _bad_request(str(exc))

    now = utc_now()
    task = Task(
        user_id=user_id,
        track_id=track.id if track else None,
        subject_id=subject_id,
        topic_id=topic_id,
        title=title[:200],
        description=data.get("description"),
        category=(data.get("category") or "").strip()[:48] or None,
        priority=priority if priority is not None else 2,
        energy_level=energy,
        status=status,
        due_at=due_at,
        estimated_minutes=estimated_minutes,
        completed_at=now if status == "done" else None,
        tags=[str(t).strip()[:32] for t in tags if str(t).strip()],
    )
    db.session.add(task)
    db.session.commit()
    return jsonify({"task": task.to_dict(scheduled_blocks_count=0)}), 201


@planning_bp.patch("/tasks/<uuid:task_id>")
@require_auth
def update_task(task_id: uuid.UUID):
    """Update task attributes or status."""
    user_id = g.current_user.id
    task = Task.query.filter_by(id=task_id, user_id=user_id, deleted_at=None).first()
    if not task:
        return jsonify({"error": "Task not found."}), 404

    data = request.get_json(silent=True) or {}
    now = utc_now()

    try:
        if "title" in data:
            title = (data["title"] or "").strip()
            if not title:
                return _bad_request("title cannot be empty.")
            task.title = title[:200]
        if "description" in data:
            task.description = data["description"]
        if "category" in data:
            task.category = (data["category"] or "").strip()[:48] or None
        if "track_id" in data or "track_slug" in data:
            if data.get("track_id") is None and data.get("track_slug") is None:
                task.track_id = None
            else:
                tr = _resolve_track_optional(
                    user_id,
                    track_id=data.get("track_id"),
                    track_slug=data.get("track_slug"),
                )
                task.track_id = tr.id if tr else None
        if "priority" in data:
            prio = parse_int(data["priority"], "priority", min_value=1, max_value=4)
            if prio is not None:
                task.priority = prio
        if "energy_level" in data:
            energy = (data["energy_level"] or "").strip().lower()
            if energy not in ENERGY_LEVELS:
                return _bad_request(f"energy_level must be one of {ENERGY_LEVELS}.")
            task.energy_level = energy
        if "status" in data:
            status = (data["status"] or "").strip()
            if status not in TASK_STATUSES:
                return _bad_request(f"status must be one of {TASK_STATUSES}.")
            task.status = status
            task.completed_at = task.completed_at or now if status == "done" else None
        if "due_at" in data:
            task.due_at = parse_iso_datetime_in_tz(
                data["due_at"], "due_at", default_tz=get_user_zone(g.current_user)
            )
        if "estimated_minutes" in data:
            task.estimated_minutes = parse_int(
                data["estimated_minutes"], "estimated_minutes", min_value=1, max_value=1440
            )
        if "tags" in data:
            if not isinstance(data["tags"], list):
                return _bad_request("tags must be a list.")
            task.tags = [str(t).strip()[:32] for t in data["tags"] if str(t).strip()]
    except ValueError as exc:
        return _bad_request(str(exc))

    db.session.commit()
    counts = _scheduled_block_counts(user_id, [task.id])
    return jsonify({"task": task.to_dict(scheduled_blocks_count=counts.get(task.id, 0))}), 200


@planning_bp.delete("/tasks/<uuid:task_id>")
@require_auth
def delete_task(task_id: uuid.UUID):
    """Soft-delete a task."""
    task = Task.query.filter_by(
        id=task_id, user_id=g.current_user.id, deleted_at=None
    ).first()
    if not task:
        return jsonify({"error": "Task not found."}), 404

    task.deleted_at = utc_now()
    db.session.commit()
    return jsonify({"status": "deleted", "task_id": str(task.id)}), 200


@planning_bp.get("/tasks/export")
@require_auth
def export_tasks():
    """Export filtered or selected tasks to PDF (ReportLab) or UTF-8 TXT."""
    user_id = g.current_user.id
    fmt = (request.args.get("format") or "txt").strip().lower()
    if fmt not in ("pdf", "txt"):
        return _bad_request("format must be 'pdf' or 'txt'.")

    query = Task.query.filter_by(user_id=user_id, deleted_at=None)
    args = request.args.to_dict()
    if not args.get("status") and not args.get("ids"):
        args["pending_only"] = "true"

    try:
        query = _apply_task_filters(query, user_id, args)
    except ValueError as exc:
        return _bad_request(str(exc))

    tasks = query.order_by(
        Task.priority.desc(),
        Task.due_at.asc().nullslast(),
        Task.created_at.asc(),
    ).all()

    summary_parts = []
    for key in ("track_slug", "category", "energy_level", "priority", "status"):
        if args.get(key):
            summary_parts.append(f"{key}={args[key]}")
    if args.get("ids"):
        summary_parts.append("selected_only")
    filter_summary = ", ".join(summary_parts) if summary_parts else "pending_tasks"

    if fmt == "pdf":
        payload = export_tasks_pdf(tasks, filter_summary)
        return Response(
            payload,
            status=200,
            mimetype="application/pdf",
            headers={
                "Content-Disposition": 'attachment; filename="study_tasks.pdf"',
                "Cache-Control": "no-store",
            },
        )

    payload = export_tasks_txt(tasks, filter_summary)
    return Response(
        payload,
        status=200,
        mimetype="text/plain; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="study_tasks.txt"',
            "Cache-Control": "no-store",
        },
    )


# ---------------------------------------------------------------------------
# Editable Study Patterns (Day Profiles)
# ---------------------------------------------------------------------------


@planning_bp.get("/study-patterns")
@require_auth
def list_study_patterns():
    """List user's editable daily/weekly study patterns."""
    patterns = (
        StudyPattern.query.filter_by(user_id=g.current_user.id, deleted_at=None)
        .order_by(StudyPattern.day_profile.asc(), StudyPattern.name.asc())
        .all()
    )
    return jsonify({"patterns": [p.to_dict() for p in patterns]}), 200


@planning_bp.post("/study-patterns")
@require_auth
def create_study_pattern():
    """Create an editable study pattern template for a day profile."""
    user_id = g.current_user.id
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    if not name:
        return _bad_request("Pattern name is required.")

    day_profile = (data.get("day_profile") or "college").strip().lower()
    if day_profile not in DAY_PROFILES:
        return _bad_request(f"day_profile must be one of {DAY_PROFILES}.")

    try:
        target_minutes = parse_int(
            data.get("target_minutes", 240), "target_minutes", min_value=30, max_value=960
        )
    except ValueError as exc:
        return _bad_request(str(exc))

    slots = data.get("template_slots") or []
    if not isinstance(slots, list):
        return _bad_request("template_slots must be a list.")

    pattern = StudyPattern(
        user_id=user_id,
        name=name[:80],
        day_profile=day_profile,
        target_minutes=target_minutes or 240,
        template_slots=slots,
        is_active=bool(data.get("is_active", False)),
    )
    db.session.add(pattern)
    db.session.commit()
    return jsonify({"pattern": pattern.to_dict()}), 201


@planning_bp.patch("/study-patterns/<uuid:pattern_id>")
@require_auth
def update_study_pattern(pattern_id: uuid.UUID):
    """Edit an existing study pattern."""
    pattern = StudyPattern.query.filter_by(
        id=pattern_id, user_id=g.current_user.id, deleted_at=None
    ).first()
    if not pattern:
        return jsonify({"error": "Study pattern not found."}), 404

    data = request.get_json(silent=True) or {}
    try:
        if "name" in data:
            name = (data["name"] or "").strip()
            if not name:
                return _bad_request("name cannot be empty.")
            pattern.name = name[:80]
        if "day_profile" in data:
            dp = (data["day_profile"] or "").strip().lower()
            if dp not in DAY_PROFILES:
                return _bad_request(f"day_profile must be one of {DAY_PROFILES}.")
            pattern.day_profile = dp
        if "target_minutes" in data:
            mins = parse_int(data["target_minutes"], "target_minutes", min_value=30, max_value=960)
            if mins is not None:
                pattern.target_minutes = mins
        if "template_slots" in data:
            if not isinstance(data["template_slots"], list):
                return _bad_request("template_slots must be a list.")
            pattern.template_slots = data["template_slots"]
        if "is_active" in data:
            pattern.is_active = bool(data["is_active"])
    except ValueError as exc:
        return _bad_request(str(exc))

    db.session.commit()
    return jsonify({"pattern": pattern.to_dict()}), 200


@planning_bp.delete("/study-patterns/<uuid:pattern_id>")
@require_auth
def delete_study_pattern(pattern_id: uuid.UUID):
    """Soft-delete a study pattern."""
    pattern = StudyPattern.query.filter_by(
        id=pattern_id, user_id=g.current_user.id, deleted_at=None
    ).first()
    if not pattern:
        return jsonify({"error": "Study pattern not found."}), 404
    pattern.deleted_at = utc_now()
    db.session.commit()
    return jsonify({"status": "deleted", "pattern_id": str(pattern.id)}), 200


# ---------------------------------------------------------------------------
# Daily Plans, Pattern Application & Task Suggestions
# ---------------------------------------------------------------------------


@planning_bp.get("/daily-plans/<string:plan_date_str>")
@require_auth
def get_daily_plan(plan_date_str: str):
    """Fetch a date's daily plan, its schedule blocks, and GATE anchor reminder."""
    user_id = g.current_user.id
    user_tz = get_user_zone(g.current_user)
    try:
        plan_date = parse_iso_date(plan_date_str, "plan_date")
        if plan_date is None:
            return _bad_request("plan_date must be YYYY-MM-DD.")
    except ValueError as exc:
        return _bad_request(str(exc))

    plan = DailyPlan.query.filter_by(
        user_id=user_id, plan_date=plan_date, deleted_at=None
    ).first()

    day_start, day_end = local_day_bounds_utc(plan_date, user_tz)
    blocks = (
        ScheduleBlock.query.filter(
            ScheduleBlock.user_id == user_id,
            ScheduleBlock.deleted_at.is_(None),
            ScheduleBlock.start_at < day_end,
            ScheduleBlock.end_at > day_start,
        )
        .order_by(ScheduleBlock.start_at.asc())
        .all()
    )

    plan_payload = (
        plan.to_dict()
        if plan
        else {
            "id": None,
            "plan_date": plan_date.isoformat(),
            "day_profile": "college",
            "pattern_id": None,
            "daily_goal_minutes": g.current_user.daily_study_goal_minutes,
            "anchor_note": None,
            "top_priorities": [],
            "reflection_notes": None,
            "mood_energy": None,
        }
    )

    return (
        jsonify(
            {
                "daily_plan": plan_payload,
                "blocks": [b.to_dict() for b in blocks],
                "gate_rotation": build_gate_rotation_payload(user_id),
            }
        ),
        200,
    )


@planning_bp.put("/daily-plans/<string:plan_date_str>")
@require_auth
def upsert_daily_plan(plan_date_str: str):
    """Create or update a daily plan (profile, goal, top priorities, reflection, mood)."""
    user_id = g.current_user.id
    try:
        plan_date = parse_iso_date(plan_date_str, "plan_date")
        if plan_date is None:
            return _bad_request("plan_date must be YYYY-MM-DD.")
    except ValueError as exc:
        return _bad_request(str(exc))

    data = request.get_json(silent=True) or {}
    plan = DailyPlan.query.filter_by(
        user_id=user_id, plan_date=plan_date, deleted_at=None
    ).first()
    if not plan:
        plan = DailyPlan(
            user_id=user_id,
            plan_date=plan_date,
            daily_goal_minutes=g.current_user.daily_study_goal_minutes,
        )
        db.session.add(plan)

    try:
        if "day_profile" in data:
            dp = (data["day_profile"] or "").strip().lower()
            if dp not in DAY_PROFILES:
                return _bad_request(f"day_profile must be one of {DAY_PROFILES}.")
            plan.day_profile = dp
        if "pattern_id" in data:
            if data["pattern_id"]:
                pid = parse_uuid(data["pattern_id"], "pattern_id")
                pat = StudyPattern.query.filter_by(
                    id=pid, user_id=user_id, deleted_at=None
                ).first()
                if not pat:
                    return _bad_request("pattern_id not found.")
                plan.pattern_id = pat.id
            else:
                plan.pattern_id = None
        if "daily_goal_minutes" in data:
            mins = parse_int(
                data["daily_goal_minutes"],
                "daily_goal_minutes",
                min_value=15,
                max_value=960,
            )
            if mins is not None:
                plan.daily_goal_minutes = mins
        if "anchor_note" in data:
            plan.anchor_note = (data["anchor_note"] or "").strip()[:200] or None
        if "top_priorities" in data:
            if not isinstance(data["top_priorities"], list):
                return _bad_request("top_priorities must be a list.")
            plan.top_priorities = [
                str(item).strip()[:160] for item in data["top_priorities"] if str(item).strip()
            ]
        if "reflection_notes" in data:
            plan.reflection_notes = data["reflection_notes"]
        if "mood_energy" in data:
            plan.mood_energy = parse_int(
                data["mood_energy"], "mood_energy", min_value=1, max_value=5
            )
    except ValueError as exc:
        return _bad_request(str(exc))

    db.session.commit()
    return jsonify({"daily_plan": plan.to_dict()}), 200


@planning_bp.post("/daily-plans/<string:plan_date_str>/apply-pattern")
@require_auth
def apply_pattern_to_day(plan_date_str: str):
    """Apply an editable StudyPattern's template slots as ScheduleBlocks for a date."""
    user_id = g.current_user.id
    try:
        plan_date = parse_iso_date(plan_date_str, "plan_date")
        if plan_date is None:
            return _bad_request("plan_date must be YYYY-MM-DD.")
        data = request.get_json(silent=True) or {}
        pattern_id = parse_uuid(data.get("pattern_id"), "pattern_id")
    except ValueError as exc:
        return _bad_request(str(exc))

    pattern = StudyPattern.query.filter_by(
        id=pattern_id, user_id=user_id, deleted_at=None
    ).first()
    if not pattern:
        return jsonify({"error": "Study pattern not found."}), 404

    plan = DailyPlan.query.filter_by(
        user_id=user_id, plan_date=plan_date, deleted_at=None
    ).first()
    if not plan:
        plan = DailyPlan(user_id=user_id, plan_date=plan_date)
        db.session.add(plan)

    plan.day_profile = pattern.day_profile
    plan.pattern_id = pattern.id
    plan.daily_goal_minutes = pattern.target_minutes
    db.session.flush()

    user_tz = get_user_zone(g.current_user)
    created_blocks = []
    for slot in pattern.template_slots or []:
        start_hhmm = str(slot.get("start_time") or "")
        end_hhmm = str(slot.get("end_time") or "")
        title = str(slot.get("title") or "").strip()
        if not start_hhmm or not end_hhmm or not title:
            continue
        try:
            sh, sm = [int(x) for x in start_hhmm.split(":")[:2]]
            eh, em = [int(x) for x in end_hhmm.split(":")[:2]]
            start_dt = datetime.combine(plan_date, time(sh, sm), tzinfo=user_tz).astimezone(
                timezone.utc
            )
            end_dt = datetime.combine(plan_date, time(eh, em), tzinfo=user_tz).astimezone(
                timezone.utc
            )
        except (ValueError, TypeError):
            continue
        if end_dt <= start_dt:
            continue

        block_kind = str(slot.get("block_kind") or "planned_study")
        if block_kind not in BLOCK_KINDS:
            block_kind = "planned_study"
        energy = str(slot.get("energy_level") or "medium").lower()
        if energy not in ENERGY_LEVELS:
            energy = "medium"

        track = None
        if slot.get("track_slug"):
            track = _resolve_track_optional(user_id, track_slug=slot["track_slug"])

        blk = ScheduleBlock(
            user_id=user_id,
            daily_plan_id=plan.id,
            track_id=track.id if track else None,
            title=title[:200],
            block_kind=block_kind,
            is_fixed=bool(slot.get("is_fixed", block_kind == "fixed_commitment")),
            energy_level=energy,
            start_at=start_dt,
            end_at=end_dt,
            status="planned",
        )
        db.session.add(blk)
        created_blocks.append(blk)

    db.session.commit()
    return (
        jsonify(
            {
                "daily_plan": plan.to_dict(),
                "created_blocks": [b.to_dict() for b in created_blocks],
            }
        ),
        201,
    )


@planning_bp.get("/daily-plans/<string:plan_date_str>/suggestions")
@require_auth
def suggest_tasks_for_day(plan_date_str: str):
    """Suggest unscheduled pending tasks that fit flexible windows or available free time."""
    user_id = g.current_user.id
    try:
        plan_date = parse_iso_date(plan_date_str, "plan_date")
        if plan_date is None:
            return _bad_request("plan_date must be YYYY-MM-DD.")
    except ValueError as exc:
        return _bad_request(str(exc))

    user_tz = get_user_zone(g.current_user)
    day_start, day_end = local_day_bounds_utc(plan_date, user_tz)
    blocks = (
        ScheduleBlock.query.filter(
            ScheduleBlock.user_id == user_id,
            ScheduleBlock.deleted_at.is_(None),
            ScheduleBlock.start_at < day_end,
            ScheduleBlock.end_at > day_start,
        )
        .order_by(ScheduleBlock.start_at.asc())
        .all()
    )

    # Identify open flexible windows OR free gaps between 07:00 and 22:00 in user's local timezone
    windows = []
    for b in blocks:
        if b.block_kind == "flexible_window" and b.status == "planned":
            windows.append(
                {
                    "start_at": b.start_at,
                    "end_at": b.end_at,
                    "duration_minutes": b.duration_minutes,
                    "energy_level": b.energy_level,
                    "source": b.title,
                }
            )

    if not windows:
        cursor = datetime.combine(plan_date, time(7, 0), tzinfo=user_tz).astimezone(
            timezone.utc
        )
        end_of_day = datetime.combine(plan_date, time(22, 0), tzinfo=user_tz).astimezone(
            timezone.utc
        )
        for b in blocks:
            if b.start_at > cursor:
                gap_mins = int((min(b.start_at, end_of_day) - cursor).total_seconds() // 60)
                if gap_mins >= 25:
                    windows.append(
                        {
                            "start_at": cursor,
                            "end_at": min(b.start_at, end_of_day),
                            "duration_minutes": gap_mins,
                            "energy_level": None,
                            "source": "Open Free Window",
                        }
                    )
            if b.end_at > cursor:
                cursor = b.end_at
        if cursor < end_of_day:
            gap_mins = int((end_of_day - cursor).total_seconds() // 60)
            if gap_mins >= 25:
                windows.append(
                    {
                        "start_at": cursor,
                        "end_at": end_of_day,
                        "duration_minutes": gap_mins,
                        "energy_level": None,
                        "source": "Open Free Window",
                    }
                )

    scheduled_subq = (
        db.session.query(ScheduleBlock.task_id)
        .filter(
            ScheduleBlock.user_id == user_id,
            ScheduleBlock.deleted_at.is_(None),
            ScheduleBlock.task_id.is_not(None),
        )
        .subquery()
    )
    pending_tasks = (
        Task.query.filter(
            Task.user_id == user_id,
            Task.deleted_at.is_(None),
            Task.status.in_(("todo", "in_progress")),
            ~Task.id.in_(db.session.query(scheduled_subq.c.task_id)),
        )
        .order_by(Task.priority.desc(), Task.due_at.asc().nullslast())
        .all()
    )

    suggestions = []
    for win in windows:
        matching = []
        for task in pending_tasks:
            est = task.estimated_minutes or 30
            if est <= win["duration_minutes"]:
                energy_match = (
                    win["energy_level"] is None
                    or win["energy_level"] == task.energy_level
                )
                matching.append(
                    {
                        "task": task.to_dict(scheduled_blocks_count=0),
                        "energy_match": energy_match,
                    }
                )
        matching.sort(key=lambda m: (not m["energy_match"], -m["task"]["priority"]))
        if matching:
            suggestions.append(
                {
                    "window_source": win["source"],
                    "start_at": win["start_at"].isoformat(),
                    "end_at": win["end_at"].isoformat(),
                    "available_minutes": win["duration_minutes"],
                    "window_energy_level": win["energy_level"],
                    "recommended_tasks": matching[:4],
                }
            )

    return jsonify({"plan_date": plan_date.isoformat(), "suggestions": suggestions}), 200


# ---------------------------------------------------------------------------
# Schedule Blocks & Unified FullCalendar Feed
# ---------------------------------------------------------------------------


@planning_bp.get("/schedule-blocks")
@require_auth
def list_schedule_blocks():
    """List schedule blocks within an optional ISO datetime range."""
    user_id = g.current_user.id
    query = ScheduleBlock.query.filter_by(user_id=user_id, deleted_at=None)
    try:
        if start_raw := request.args.get("start"):
            start_dt = parse_iso_datetime(start_raw, "start")
            if start_dt:
                query = query.filter(ScheduleBlock.end_at > start_dt)
        if end_raw := request.args.get("end"):
            end_dt = parse_iso_datetime(end_raw, "end")
            if end_dt:
                query = query.filter(ScheduleBlock.start_at < end_dt)
    except ValueError as exc:
        return _bad_request(str(exc))

    blocks = query.order_by(ScheduleBlock.start_at.asc()).all()
    return jsonify({"schedule_blocks": [b.to_dict() for b in blocks]}), 200


@planning_bp.post("/schedule-blocks")
@require_auth
def create_schedule_block():
    """Create an explicit time-boxed schedule block (optionally linked to a Task)."""
    user_id = g.current_user.id
    data = request.get_json(silent=True) or {}

    user_tz = get_user_zone(g.current_user)
    try:
        start_at = parse_iso_datetime_in_tz(
            data.get("start_at"), "start_at", default_tz=user_tz
        )
        end_at = parse_iso_datetime_in_tz(
            data.get("end_at"), "end_at", default_tz=user_tz
        )
        if not start_at or not end_at:
            return _bad_request("start_at and end_at are required.")
        if end_at <= start_at:
            return _bad_request("end_at must be strictly after start_at.")

        task_id = None
        linked_task = None
        if data.get("task_id"):
            tid = parse_uuid(data["task_id"], "task_id")
            linked_task = Task.query.filter_by(
                id=tid, user_id=user_id, deleted_at=None
            ).first()
            if not linked_task:
                return _bad_request("task_id not found.")
            task_id = linked_task.id

        title = (data.get("title") or (linked_task.title if linked_task else "")).strip()
        if not title:
            return _bad_request("Block title is required.")

        block_kind = (data.get("block_kind") or "planned_study").strip()
        if block_kind not in BLOCK_KINDS:
            return _bad_request(f"block_kind must be one of {BLOCK_KINDS}.")

        energy = (
            data.get("energy_level")
            or (linked_task.energy_level if linked_task else "medium")
        ).strip().lower()
        if energy not in ENERGY_LEVELS:
            return _bad_request(f"energy_level must be one of {ENERGY_LEVELS}.")

        status = (data.get("status") or "planned").strip()
        if status not in BLOCK_STATUSES:
            return _bad_request(f"status must be one of {BLOCK_STATUSES}.")

        track = _resolve_track_optional(
            user_id,
            track_id=data.get("track_id"),
            track_slug=data.get("track_slug"),
        )
        track_id = track.id if track else (linked_task.track_id if linked_task else None)
        subject_id = None
        if data.get("subject_id"):
            sid = parse_uuid(data["subject_id"], "subject_id")
            subj = Subject.query.filter_by(
                id=sid, user_id=user_id, deleted_at=None
            ).first()
            if not subj:
                return _bad_request("subject_id not found.")
            subject_id = subj.id
        elif linked_task:
            subject_id = linked_task.subject_id

        daily_plan_id = None
        if data.get("daily_plan_id"):
            dp_id = parse_uuid(data["daily_plan_id"], "daily_plan_id")
            dp = DailyPlan.query.filter_by(
                id=dp_id, user_id=user_id, deleted_at=None
            ).first()
            if not dp:
                return _bad_request("daily_plan_id not found.")
            daily_plan_id = dp.id
    except ValueError as exc:
        return _bad_request(str(exc))

    block = ScheduleBlock(
        user_id=user_id,
        daily_plan_id=daily_plan_id,
        track_id=track_id,
        subject_id=subject_id,
        topic_id=linked_task.topic_id if linked_task else None,
        task_id=task_id,
        title=title[:200],
        block_kind=block_kind,
        is_fixed=bool(data.get("is_fixed", block_kind == "fixed_commitment")),
        energy_level=energy,
        start_at=start_at,
        end_at=end_at,
        status=status,
    )
    db.session.add(block)
    db.session.commit()
    return jsonify({"schedule_block": block.to_dict()}), 201


@planning_bp.patch("/schedule-blocks/<uuid:block_id>")
@require_auth
def update_schedule_block(block_id: uuid.UUID):
    """Update or reschedule a time block."""
    user_id = g.current_user.id
    block = ScheduleBlock.query.filter_by(
        id=block_id, user_id=user_id, deleted_at=None
    ).first()
    if not block:
        return jsonify({"error": "Schedule block not found."}), 404

    data = request.get_json(silent=True) or {}
    user_tz = get_user_zone(g.current_user)
    try:
        if "title" in data:
            title = (data["title"] or "").strip()
            if not title:
                return _bad_request("title cannot be empty.")
            block.title = title[:200]
        if "block_kind" in data:
            bk = (data["block_kind"] or "").strip()
            if bk not in BLOCK_KINDS:
                return _bad_request(f"block_kind must be one of {BLOCK_KINDS}.")
            block.block_kind = bk
        if "is_fixed" in data:
            block.is_fixed = bool(data["is_fixed"])
        if "energy_level" in data:
            energy = (data["energy_level"] or "").strip().lower()
            if energy not in ENERGY_LEVELS:
                return _bad_request(f"energy_level must be one of {ENERGY_LEVELS}.")
            block.energy_level = energy
        if "status" in data:
            status = (data["status"] or "").strip()
            if status not in BLOCK_STATUSES:
                return _bad_request(f"status must be one of {BLOCK_STATUSES}.")
            block.status = status
        new_start = (
            parse_iso_datetime_in_tz(data["start_at"], "start_at", default_tz=user_tz)
            if "start_at" in data
            else block.start_at
        )
        new_end = (
            parse_iso_datetime_in_tz(data["end_at"], "end_at", default_tz=user_tz)
            if "end_at" in data
            else block.end_at
        )
        if not new_start or not new_end or new_end <= new_start:
            return _bad_request("end_at must be strictly after start_at.")
        block.start_at = new_start
        block.end_at = new_end
    except ValueError as exc:
        return _bad_request(str(exc))

    db.session.commit()
    return jsonify({"schedule_block": block.to_dict()}), 200


@planning_bp.delete("/schedule-blocks/<uuid:block_id>")
@require_auth
def delete_schedule_block(block_id: uuid.UUID):
    """Soft-delete a schedule block without deleting any linked Task."""
    block = ScheduleBlock.query.filter_by(
        id=block_id, user_id=g.current_user.id, deleted_at=None
    ).first()
    if not block:
        return jsonify({"error": "Schedule block not found."}), 404

    block.deleted_at = utc_now()
    db.session.commit()
    return jsonify({"status": "deleted", "schedule_block_id": str(block.id)}), 200


@planning_bp.get("/calendar/events")
@require_auth
def calendar_events():
    """Unified FullCalendar feed separating time blocks from deadlines and revision dates."""
    user_id = g.current_user.id
    user_tz = get_user_zone(g.current_user)
    try:
        start_dt = parse_iso_datetime_in_tz(
            request.args.get("start"), "start", default_tz=user_tz
        )
        end_dt = parse_iso_datetime_in_tz(
            request.args.get("end"), "end", default_tz=user_tz
        )
    except ValueError as exc:
        return _bad_request(str(exc))

    now = utc_now()
    if not start_dt:
        start_dt = now - timedelta(days=30)
    if not end_dt:
        end_dt = now + timedelta(days=45)

    start_local_date = start_dt.astimezone(user_tz).date()
    end_local_date = end_dt.astimezone(user_tz).date()

    events = []

    # Layer 1: Scheduled Time Blocks
    blocks = ScheduleBlock.query.filter(
        ScheduleBlock.user_id == user_id,
        ScheduleBlock.deleted_at.is_(None),
        ScheduleBlock.end_at > start_dt,
        ScheduleBlock.start_at < end_dt,
    ).all()
    for b in blocks:
        bg = b.track.color if b.track else "#AEC5EB"
        text_color = "#FFFFFF" if bg == "#3A405A" else "#1F2433"
        if b.block_kind == "fixed_commitment":
            bg = "#685044"
            text_color = "#FFFFFF"
        elif b.block_kind == "flexible_window":
            bg = "#F9DEC9"
            text_color = "#1F2433"

        events.append(
            {
                "id": f"block:{b.id}",
                "title": b.title,
                "start": b.start_at.isoformat(),
                "end": b.end_at.isoformat(),
                "allDay": False,
                "editable": not b.is_fixed,
                "backgroundColor": bg,
                "borderColor": bg,
                "textColor": text_color,
                "extendedProps": {
                    "layer": "schedule_block",
                    "record_id": str(b.id),
                    "block_kind": b.block_kind,
                    "is_fixed": b.is_fixed,
                    "energy_level": b.energy_level,
                    "status": b.status,
                },
            }
        )

    # Layer 2: Pending Task Deadlines (all-day markers, distinct from time blocks)
    tasks_due = Task.query.filter(
        Task.user_id == user_id,
        Task.deleted_at.is_(None),
        Task.status.in_(("todo", "in_progress")),
        Task.due_at.is_not(None),
        Task.due_at >= start_dt,
        Task.due_at <= end_dt,
    ).all()
    for t in tasks_due:
        events.append(
            {
                "id": f"task:{t.id}",
                "title": f"Due: {t.title}",
                "start": t.due_at.astimezone(user_tz).date().isoformat(),
                "allDay": True,
                "editable": False,
                "backgroundColor": "#FAECE9",
                "borderColor": "#E9AFA3",
                "textColor": "#1F2433",
                "extendedProps": {
                    "layer": "task_deadline",
                    "record_id": str(t.id),
                    "priority": t.priority,
                    "energy_level": t.energy_level,
                },
            }
        )

    # Layer 3: Exams, Assessments & Projects Deadlines
    assessments = Assessment.query.filter(
        Assessment.user_id == user_id,
        Assessment.deleted_at.is_(None),
        Assessment.due_at.is_not(None),
        Assessment.due_at >= start_dt,
        Assessment.due_at <= end_dt,
    ).all()
    for a in assessments:
        events.append(
            {
                "id": f"assessment:{a.id}",
                "title": f"Exam/Assess: {a.title}",
                "start": a.due_at.astimezone(user_tz).date().isoformat(),
                "allDay": True,
                "editable": False,
                "backgroundColor": "#E9AFA3",
                "borderColor": "#685044",
                "textColor": "#1F2433",
                "extendedProps": {
                    "layer": "assessment_deadline",
                    "record_id": str(a.id),
                    "assessment_type": a.assessment_type,
                    "status": a.status,
                },
            }
        )

    # Layer 4: User-Scheduled Topic Revision Dates
    revisions = Topic.query.filter(
        Topic.user_id == user_id,
        Topic.deleted_at.is_(None),
        Topic.revision_status.in_(("due", "scheduled")),
        Topic.next_revision_date.is_not(None),
        Topic.next_revision_date >= start_local_date,
        Topic.next_revision_date <= end_local_date,
    ).all()
    for r in revisions:
        events.append(
            {
                "id": f"revision:{r.id}",
                "title": f"Revise: {r.title}",
                "start": r.next_revision_date.isoformat(),
                "allDay": True,
                "editable": False,
                "backgroundColor": "#F9DEC9",
                "borderColor": "#685044",
                "textColor": "#1F2433",
                "extendedProps": {
                    "layer": "revision_due",
                    "record_id": str(r.id),
                    "is_weak": r.is_weak,
                },
            }
        )

    return jsonify({"events": events}), 200
