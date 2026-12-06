"""Phase 4 tests for server-synced Study Timer, Study History (PDF/TXT export) & User Revisions."""

from __future__ import annotations

import os
import time
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app import create_app
from app.extensions import db

RUN_PG_TESTS = os.getenv("RUN_PG_INTEGRATION_TESTS") == "1"


def _register_and_headers(client, email: str, username: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "username": username,
            "password": "StrongPassword123!",
            "display_name": username,
            "device_id": str(uuid.uuid4()),
            "device_name": "Pytest Client",
        },
    )
    assert resp.status_code == 201
    token = resp.get_json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_phase4_web_routes_render(client):
    """Verify Study Tracker, Study History, and Revision Manager shell pages serve 200."""
    for path, marker in [
        ("/timer", "timer-clock"),
        ("/history", "Study History"),
        ("/revisions", "Revision Queues"),
    ]:
        resp = client.get(path)
        assert resp.status_code == 200
        assert marker in resp.get_data(as_text=True)


@pytest.mark.skipif(
    not RUN_PG_TESTS,
    reason="Set RUN_PG_INTEGRATION_TESTS=1 to run PostgreSQL Phase 4 integration tests.",
)
def test_phase4_timer_sync_history_export_and_user_revisions():
    """End-to-end test for single active timer sync, manual sessions, PDF/TXT export & revisions."""
    app = create_app(
        "testing",
        config_overrides={
            "JWT_SECRET_KEY": "test-only-jwt-secret-key-at-least-32-bytes-long",
        },
    )
    with app.app_context():
        db.drop_all()
        db.create_all()

    c1 = app.test_client()
    c2 = app.test_client()
    h1 = _register_and_headers(c1, "track1@example.com", "tracker_one")
    h2 = _register_and_headers(c2, "track2@example.com", "tracker_two")

    # Setup track subject, topics, task, and schedule block
    subj = c1.post(
        "/api/v1/subjects",
        headers=h1,
        json={"track_slug": "gate", "name": "Computer Networks"},
    ).get_json()["subject"]

    today = datetime.now(timezone.utc).date()
    overdue_topic = c1.post(
        f"/api/v1/subjects/{subj['id']}/topics",
        headers=h1,
        json={
            "title": "TCP Congestion Control",
            "concept_status": "completed",
            "pyq_status": "in_progress",
            "revision_status": "due",
            "next_revision_date": (today - timedelta(days=2)).isoformat(),
            "confidence_level": 2,
            "is_weak": True,
        },
    ).get_json()["topic"]

    upcoming_topic = c1.post(
        f"/api/v1/subjects/{subj['id']}/topics",
        headers=h1,
        json={
            "title": "IPv4 Subnetting",
            "concept_status": "completed",
            "revision_status": "scheduled",
            "next_revision_date": (today + timedelta(days=5)).isoformat(),
            "confidence_level": 4,
        },
    ).get_json()["topic"]

    task = c1.post(
        "/api/v1/tasks",
        headers=h1,
        json={
            "title": "Review Congestion Window Numericals",
            "track_slug": "gate",
            "subject_id": subj["id"],
            "topic_id": overdue_topic["id"],
        },
    ).get_json()["task"]

    blk = c1.post(
        "/api/v1/schedule-blocks",
        headers=h1,
        json={
            "title": "CN Evening Focus Block",
            "track_slug": "gate",
            "subject_id": subj["id"],
            "task_id": task["id"],
            "start_at": f"{today.isoformat()}T18:00:00Z",
            "end_at": f"{today.isoformat()}T19:00:00Z",
        },
    ).get_json()["schedule_block"]

    # 1. Start Stopwatch Session + verify single-active-session 409 constraint
    start_resp = c1.post(
        "/api/v1/sessions/start",
        headers=h1,
        json={
            "mode": "stopwatch",
            "subject_id": subj["id"],
            "topic_id": overdue_topic["id"],
            "task_id": task["id"],
            "schedule_block_id": blk["id"],
        },
    )
    assert start_resp.status_code == 201
    sess = start_resp.get_json()["session"]
    assert sess["status"] == "running"
    assert sess["track_slug"] == "gate"

    # Cross-tab/device duplicate start fails with 409 and returns active session
    dup_resp = c1.post(
        "/api/v1/sessions/start",
        headers=h1,
        json={"mode": "countdown", "planned_minutes": 25},
    )
    assert dup_resp.status_code == 409
    assert dup_resp.get_json()["active_session"]["id"] == sess["id"]

    # Cross-device active fetch sees same session
    fresh_app = create_app(
        "testing",
        config_overrides={
            "JWT_SECRET_KEY": "test-only-jwt-secret-key-at-least-32-bytes-long",
        },
    )
    mobile_client = fresh_app.test_client()
    mobile_login = mobile_client.post(
        "/api/v1/auth/login",
        json={"identifier": "tracker_one", "password": "StrongPassword123!"},
    )
    mobile_h = {"Authorization": f"Bearer {mobile_login.get_json()['access_token']}"}
    active_on_mobile = mobile_client.get("/api/v1/sessions/active", headers=mobile_h)
    assert active_on_mobile.status_code == 200
    assert active_on_mobile.get_json()["session"]["id"] == sess["id"]

    time.sleep(1.1)

    # Pause & Resume from mobile client
    paused = mobile_client.post(f"/api/v1/sessions/{sess['id']}/pause", headers=mobile_h)
    assert paused.status_code == 200
    assert paused.get_json()["session"]["status"] == "paused"
    assert paused.get_json()["session"]["actual_duration_seconds"] >= 1

    resumed = c1.post(f"/api/v1/sessions/{sess['id']}/resume", headers=h1)
    assert resumed.status_code == 200
    assert resumed.get_json()["session"]["status"] == "running"

    # Complete & mark linked schedule block completed and linked task done
    completed = c1.post(
        f"/api/v1/sessions/{sess['id']}/complete",
        headers=h1,
        json={
            "focus_rating": 5,
            "notes": "Solved AIMD & slow-start <PYQs>",
            "mark_block_completed": True,
            "mark_task_done": True,
        },
    )
    assert completed.status_code == 200
    assert completed.get_json()["session"]["status"] == "completed"
    assert completed.get_json()["session"]["focus_rating"] == 5

    # Active slot is now free
    assert c1.get("/api/v1/sessions/active", headers=h1).get_json()["session"] is None

    # Linked block and task status updated
    blk_after = c1.get("/api/v1/schedule-blocks", headers=h1).get_json()["schedule_blocks"][0]
    assert blk_after["status"] == "completed"
    done_tasks = c1.get("/api/v1/tasks?status=done", headers=h1).get_json()["tasks"]
    assert task["id"] in [t["id"] for t in done_tasks]

    # 2. Countdown start & abandon
    cd_start = c1.post(
        "/api/v1/sessions/start",
        headers=h1,
        json={"mode": "countdown", "planned_minutes": 30, "track_slug": "college"},
    )
    assert cd_start.status_code == 201
    cd_sess = cd_start.get_json()["session"]
    assert cd_sess["planned_duration_seconds"] == 1800
    assert cd_sess["remaining_seconds"] <= 1800

    cd_abandon = c1.post(f"/api/v1/sessions/{cd_sess['id']}/abandon", headers=h1)
    assert cd_abandon.status_code == 200
    assert cd_abandon.get_json()["session"]["status"] == "abandoned"

    # 3. Log manual session & check History filters + ReportLab PDF/TXT summary exports
    man_resp = c1.post(
        "/api/v1/sessions/manual",
        headers=h1,
        json={
            "track_slug": "ai_learning",
            "duration_minutes": 45,
            "focus_rating": 4,
            "notes": "Attention & RoPE reading",
        },
    )
    assert man_resp.status_code == 201
    assert man_resp.get_json()["session"]["actual_duration_seconds"] == 2700

    hist_resp = c1.get("/api/v1/sessions", headers=h1)
    assert hist_resp.status_code == 200
    hist_data = hist_resp.get_json()
    assert hist_data["summary"]["session_count"] == 3
    assert hist_data["summary"]["total_seconds"] >= 2701

    pdf_resp = c1.get("/api/v1/sessions/export?format=pdf", headers=h1)
    assert pdf_resp.status_code == 200
    assert pdf_resp.mimetype == "application/pdf"
    assert pdf_resp.data.startswith(b"%PDF-")

    txt_resp = c1.get("/api/v1/sessions/export?format=txt&track_slug=gate", headers=h1)
    assert txt_resp.status_code == 200
    assert "Solved AIMD & slow-start <PYQs>" in txt_resp.get_data(as_text=True)

    # 4. User-Controlled Revision Manager Queue & Log
    rev_q = c1.get("/api/v1/revisions/queue", headers=h1).get_json()
    assert rev_q["summary"]["overdue_count"] == 1
    assert rev_q["summary"]["upcoming_count"] == 1
    assert rev_q["summary"]["weak_count"] == 1
    assert rev_q["overdue"][0]["id"] == overdue_topic["id"]
    assert rev_q["upcoming"][0]["id"] == upcoming_topic["id"]

    next_wk = (today + timedelta(days=7)).isoformat()
    rev_log_resp = c1.post(
        "/api/v1/revisions/log",
        headers=h1,
        json={
            "topic_id": overdue_topic["id"],
            "duration_minutes": 25,
            "confidence_after": 4,
            "next_revision_date_set": next_wk,
            "is_weak": False,
            "notes": "TCP congestion math mastered",
        },
    )
    assert rev_log_resp.status_code == 201
    updated_topic = rev_log_resp.get_json()["topic"]
    assert updated_topic["revision_count"] == 1
    assert updated_topic["confidence_level"] == 4
    assert updated_topic["is_weak"] is False
    assert updated_topic["revision_status"] == "scheduled"
    assert updated_topic["next_revision_date"] == next_wk

    rev_q_after = c1.get("/api/v1/revisions/queue", headers=h1).get_json()
    assert rev_q_after["summary"]["overdue_count"] == 0
    assert rev_q_after["summary"]["upcoming_count"] == 2
    assert rev_q_after["summary"]["weak_count"] == 0
    assert len(rev_q_after["recent_logs"]) == 1

    # 5. Cross-user isolation
    assert c2.get("/api/v1/sessions/active", headers=h2).get_json()["session"] is None
    assert c2.delete(f"/api/v1/sessions/{sess['id']}", headers=h2).status_code == 404
    assert (
        c2.post(
            "/api/v1/revisions/log",
            headers=h2,
            json={"topic_id": overdue_topic["id"]},
        ).status_code
        == 404
    )

    with app.app_context():
        db.session.remove()
        db.drop_all()
