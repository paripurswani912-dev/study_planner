"""Authentication and multi-device session management endpoints."""

from __future__ import annotations

import re
import uuid
from datetime import timedelta

from flask import Blueprint, current_app, g, jsonify, make_response, request
from sqlalchemy import or_

from app.auth.security import (
    create_access_token,
    decode_access_token,
    extract_bearer_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    needs_password_rehash,
    require_auth,
    verify_password,
)
from app.extensions import db, limiter
from app.models.user import User, UserSession, utc_now
from app.services.academics import ensure_default_tracks
from app.services.timeutils import validate_timezone_name

auth_bp = Blueprint("auth", __name__, url_prefix="/auth")

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_USERNAME_RE = re.compile(r"^[a-zA-Z0-9_.-]{3,80}$")


def _parse_device_id(raw_device_id: str | None) -> uuid.UUID:
    """Parse caller-provided device UUID or mint a fresh one."""
    if raw_device_id:
        try:
            return uuid.UUID(str(raw_device_id))
        except ValueError:
            pass
    return uuid.uuid4()


def _set_refresh_cookie(response, raw_refresh_token: str) -> None:
    """Attach HttpOnly refresh token cookie to a Flask response."""
    max_age = int(current_app.config.get("REFRESH_TOKEN_EXPIRES_DAYS", 30)) * 86400
    response.set_cookie(
        current_app.config["REFRESH_COOKIE_NAME"],
        raw_refresh_token,
        max_age=max_age,
        httponly=True,
        secure=bool(current_app.config.get("COOKIE_SECURE", False)),
        samesite=current_app.config.get("COOKIE_SAMESITE", "Lax"),
        path="/api/v1/auth",
    )


def _clear_refresh_cookie(response) -> None:
    """Delete refresh token cookie from client."""
    response.delete_cookie(
        current_app.config["REFRESH_COOKIE_NAME"],
        path="/api/v1/auth",
        samesite=current_app.config.get("COOKIE_SAMESITE", "Lax"),
    )


def _create_device_session(
    user: User, device_id: uuid.UUID, device_name: str
) -> tuple[UserSession, str]:
    """Revoke prior active sessions for the same device_id and create a fresh session."""
    now = utc_now()
    existing = UserSession.query.filter(
        UserSession.user_id == user.id,
        UserSession.device_id == device_id,
        UserSession.revoked_at.is_(None),
    ).all()
    for prev in existing:
        prev.revoked_at = now

    raw_refresh = generate_refresh_token()
    expires_days = int(current_app.config.get("REFRESH_TOKEN_EXPIRES_DAYS", 30))
    session = UserSession(
        user_id=user.id,
        device_id=device_id,
        device_name=device_name[:120],
        refresh_token_hash=hash_refresh_token(raw_refresh),
        expires_at=now + timedelta(days=expires_days),
        last_used_at=now,
    )
    db.session.add(session)
    db.session.flush()
    return session, raw_refresh


@auth_bp.post("/register")
@limiter.limit("5 per minute")
def register():
    """Register a user account when registration is enabled."""
    if not current_app.config.get("ALLOW_REGISTRATION", False):
        return jsonify({"error": "Registration is disabled."}), 403

    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    username = (data.get("username") or "").strip().lower()
    password = data.get("password") or ""
    display_name = (data.get("display_name") or username).strip()
    device_name = (data.get("device_name") or "Web Browser").strip() or "Web Browser"
    device_id = _parse_device_id(data.get("device_id"))

    if not _EMAIL_RE.match(email):
        return jsonify({"error": "A valid email address is required."}), 400
    if not _USERNAME_RE.match(username):
        return (
            jsonify(
                {
                    "error": "Username must be 3-80 characters (letters, numbers, _, ., -)."
                }
            ),
            400,
        )
    if len(password) < 8:
        return jsonify({"error": "Password must be at least 8 characters long."}), 400

    duplicate = User.query.filter(
        or_(User.email == email, User.username == username)
    ).first()
    if duplicate:
        return jsonify({"error": "An account with that email or username already exists."}), 409

    user = User(
        email=email,
        username=username,
        password_hash=hash_password(password),
        display_name=display_name[:120] or username,
    )
    db.session.add(user)
    db.session.flush()

    session, raw_refresh = _create_device_session(user, device_id, device_name)
    db.session.commit()
    ensure_default_tracks(user.id)

    access_token = create_access_token(user.id, session.id)
    response = make_response(
        jsonify(
            {
                "access_token": access_token,
                "user": user.to_dict(),
                "session": session.to_dict(current_session_id=session.id),
            }
        ),
        201,
    )
    _set_refresh_cookie(response, raw_refresh)
    return response


@auth_bp.post("/login")
@limiter.limit("10 per minute")
def login():
    """Authenticate via email or username and issue JWT + refresh cookie."""
    data = request.get_json(silent=True) or {}
    identifier = (
        data.get("identifier") or data.get("email") or data.get("username") or ""
    ).strip().lower()
    password = data.get("password") or ""
    device_name = (data.get("device_name") or "Web Browser").strip() or "Web Browser"
    device_id = _parse_device_id(data.get("device_id"))

    if not identifier or not password:
        return jsonify({"error": "Identifier and password are required."}), 400

    user = User.query.filter(
        or_(User.email == identifier, User.username == identifier)
    ).first()
    if not user or not user.is_active or not verify_password(user.password_hash, password):
        return jsonify({"error": "Invalid credentials."}), 401

    if needs_password_rehash(user.password_hash):
        user.password_hash = hash_password(password)

    session, raw_refresh = _create_device_session(user, device_id, device_name)
    db.session.commit()
    ensure_default_tracks(user.id)

    access_token = create_access_token(user.id, session.id)
    response = make_response(
        jsonify(
            {
                "access_token": access_token,
                "user": user.to_dict(),
                "session": session.to_dict(current_session_id=session.id),
            }
        ),
        200,
    )
    _set_refresh_cookie(response, raw_refresh)
    return response


@auth_bp.post("/refresh")
def refresh():
    """Rotate refresh token cookie and return a fresh access JWT."""
    cookie_name = current_app.config["REFRESH_COOKIE_NAME"]
    raw_refresh = request.cookies.get(cookie_name)
    if not raw_refresh:
        body = request.get_json(silent=True) or {}
        raw_refresh = body.get("refresh_token")

    if not raw_refresh:
        return jsonify({"error": "Refresh token missing."}), 401

    token_hash = hash_refresh_token(raw_refresh)
    session = UserSession.query.filter_by(refresh_token_hash=token_hash).first()
    if not session:
        response = make_response(jsonify({"error": "Invalid refresh token."}), 401)
        _clear_refresh_cookie(response)
        return response

    now = utc_now()
    if session.revoked_at is not None:
        # Refresh token reuse detected: revoke all active sessions for safety.
        active_sessions = UserSession.query.filter(
            UserSession.user_id == session.user_id,
            UserSession.revoked_at.is_(None),
        ).all()
        for active in active_sessions:
            active.revoked_at = now
        db.session.commit()
        response = make_response(
            jsonify({"error": "Refresh token has been revoked."}), 401
        )
        _clear_refresh_cookie(response)
        return response

    if session.expires_at <= now or not session.user or not session.user.is_active:
        session.revoked_at = now
        db.session.commit()
        response = make_response(jsonify({"error": "Session expired."}), 401)
        _clear_refresh_cookie(response)
        return response

    new_raw_refresh = generate_refresh_token()
    expires_days = int(current_app.config.get("REFRESH_TOKEN_EXPIRES_DAYS", 30))
    session.refresh_token_hash = hash_refresh_token(new_raw_refresh)
    session.last_used_at = now
    session.expires_at = now + timedelta(days=expires_days)
    db.session.commit()

    access_token = create_access_token(session.user_id, session.id)
    response = make_response(
        jsonify(
            {
                "access_token": access_token,
                "user": session.user.to_dict(),
                "session": session.to_dict(current_session_id=session.id),
            }
        ),
        200,
    )
    _set_refresh_cookie(response, new_raw_refresh)
    return response


@auth_bp.post("/logout")
def logout():
    """Revoke the current device session and clear the refresh cookie."""
    cookie_name = current_app.config["REFRESH_COOKIE_NAME"]
    raw_refresh = request.cookies.get(cookie_name)
    session = None

    if raw_refresh:
        session = UserSession.query.filter_by(
            refresh_token_hash=hash_refresh_token(raw_refresh)
        ).first()
    else:
        bearer = extract_bearer_token()
        if bearer:
            try:
                payload = decode_access_token(bearer)
                session = db.session.get(UserSession, uuid.UUID(payload["sid"]))
            except Exception:
                session = None

    if session and session.revoked_at is None:
        session.revoked_at = utc_now()
        db.session.commit()

    response = make_response(jsonify({"status": "logged_out"}), 200)
    _clear_refresh_cookie(response)
    return response


@auth_bp.get("/me")
@require_auth
def get_me():
    """Return authenticated user profile and preferences."""
    return jsonify({"user": g.current_user.to_dict()}), 200


@auth_bp.patch("/me")
@require_auth
def update_me():
    """Update profile settings (display_name, timezone, daily goal, preferences)."""
    data = request.get_json(silent=True) or {}
    user = g.current_user

    if "display_name" in data:
        display_name = (data["display_name"] or "").strip()
        if not display_name:
            return jsonify({"error": "display_name cannot be empty."}), 400
        user.display_name = display_name[:120]

    if "timezone" in data:
        try:
            user.timezone = validate_timezone_name(data["timezone"] or "")[:64]
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

    if "daily_study_goal_minutes" in data:
        try:
            goal = int(data["daily_study_goal_minutes"])
        except (TypeError, ValueError):
            return jsonify({"error": "daily_study_goal_minutes must be an integer."}), 400
        if goal < 15 or goal > 960:
            return (
                jsonify({"error": "daily_study_goal_minutes must be between 15 and 960."}),
                400,
            )
        user.daily_study_goal_minutes = goal

    if "preferences" in data:
        if not isinstance(data["preferences"], dict):
            return jsonify({"error": "preferences must be a JSON object."}), 400
        merged = dict(user.preferences or {})
        merged.update(data["preferences"])
        user.preferences = merged

    db.session.commit()
    return jsonify({"user": user.to_dict()}), 200


@auth_bp.get("/sessions")
@require_auth
def list_sessions():
    """List all device sessions belonging to the authenticated user."""
    sessions = (
        UserSession.query.filter_by(user_id=g.current_user.id)
        .order_by(UserSession.created_at.desc())
        .all()
    )
    return (
        jsonify(
            {
                "sessions": [
                    s.to_dict(current_session_id=g.current_session_id) for s in sessions
                ]
            }
        ),
        200,
    )


@auth_bp.delete("/sessions/<uuid:session_id>")
@require_auth
def revoke_session(session_id: uuid.UUID):
    """Revoke a specific device session owned by the authenticated user."""
    session = UserSession.query.filter_by(
        id=session_id, user_id=g.current_user.id
    ).first()
    if not session:
        return jsonify({"error": "Session not found."}), 404

    if session.revoked_at is None:
        session.revoked_at = utc_now()
        db.session.commit()

    return jsonify({"status": "revoked", "session_id": str(session.id)}), 200
