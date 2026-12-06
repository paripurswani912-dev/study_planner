"""Phase 7 offline synchronization endpoints: /sync/pull and idempotent /sync/push with conflict detection."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal

from flask import Blueprint, g, jsonify, request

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
    Task,
)
from app.models.resources import RESOURCE_TYPES, Resource
from app.models.sync import SYNC_ENTITY_TYPES, SyncMutationLog
from app.models.tracking import RevisionLog, StudySession
from app.models.user import utc_now
from app.services.academics import (
    ensure_default_tracks,
    parse_int,
    parse_iso_date,
    parse_uuid,
)
from app.services.timeutils import get_user_zone, parse_iso_datetime_in_tz

sync_bp = Blueprint("sync", __name__)


def _serialize_sync_row(row, extra: dict | None = None) -> dict:
    data = row.to_dict()
    if extra:
        data.update(extra)
    deleted_at = getattr(row, "deleted_at", None)
    data["deleted"] = deleted_at is not None
    data["deleted_at"] = deleted_at.isoformat() if deleted_at else None
    return data


@sync_bp.get("/sync/pull")
@require_auth
def sync_pull():
    """Return incremental entity snapshots created, updated, or soft-deleted since a cursor."""
    user_id = g.current_user.id
    user_tz = get_user_zone(g.current_user)
    since_raw = request.args.get("since")
    since_dt = None
    if since_raw:
        try:
            since_dt = parse_iso_datetime_in_tz(since_raw, "since", default_tz=timezone.utc)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

    ensure_default_tracks(user_id)
    now = utc_now()

    def _fetch(model):
        q = model.query.filter_by(user_id=user_id)
        if since_dt is not None:
            q = q.filter(model.updated_at > since_dt)
        return q.order_by(model.updated_at.asc()).all()

    changes = {
        "study_tracks": [_serialize_sync_row(r) for r in _fetch(StudyTrack)],
        "subjects": [
            _serialize_sync_row(r.to_dict(include_progress=False))
            if False
            else dict(r.to_dict(include_progress=False), deleted=r.deleted_at is not None, deleted_at=r.deleted_at.isoformat() if r.deleted_at else None)
            for r in _fetch(Subject)
        ],
        "topics": [_serialize_sync_row(r) for r in _fetch(Topic)],
        "assessments": [_serialize_sync_row(r) for r in _fetch(Assessment)],
        "tasks": [_serialize_sync_row(r) for r in _fetch(Task)],
        "daily_plans": [_serialize_sync_row(r) for r in _fetch(DailyPlan)],
        "schedule_blocks": [_serialize_sync_row(r) for r in _fetch(ScheduleBlock)],
        "study_sessions": [_serialize_sync_row(r) for r in _fetch(StudySession)],
        "revision_logs": [_serialize_sync_row(r) for r in _fetch(RevisionLog)],
        "resources": [_serialize_sync_row(r) for r in _fetch(Resource)],
    }

    return (
        jsonify(
            {
                "server_now": now.isoformat().replace("+00:00", "Z"),
                "timezone": str(user_tz),
                "since": since_dt.isoformat() if since_dt else None,
                "changes": changes,
            }
        ),
        200,
    )


def _resolve_track_id(user_id: uuid.UUID, payload: dict) -> uuid.UUID | None:
    if payload.get("track_id"):
        tid = parse_uuid(payload["track_id"], "track_id")
        tr = StudyTrack.query.filter_by(id=tid, user_id=user_id, deleted_at=None).first()
        if not tr:
            raise ValueError("track_id not found.")
        return tr.id
    if payload.get("track_slug"):
        ensure_default_tracks(user_id)
        tr = StudyTrack.query.filter_by(
            slug=str(payload["track_slug"]).strip().lower(),
            user_id=user_id,
            deleted_at=None,
        ).first()
        if not tr:
            raise ValueError("track_slug not found.")
        return tr.id
    return None


def _apply_task_upsert(
    user_id: uuid.UUID, entity_id: uuid.UUID, payload: dict, record: Task | None, user_tz
) -> Task:
    now = utc_now()
    if record is None:
        title = (payload.get("title") or "").strip()
        if not title:
            raise ValueError("Task title is required.")
        record = Task(id=entity_id, user_id=user_id, title=title[:200])
        db.session.add(record)
    elif "title" in payload:
        title = (payload.get("title") or "").strip()
        if not title:
            raise ValueError("Task title cannot be empty.")
        record.title = title[:200]

    if "track_id" in payload or "track_slug" in payload:
        record.track_id = _resolve_track_id(user_id, payload)
    if "description" in payload:
        record.description = payload["description"]
    if "category" in payload:
        record.category = (payload["category"] or "").strip()[:48] or None
    if "priority" in payload:
        record.priority = parse_int(payload["priority"], "priority", min_value=1, max_value=4) or 2
    if "energy_level" in payload:
        energy = (payload["energy_level"] or "medium").strip().lower()
        if energy not in ENERGY_LEVELS:
            raise ValueError(f"energy_level must be one of {ENERGY_LEVELS}.")
        record.energy_level = energy
    if "status" in payload:
        status = (payload["status"] or "todo").strip()
        if status not in TASK_STATUSES:
            raise ValueError(f"status must be one of {TASK_STATUSES}.")
        record.status = status
        record.completed_at = record.completed_at or now if status == "done" else None
    if "estimated_minutes" in payload:
        record.estimated_minutes = parse_int(
            payload["estimated_minutes"], "estimated_minutes", min_value=1, max_value=1440
        )
    if "due_at" in payload:
        record.due_at = parse_iso_datetime_in_tz(
            payload["due_at"], "due_at", default_tz=user_tz
        )
    record.deleted_at = None
    return record


def _apply_topic_upsert(
    user_id: uuid.UUID, entity_id: uuid.UUID, payload: dict, record: Topic | None
) -> Topic:
    now = utc_now()
    if record is None:
        subj_id = parse_uuid(payload.get("subject_id"), "subject_id")
        subj = Subject.query.filter_by(id=subj_id, user_id=user_id, deleted_at=None).first()
        if not subj:
            raise ValueError("subject_id not found.")
        title = (payload.get("title") or "").strip()
        if not title:
            raise ValueError("Topic title is required.")
        record = Topic(
            id=entity_id,
            user_id=user_id,
            subject_id=subj.id,
            title=title[:200],
        )
        db.session.add(record)
    elif "title" in payload:
        title = (payload.get("title") or "").strip()
        if not title:
            raise ValueError("Topic title cannot be empty.")
        record.title = title[:200]

    if "concept_status" in payload:
        cs = str(payload["concept_status"]).strip()
        record.concept_status = cs
        record.concept_completed_at = (
            record.concept_completed_at or now if cs == "completed" else None
        )
    if "pyq_status" in payload:
        ps = str(payload["pyq_status"]).strip()
        record.pyq_status = ps
        record.pyq_completed_at = (
            record.pyq_completed_at or now if ps == "completed" else None
        )
    if "pyq_solved_count" in payload:
        record.pyq_solved_count = parse_int(payload["pyq_solved_count"], "pyq_solved_count", min_value=0) or 0
    if "revision_status" in payload:
        record.revision_status = str(payload["revision_status"]).strip()
    if "next_revision_date" in payload:
        record.next_revision_date = parse_iso_date(payload["next_revision_date"], "next_revision_date")
    if "confidence_level" in payload:
        record.confidence_level = parse_int(payload["confidence_level"], "confidence_level", min_value=0, max_value=5) or 0
    if "is_weak" in payload:
        record.is_weak = bool(payload["is_weak"])
    if "notes" in payload:
        record.notes = payload["notes"]
    record.deleted_at = None
    return record


def _apply_subject_upsert(
    user_id: uuid.UUID, entity_id: uuid.UUID, payload: dict, record: Subject | None
) -> Subject:
    if record is None:
        track_id = _resolve_track_id(user_id, payload)
        if not track_id:
            raise ValueError("track_id or track_slug is required.")
        name = (payload.get("name") or "").strip()
        if not name:
            raise ValueError("Subject name is required.")
        record = Subject(
            id=entity_id, user_id=user_id, track_id=track_id, name=name[:150]
        )
        db.session.add(record)
    elif "name" in payload:
        name = (payload.get("name") or "").strip()
        if not name:
            raise ValueError("Subject name cannot be empty.")
        record.name = name[:150]

    for str_field, limit in (("code", 32), ("semester", 32), ("category", 48), ("status", 24)):
        if str_field in payload:
            val = (payload[str_field] or "").strip()[:limit] or None
            setattr(record, str_field, val)
    if "priority" in payload:
        record.priority = parse_int(payload["priority"], "priority", min_value=1, max_value=4) or 2
    record.deleted_at = None
    return record


def _apply_schedule_block_upsert(
    user_id: uuid.UUID, entity_id: uuid.UUID, payload: dict, record: ScheduleBlock | None, user_tz
) -> ScheduleBlock:
    if record is None:
        title = (payload.get("title") or "").strip()
        start_at = parse_iso_datetime_in_tz(payload.get("start_at"), "start_at", default_tz=user_tz)
        end_at = parse_iso_datetime_in_tz(payload.get("end_at"), "end_at", default_tz=user_tz)
        if not title or not start_at or not end_at or end_at <= start_at:
            raise ValueError("ScheduleBlock requires title and valid start_at < end_at.")
        record = ScheduleBlock(
            id=entity_id,
            user_id=user_id,
            title=title[:200],
            start_at=start_at,
            end_at=end_at,
        )
        db.session.add(record)
    else:
        if "title" in payload:
            title = (payload.get("title") or "").strip()
            if not title:
                raise ValueError("title cannot be empty.")
            record.title = title[:200]
        ns = parse_iso_datetime_in_tz(payload["start_at"], "start_at", default_tz=user_tz) if "start_at" in payload else record.start_at
        ne = parse_iso_datetime_in_tz(payload["end_at"], "end_at", default_tz=user_tz) if "end_at" in payload else record.end_at
        if not ns or not ne or ne <= ns:
            raise ValueError("end_at must be strictly after start_at.")
        record.start_at = ns
        record.end_at = ne

    if "block_kind" in payload:
        bk = str(payload["block_kind"]).strip()
        if bk not in BLOCK_KINDS:
            raise ValueError(f"block_kind must be one of {BLOCK_KINDS}.")
        record.block_kind = bk
    if "energy_level" in payload:
        en = str(payload["energy_level"]).strip().lower()
        if en not in ENERGY_LEVELS:
            raise ValueError(f"energy_level must be one of {ENERGY_LEVELS}.")
        record.energy_level = en
    if "status" in payload:
        st = str(payload["status"]).strip()
        if st not in BLOCK_STATUSES:
            raise ValueError(f"status must be one of {BLOCK_STATUSES}.")
        record.status = st
    if "is_fixed" in payload:
        record.is_fixed = bool(payload["is_fixed"])
    if "track_id" in payload or "track_slug" in payload:
        record.track_id = _resolve_track_id(user_id, payload)
    record.deleted_at = None
    return record


def _apply_daily_plan_upsert(
    user_id: uuid.UUID, entity_id: uuid.UUID, payload: dict, record: DailyPlan | None
) -> DailyPlan:
    if record is None:
        plan_date = parse_iso_date(payload.get("plan_date"), "plan_date")
        if not plan_date:
            raise ValueError("plan_date is required.")
        record = DailyPlan.query.filter_by(user_id=user_id, plan_date=plan_date).first()
        if record is None:
            record = DailyPlan(id=entity_id, user_id=user_id, plan_date=plan_date)
            db.session.add(record)

    if "day_profile" in payload:
        dp = str(payload["day_profile"]).strip().lower()
        if dp not in DAY_PROFILES:
            raise ValueError(f"day_profile must be one of {DAY_PROFILES}.")
        record.day_profile = dp
    if "daily_goal_minutes" in payload:
        record.daily_goal_minutes = parse_int(payload["daily_goal_minutes"], "daily_goal_minutes", min_value=15, max_value=960) or 240
    if "top_priorities" in payload and isinstance(payload["top_priorities"], list):
        record.top_priorities = [str(x).strip()[:160] for x in payload["top_priorities"] if str(x).strip()]
    if "reflection_notes" in payload:
        record.reflection_notes = payload["reflection_notes"]
    record.deleted_at = None
    return record


def _apply_study_session_upsert(
    user_id: uuid.UUID, entity_id: uuid.UUID, payload: dict, record: StudySession | None, user_tz
) -> StudySession:
    now = utc_now()
    if record is None:
        started_at = parse_iso_datetime_in_tz(payload.get("started_at"), "started_at", default_tz=user_tz) or now
        ended_at = parse_iso_datetime_in_tz(payload.get("ended_at"), "ended_at", default_tz=user_tz)
        actual_secs = parse_int(payload.get("actual_duration_seconds"), "actual_duration_seconds", min_value=0, max_value=86400) or 0
        record = StudySession(
            id=entity_id,
            user_id=user_id,
            track_id=_resolve_track_id(user_id, payload),
            mode=str(payload.get("mode") or "manual").strip().lower(),
            status=str(payload.get("status") or "completed").strip().lower(),
            actual_duration_seconds=actual_secs,
            started_at=started_at,
            last_state_changed_at=ended_at or now,
            ended_at=ended_at or now,
            notes=payload.get("notes"),
            focus_rating=parse_int(payload.get("focus_rating"), "focus_rating", min_value=1, max_value=5),
        )
        db.session.add(record)
    else:
        if "notes" in payload:
            record.notes = payload["notes"]
        if "focus_rating" in payload:
            record.focus_rating = parse_int(payload["focus_rating"], "focus_rating", min_value=1, max_value=5)
    record.deleted_at = None
    return record


def _apply_resource_upsert(
    user_id: uuid.UUID, entity_id: uuid.UUID, payload: dict, record: Resource | None
) -> Resource:
    if record is None:
        title = (payload.get("title") or "").strip()
        if not title:
            raise ValueError("Resource title is required.")
        res_type = str(payload.get("resource_type") or "link").strip().lower()
        if res_type not in RESOURCE_TYPES:
            raise ValueError(f"resource_type must be one of {RESOURCE_TYPES}.")
        record = Resource(
            id=entity_id,
            user_id=user_id,
            track_id=_resolve_track_id(user_id, payload),
            title=title[:200],
            resource_type=res_type,
        )
        db.session.add(record)
    elif "title" in payload:
        title = (payload.get("title") or "").strip()
        if not title:
            raise ValueError("Resource title cannot be empty.")
        record.title = title[:200]

    if "external_url" in payload:
        url = (payload["external_url"] or "").strip() or None
        if url and not url.startswith(("http://", "https://")):
            raise ValueError("external_url must start with http:// or https://.")
        record.external_url = url
    if "markdown_content" in payload:
        record.markdown_content = payload["markdown_content"]
    if "is_favorite" in payload:
        record.is_favorite = bool(payload["is_favorite"])
    record.deleted_at = None
    return record


ENTITY_MODEL_MAP = {
    "subject": Subject,
    "topic": Topic,
    "task": Task,
    "daily_plan": DailyPlan,
    "schedule_block": ScheduleBlock,
    "study_session": StudySession,
    "resource": Resource,
}


@sync_bp.post("/sync/push")
@require_auth
def sync_push():
    """Replay offline outbox mutations idempotently while preventing stale overwrites."""
    user_id = g.current_user.id
    user_tz = get_user_zone(g.current_user)
    data = request.get_json(silent=True) or {}
    mutations = data.get("mutations")
    if not isinstance(mutations, list):
        return jsonify({"error": "mutations must be a list."}), 400

    device_id = None
    if data.get("device_id"):
        try:
            device_id = parse_uuid(data["device_id"], "device_id")
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

    results = []
    for item in mutations:
        if not isinstance(item, dict):
            results.append({"status": "rejected", "error": "Mutation must be an object."})
            continue

        try:
            cm_id = parse_uuid(item.get("client_mutation_id"), "client_mutation_id")
            entity_type = str(item.get("entity_type") or "").strip().lower()
            if entity_type not in SYNC_ENTITY_TYPES:
                raise ValueError(f"Unsupported entity_type '{entity_type}'.")
            entity_id = parse_uuid(item.get("entity_id"), "entity_id")
            operation = str(item.get("operation") or "upsert").strip().lower()
            if operation not in ("upsert", "delete"):
                raise ValueError("operation must be 'upsert' or 'delete'.")
            payload = item.get("payload") or {}
            if not isinstance(payload, dict):
                raise ValueError("payload must be an object.")
            base_version = parse_int(item.get("base_version"), "base_version", min_value=1)
            client_updated_at = parse_iso_datetime_in_tz(
                item.get("client_updated_at"), "client_updated_at", default_tz=timezone.utc
            )
        except ValueError as exc:
            results.append(
                {
                    "client_mutation_id": item.get("client_mutation_id"),
                    "status": "rejected",
                    "error": str(exc),
                }
            )
            continue

        existing_log = SyncMutationLog.query.filter_by(
            user_id=user_id, client_mutation_id=cm_id
        ).first()
        if existing_log:
            results.append(
                {
                    "client_mutation_id": str(cm_id),
                    "entity_type": entity_type,
                    "entity_id": str(entity_id),
                    "status": "duplicate",
                    "previous_status": existing_log.status,
                }
            )
            continue

        model_cls = ENTITY_MODEL_MAP[entity_type]
        existing_any = db.session.get(model_cls, entity_id)
        if existing_any and existing_any.user_id != user_id:
            log = SyncMutationLog(
                user_id=user_id,
                client_mutation_id=cm_id,
                device_id=device_id,
                entity_type=entity_type,
                entity_id=entity_id,
                operation=operation,
                payload=payload,
                base_version=base_version,
                status="conflict",
                conflict_reason="Entity belongs to another account.",
            )
            db.session.add(log)
            db.session.commit()
            results.append(
                {
                    "client_mutation_id": str(cm_id),
                    "entity_type": entity_type,
                    "entity_id": str(entity_id),
                    "status": "conflict",
                    "reason": "Ownership conflict.",
                }
            )
            continue

        # Conflict Check: Prevent overwriting newer server records
        conflict_reason = None
        if existing_any is not None:
            server_version = existing_any.version or 1
            if base_version is not None and base_version < server_version:
                conflict_reason = (
                    f"Stale base_version ({base_version} < server {server_version})."
                )
            elif (
                client_updated_at is not None
                and existing_any.updated_at is not None
                and client_updated_at < existing_any.updated_at
            ):
                conflict_reason = "Client timestamp is older than server updated_at."

        if conflict_reason:
            log = SyncMutationLog(
                user_id=user_id,
                client_mutation_id=cm_id,
                device_id=device_id,
                entity_type=entity_type,
                entity_id=entity_id,
                operation=operation,
                payload=payload,
                base_version=base_version,
                status="conflict",
                conflict_reason=conflict_reason,
            )
            db.session.add(log)
            db.session.commit()
            results.append(
                {
                    "client_mutation_id": str(cm_id),
                    "entity_type": entity_type,
                    "entity_id": str(entity_id),
                    "status": "conflict",
                    "reason": conflict_reason,
                    "server_record": _serialize_sync_row(existing_any)
                    if entity_type != "subject"
                    else dict(
                        existing_any.to_dict(include_progress=False),
                        deleted=existing_any.deleted_at is not None,
                    ),
                }
            )
            continue

        try:
            with db.session.begin_nested():
                with db.session.no_autoflush:
                    if operation == "delete":
                        if existing_any is not None and existing_any.deleted_at is None:
                            existing_any.deleted_at = utc_now()
                        target = existing_any
                    else:
                        if entity_type == "task":
                            target = _apply_task_upsert(
                                user_id, entity_id, payload, existing_any, user_tz
                            )
                        elif entity_type == "topic":
                            target = _apply_topic_upsert(
                                user_id, entity_id, payload, existing_any
                            )
                        elif entity_type == "subject":
                            target = _apply_subject_upsert(
                                user_id, entity_id, payload, existing_any
                            )
                        elif entity_type == "schedule_block":
                            target = _apply_schedule_block_upsert(
                                user_id, entity_id, payload, existing_any, user_tz
                            )
                        elif entity_type == "daily_plan":
                            target = _apply_daily_plan_upsert(
                                user_id, entity_id, payload, existing_any
                            )
                        elif entity_type == "study_session":
                            target = _apply_study_session_upsert(
                                user_id, entity_id, payload, existing_any, user_tz
                            )
                        elif entity_type == "resource":
                            target = _apply_resource_upsert(
                                user_id, entity_id, payload, existing_any
                            )
                        else:
                            raise ValueError(f"Unsupported entity_type '{entity_type}'.")

                db.session.flush()
                log = SyncMutationLog(
                    user_id=user_id,
                    client_mutation_id=cm_id,
                    device_id=device_id,
                    entity_type=entity_type,
                    entity_id=entity_id,
                    operation=operation,
                    payload=payload,
                    base_version=base_version,
                    status="applied",
                )
                db.session.add(log)
            db.session.commit()
        except ValueError as exc:
            db.session.rollback()
            results.append(
                {
                    "client_mutation_id": str(cm_id),
                    "entity_type": entity_type,
                    "entity_id": str(entity_id),
                    "status": "rejected",
                    "error": str(exc),
                }
            )
            continue

        serialized = None
        if target is not None:
            serialized = (
                dict(
                    target.to_dict(include_progress=False),
                    deleted=target.deleted_at is not None,
                    deleted_at=target.deleted_at.isoformat() if target.deleted_at else None,
                )
                if entity_type == "subject"
                else _serialize_sync_row(target)
            )
        results.append(
            {
                "client_mutation_id": str(cm_id),
                "entity_type": entity_type,
                "entity_id": str(entity_id),
                "status": "applied",
                "server_record": serialized,
            }
        )

    return jsonify({"results": results, "server_now": utc_now().isoformat()}), 200
