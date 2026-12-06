"""Phase 5 REST endpoints: Resource Library (links, Markdown notes & file storage abstraction)."""

from __future__ import annotations

import uuid

from flask import Blueprint, Response, g, jsonify, request
from sqlalchemy import or_

from app.auth.security import require_auth
from app.extensions import db
from app.models.academics import StudyTrack, Subject, Topic
from app.models.resources import RESOURCE_TYPES, Resource
from app.models.user import utc_now
from app.services.academics import ensure_default_tracks, parse_uuid
from app.services.storage import get_storage_backend

resources_bp = Blueprint("resources", __name__)


def _bad_request(message: str):
    return jsonify({"error": message}), 400


def _resolve_links(user_id: uuid.UUID, data: dict) -> tuple[uuid.UUID | None, uuid.UUID | None, uuid.UUID | None]:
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

    return (
        track.id if track else None,
        subject.id if subject else None,
        topic.id if topic else None,
    )


@resources_bp.get("/resources")
@require_auth
def list_resources():
    """List resources filtered by track, subject, topic, type, favorites, or search query."""
    user_id = g.current_user.id
    query = Resource.query.filter_by(user_id=user_id, deleted_at=None)

    try:
        if track_slug := request.args.get("track_slug"):
            ensure_default_tracks(user_id)
            tr = StudyTrack.query.filter_by(
                slug=track_slug.strip().lower(), user_id=user_id, deleted_at=None
            ).first()
            if not tr:
                return _bad_request("track_slug not found.")
            query = query.filter(Resource.track_id == tr.id)
        if subject_id := request.args.get("subject_id"):
            query = query.filter(Resource.subject_id == parse_uuid(subject_id, "subject_id"))
        if topic_id := request.args.get("topic_id"):
            query = query.filter(Resource.topic_id == parse_uuid(topic_id, "topic_id"))
        if res_type := request.args.get("resource_type"):
            rt = res_type.strip().lower()
            if rt not in RESOURCE_TYPES:
                return _bad_request(f"resource_type must be one of {RESOURCE_TYPES}.")
            query = query.filter(Resource.resource_type == rt)
        if request.args.get("favorites_only") == "true":
            query = query.filter(Resource.is_favorite.is_(True))
        if q := (request.args.get("q") or "").strip():
            like = f"%{q}%"
            query = query.filter(
                or_(
                    Resource.title.ilike(like),
                    Resource.markdown_content.ilike(like),
                    Resource.original_filename.ilike(like),
                )
            )
    except ValueError as exc:
        return _bad_request(str(exc))

    resources = query.order_by(Resource.is_favorite.desc(), Resource.updated_at.desc()).all()
    return jsonify({"resources": [r.to_dict() for r in resources]}), 200


@resources_bp.post("/resources")
@require_auth
def create_resource():
    """Create a link, Markdown note, or uploaded document resource."""
    user_id = g.current_user.id
    is_multipart = bool(request.files)
    data = request.form.to_dict() if is_multipart else (request.get_json(silent=True) or {})

    title = (data.get("title") or "").strip()
    if not title and "file" in request.files:
        title = (request.files["file"].filename or "").strip()
    if not title:
        return _bad_request("Resource title is required.")

    default_type = "pdf" if "file" in request.files else ("note" if data.get("markdown_content") else "link")
    res_type = (data.get("resource_type") or default_type).strip().lower()
    if res_type not in RESOURCE_TYPES:
        return _bad_request(f"resource_type must be one of {RESOURCE_TYPES}.")

    external_url = (data.get("external_url") or "").strip() or None
    if external_url and not external_url.startswith(("http://", "https://")):
        return _bad_request("external_url must start with http:// or https://.")

    try:
        track_id, subject_id, topic_id = _resolve_links(user_id, data)
        raw_tags = data.get("tags")
        if isinstance(raw_tags, str):
            tags = [t.strip()[:32] for t in raw_tags.split(",") if t.strip()]
        elif isinstance(raw_tags, list):
            tags = [str(t).strip()[:32] for t in raw_tags if str(t).strip()]
        else:
            tags = []
    except ValueError as exc:
        return _bad_request(str(exc))

    stored = None
    if "file" in request.files and request.files["file"].filename:
        try:
            storage = get_storage_backend()
            stored = storage.put_object(user_id, request.files["file"])
            if stored.mime_type == "application/pdf":
                res_type = "pdf"
            elif res_type not in ("pdf", "document"):
                res_type = "document"
        except (ValueError, RuntimeError) as exc:
            return _bad_request(str(exc))

    resource = Resource(
        user_id=user_id,
        track_id=track_id,
        subject_id=subject_id,
        topic_id=topic_id,
        title=title[:200],
        resource_type=res_type,
        external_url=external_url,
        markdown_content=data.get("markdown_content") or None,
        storage_key=stored.storage_key if stored else None,
        original_filename=stored.original_filename if stored else None,
        mime_type=stored.mime_type if stored else None,
        file_size_bytes=stored.file_size_bytes if stored else None,
        checksum_sha256=stored.checksum_sha256 if stored else None,
        tags=tags,
        is_favorite=str(data.get("is_favorite", "")).lower() in ("true", "1", "yes"),
    )
    db.session.add(resource)
    db.session.commit()
    return jsonify({"resource": resource.to_dict()}), 201


@resources_bp.patch("/resources/<uuid:resource_id>")
@require_auth
def update_resource(resource_id: uuid.UUID):
    """Update resource metadata, notes, favorite status, or tags."""
    user_id = g.current_user.id
    res = Resource.query.filter_by(id=resource_id, user_id=user_id, deleted_at=None).first()
    if not res:
        return jsonify({"error": "Resource not found."}), 404

    data = request.get_json(silent=True) or {}
    try:
        if "title" in data:
            title = (data["title"] or "").strip()
            if not title:
                return _bad_request("title cannot be empty.")
            res.title = title[:200]
        if "resource_type" in data:
            rt = (data["resource_type"] or "").strip().lower()
            if rt not in RESOURCE_TYPES:
                return _bad_request(f"resource_type must be one of {RESOURCE_TYPES}.")
            res.resource_type = rt
        if "external_url" in data:
            url = (data["external_url"] or "").strip() or None
            if url and not url.startswith(("http://", "https://")):
                return _bad_request("external_url must start with http:// or https://.")
            res.external_url = url
        if "markdown_content" in data:
            res.markdown_content = data["markdown_content"]
        if "is_favorite" in data:
            res.is_favorite = bool(data["is_favorite"])
        if "tags" in data:
            if not isinstance(data["tags"], list):
                return _bad_request("tags must be a list.")
            res.tags = [str(t).strip()[:32] for t in data["tags"] if str(t).strip()]
    except ValueError as exc:
        return _bad_request(str(exc))

    db.session.commit()
    return jsonify({"resource": res.to_dict()}), 200


@resources_bp.get("/resources/<uuid:resource_id>/download")
@require_auth
def download_resource(resource_id: uuid.UUID):
    """Stream a stored resource file with safe attachment headers."""
    res = Resource.query.filter_by(
        id=resource_id, user_id=g.current_user.id, deleted_at=None
    ).first()
    if not res or not res.storage_key:
        return jsonify({"error": "Stored file not found."}), 404

    try:
        storage = get_storage_backend()
        raw = storage.read_object(res.storage_key)
    except FileNotFoundError:
        return jsonify({"error": "Stored file missing from backend."}), 404

    filename = res.original_filename or "resource.bin"
    return Response(
        raw,
        status=200,
        mimetype=res.mime_type or "application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


@resources_bp.delete("/resources/<uuid:resource_id>")
@require_auth
def delete_resource(resource_id: uuid.UUID):
    """Soft-delete a resource record and remove stored file object if present."""
    res = Resource.query.filter_by(
        id=resource_id, user_id=g.current_user.id, deleted_at=None
    ).first()
    if not res:
        return jsonify({"error": "Resource not found."}), 404

    if res.storage_key:
        try:
            get_storage_backend().delete_object(res.storage_key)
        except Exception:
            pass
    res.deleted_at = utc_now()
    db.session.commit()
    return jsonify({"status": "deleted", "resource_id": str(res.id)}), 200
