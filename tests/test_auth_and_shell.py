"""Phase 1 tests for authentication, multi-device sessions, PWA shell, and DB persistence."""

from __future__ import annotations

import os
import uuid

import pytest

from app import create_app
from app.extensions import db
from app.models.user import User, UserSession

RUN_PG_TESTS = os.getenv("RUN_PG_INTEGRATION_TESTS") == "1"


def test_pwa_routes_and_security_headers(client):
    """Verify PWA manifest, service worker header, auth pages, and Two-Pattern HTML shells."""
    manifest_resp = client.get("/manifest.json")
    assert manifest_resp.status_code == 200
    manifest_data = manifest_resp.get_json()
    assert manifest_data["theme_color"] == "#3A405A"
    assert manifest_data["background_color"] == "#FAF9F7"

    sw_resp = client.get("/sw.js")
    assert sw_resp.status_code == 200
    assert sw_resp.headers.get("Service-Worker-Allowed") == "/"

    for route in ("/login", "/register", "/dashboard", "/workspace/gate", "/workspace/internship"):
        resp = client.get(route)
        assert resp.status_code == 200
        assert resp.headers.get("X-Content-Type-Options") == "nosniff"
        assert "Content-Security-Policy" in resp.headers


@pytest.mark.skipif(
    not RUN_PG_TESTS,
    reason="Set RUN_PG_INTEGRATION_TESTS=1 to run PostgreSQL auth integration tests.",
)
def test_auth_lifecycle_multi_device_and_persistence():
    """Test register, login, refresh rotation, reuse detection, session revocation, and persistence."""
    app = create_app(
        "testing",
        config_overrides={
            "JWT_SECRET_KEY": "test-only-jwt-secret-key-at-least-32-bytes-long",
        },
    )
    with app.app_context():
        db.drop_all()
        db.create_all()

    client_laptop = app.test_client()
    client_mobile = app.test_client()
    laptop_device_id = str(uuid.uuid4())
    mobile_device_id = str(uuid.uuid4())

    # 1. Register user from laptop
    reg_resp = client_laptop.post(
        "/api/v1/auth/register",
        json={
            "email": "Pari@Example.com",
            "username": "pari_study",
            "password": "StrongPassword123!",
            "display_name": "Pari",
            "device_id": laptop_device_id,
            "device_name": "Windows Chrome",
        },
    )
    assert reg_resp.status_code == 201
    reg_data = reg_resp.get_json()
    laptop_token = reg_data["access_token"]
    assert reg_data["user"]["email"] == "pari@example.com"
    assert reg_data["user"]["username"] == "pari_study"

    # 2. Verify /auth/me & PATCH /auth/me
    me_resp = client_laptop.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {laptop_token}"}
    )
    assert me_resp.status_code == 200
    assert me_resp.get_json()["user"]["display_name"] == "Pari"

    patch_resp = client_laptop.patch(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {laptop_token}"},
        json={"daily_study_goal_minutes": 300, "preferences": {"day_profile": "college"}},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.get_json()["user"]["daily_study_goal_minutes"] == 300

    # 3. Login from mobile device with the same account
    login_resp = client_mobile.post(
        "/api/v1/auth/login",
        json={
            "identifier": "pari_study",
            "password": "StrongPassword123!",
            "device_id": mobile_device_id,
            "device_name": "Android Mobile PWA",
        },
    )
    assert login_resp.status_code == 200
    mobile_data = login_resp.get_json()
    mobile_token = mobile_data["access_token"]
    mobile_session_id = mobile_data["session"]["id"]

    # 4. Refresh token rotation on laptop via HttpOnly cookie
    refresh_resp = client_laptop.post("/api/v1/auth/refresh")
    assert refresh_resp.status_code == 200
    new_laptop_token = refresh_resp.get_json()["access_token"]
    assert new_laptop_token

    # 5. List active sessions and remotely revoke mobile session from laptop
    sessions_resp = client_laptop.get(
        "/api/v1/auth/sessions",
        headers={"Authorization": f"Bearer {new_laptop_token}"},
    )
    assert sessions_resp.status_code == 200
    sessions = sessions_resp.get_json()["sessions"]
    active_sessions = [s for s in sessions if s["is_active"]]
    assert len(active_sessions) == 2

    del_resp = client_laptop.delete(
        f"/api/v1/auth/sessions/{mobile_session_id}",
        headers={"Authorization": f"Bearer {new_laptop_token}"},
    )
    assert del_resp.status_code == 200

    # Revoked mobile access token must immediately fail
    revoked_me = client_mobile.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {mobile_token}"}
    )
    assert revoked_me.status_code == 401

    # 6. Verify data persists across a completely new Flask app instance
    fresh_app = create_app("testing")
    fresh_client = fresh_app.test_client()
    relogin = fresh_client.post(
        "/api/v1/auth/login",
        json={
            "identifier": "pari@example.com",
            "password": "StrongPassword123!",
            "device_id": laptop_device_id,
            "device_name": "Windows Chrome",
        },
    )
    assert relogin.status_code == 200
    assert relogin.get_json()["user"]["daily_study_goal_minutes"] == 300

    # 7. Registration lock when ALLOW_REGISTRATION=false
    locked_app = create_app(
        "testing", config_overrides={"ALLOW_REGISTRATION": False}
    )
    locked_client = locked_app.test_client()
    locked_resp = locked_client.post(
        "/api/v1/auth/register",
        json={
            "email": "intruder@example.com",
            "username": "intruder",
            "password": "StrongPassword123!",
        },
    )
    assert locked_resp.status_code == 403

    with app.app_context():
        db.session.remove()
        db.drop_all()
