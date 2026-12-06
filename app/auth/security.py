"""Argon2id password hashing, JWT issuance, and refresh-token helpers."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from functools import wraps

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from flask import current_app, g, jsonify, request

from app.extensions import db
from app.models.user import User, UserSession

_password_hasher = PasswordHasher()


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _password_hasher.hash(plain_password)


def verify_password(password_hash: str, plain_password: str) -> bool:
    """Verify a plaintext password against a stored Argon2id hash."""
    try:
        return _password_hasher.verify(password_hash, plain_password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def needs_password_rehash(password_hash: str) -> bool:
    """Return True when Argon2id parameters have strengthened since hashing."""
    return _password_hasher.check_needs_rehash(password_hash)


def generate_refresh_token() -> str:
    """Generate a cryptographically random URL-safe refresh token."""
    return secrets.token_urlsafe(48)


def hash_refresh_token(raw_token: str) -> str:
    """Return deterministic SHA-256 hex digest for refresh token storage."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def create_access_token(user_id: uuid.UUID, session_id: uuid.UUID) -> str:
    """Sign a short-lived Bearer access JWT."""
    now = datetime.now(timezone.utc)
    expires_minutes = int(current_app.config.get("JWT_ACCESS_EXPIRES_MINUTES", 15))
    payload = {
        "sub": str(user_id),
        "sid": str(session_id),
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=expires_minutes)).timestamp()),
    }
    return jwt.encode(payload, current_app.config["JWT_SECRET_KEY"], algorithm="HS256")


def decode_access_token(token: str) -> dict:
    """Decode and validate an access JWT."""
    payload = jwt.decode(
        token,
        current_app.config["JWT_SECRET_KEY"],
        algorithms=["HS256"],
    )
    if payload.get("type") != "access":
        raise jwt.InvalidTokenError("Unexpected token type.")
    return payload


def extract_bearer_token() -> str | None:
    """Extract Bearer token from Authorization header."""
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        return None
    token = auth_header[7:].strip()
    return token or None


def require_auth(fn):
    """Protect an API endpoint with Bearer JWT authentication."""

    @wraps(fn)
    def wrapper(*args, **kwargs):
        token = extract_bearer_token()
        if not token:
            return jsonify({"error": "Authentication required."}), 401

        try:
            payload = decode_access_token(token)
            user_id = uuid.UUID(payload["sub"])
            session_id = uuid.UUID(payload["sid"])
        except (jwt.PyJWTError, KeyError, ValueError):
            return jsonify({"error": "Invalid or expired access token."}), 401

        user = db.session.get(User, user_id)
        if not user or not user.is_active:
            return jsonify({"error": "User account is inactive or missing."}), 401

        session = db.session.get(UserSession, session_id)
        if not session or session.user_id != user.id or not session.is_active:
            return jsonify({"error": "Session has been revoked or expired."}), 401

        g.current_user = user
        g.current_session_id = session_id
        return fn(*args, **kwargs)

    return wrapper
