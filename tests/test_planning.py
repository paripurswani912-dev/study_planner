"""Phase 3 tests for Tasks, PDF/TXT export, Day Profiles, Editable Patterns, Schedule Blocks & Calendar."""

from __future__ import annotations

import os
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


def test_phase3_web_routes_and_fullcalendar_asset(client):
    """Verify Tasks, Daily Planner, Calendar templates and local FullCalendar bundle serve 200."""
    for path, marker in [
        ("/tasks", "Task &amp; To-Do Backlog (Unscheduled)"),
        ("/planner", "Daily Planner"),
        ("/calendar", "fullcalendar-root"),
    ]:
        resp = client.get(path)
        assert resp.status_code == 200
        assert marker in resp.get_data(as_text=True)

    fc_resp = client.get("/static/vendor/fullcalendar/index.global.min.js")
    assert fc_resp.status_code == 200
    assert b"FullCalendar" in fc_resp.data


@pytest.mark.skipif(
    not RUN_PG_TESTS,
    reason="Set RUN_PG_INTEGRATION_TESTS=1 to run PostgreSQL Phase 3 integration tests.",
)
def test_phase3_planning_tasks_export_patterns_suggestions_and_calendar():
    """End-to-end Phase 3 persistence, decoupling, export, pattern, suggestion & calendar tests."""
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
    h1 = _register_and_headers(c1, "plan1@example.com", "planner_one")
    h2 = _register_and_headers(c2, "plan2@example.com", "planner_two")

    # 1. Create unscheduled tasks: verify no schedule blocks are auto-created
    now = datetime.now(timezone.utc)
    due_str = (now + timedelta(days=2)).strftime("%Y-%m-%dT18:00:00Z")
    overdue_str = (now - timedelta(days=1)).strftime("%Y-%m-%dT12:00:00Z")

    t1 = c1.post(
        "/api/v1/tasks",
        headers=h1,
        json={
            "title": "Solve 20 OS Deadlock PYQs",
            "track_slug": "gate",
            "category": "PYQs",
            "priority": 4,
            "energy_level": "high",
            "estimated_minutes": 50,
            "due_at": due_str,
        },
    ).get_json()["task"]
    assert t1["is_scheduled"] is False
    assert t1["scheduled_blocks_count"] == 0

    t2 = c1.post(
        "/api/v1/tasks",
        headers=h1,
        json={
            "title": "Organize DBMS Lab PDF",
            "track_slug": "college",
            "category": "Lab",
            "priority": 2,
            "energy_level": "low",
            "estimated_minutes": 25,
            "due_at": overdue_str,
        },
    ).get_json()["task"]

    blocks_initial = c1.get("/api/v1/schedule-blocks", headers=h1).get_json()["schedule_blocks"]
    assert len(blocks_initial) == 0

    # Filter unscheduled & overdue tasks
    overdue_list = c1.get("/api/v1/tasks?overdue=true", headers=h1).get_json()["tasks"]
    assert [t["id"] for t in overdue_list] == [t2["id"]]

    # 2. Export pending tasks to TXT and PDF (category + ids selection filters)
    txt_resp = c1.get(
        f"/api/v1/tasks/export?format=txt&track_slug=gate&category=PYQs&ids={t1['id']}",
        headers=h1,
    )
    assert txt_resp.status_code == 200
    assert txt_resp.mimetype == "text/plain"
    txt_body = txt_resp.get_data(as_text=True)
    assert "Solve 20 OS Deadlock PYQs" in txt_body
    assert "Organize DBMS Lab PDF" not in txt_body

    pdf_resp = c1.get("/api/v1/tasks/export?format=pdf", headers=h1)
    assert pdf_resp.status_code == 200
    assert pdf_resp.mimetype == "application/pdf"
    assert pdf_resp.data.startswith(b"%PDF-")
    assert len(pdf_resp.data) > 500

    # 3. Editable Study Pattern + Day Profile + Apply Pattern
    pat_resp = c1.post(
        "/api/v1/study-patterns",
        headers=h1,
        json={
            "name": "Vacation Deep Focus",
            "day_profile": "vacation",
            "target_minutes": 360,
            "template_slots": [
                {
                    "start_time": "08:00",
                    "end_time": "09:00",
                    "title": "GATE Math Daily Anchor",
                    "block_kind": "planned_study",
                    "energy_level": "high",
                    "track_slug": "gate",
                },
                {
                    "start_time": "10:00",
                    "end_time": "12:00",
                    "title": "College Fixed Lecture",
                    "block_kind": "fixed_commitment",
                    "energy_level": "medium",
                    "is_fixed": True,
                },
                {
                    "start_time": "15:00",
                    "end_time": "16:30",
                    "title": "Afternoon Flexible Window",
                    "block_kind": "flexible_window",
                    "energy_level": "high",
                },
            ],
        },
    )
    assert pat_resp.status_code == 201
    pat_id = pat_resp.get_json()["pattern"]["id"]

    # Patch pattern name/target
    pat_patch = c1.patch(
        f"/api/v1/study-patterns/{pat_id}",
        headers=h1,
        json={"target_minutes": 390},
    )
    assert pat_patch.status_code == 200
    assert pat_patch.get_json()["pattern"]["target_minutes"] == 390

    plan_date_str = now.date().isoformat()
    applied = c1.post(
        f"/api/v1/daily-plans/{plan_date_str}/apply-pattern",
        headers=h1,
        json={"pattern_id": pat_id},
    )
    assert applied.status_code == 201
    created_blocks = applied.get_json()["created_blocks"]
    assert len(created_blocks) == 3
    assert applied.get_json()["daily_plan"]["day_profile"] == "vacation"

    # Update daily plan priorities & reflection notes
    dp_put = c1.put(
        f"/api/v1/daily-plans/{plan_date_str}",
        headers=h1,
        json={
            "day_profile": "internship",
            "top_priorities": ["Math Anchor", "Deadlock PYQs"],
            "reflection_notes": "Solid deep work morning.",
        },
    )
    assert dp_put.status_code == 200
    assert dp_put.get_json()["daily_plan"]["day_profile"] == "internship"

    # 4. Suggestions engine fits t1 (50m, high energy) ahead of t2 (low energy) inside 15:00-16:30 high-energy flexible window
    sugg_resp = c1.get(f"/api/v1/daily-plans/{plan_date_str}/suggestions", headers=h1)
    assert sugg_resp.status_code == 200
    suggestions = sugg_resp.get_json()["suggestions"]
    assert len(suggestions) == 1
    assert suggestions[0]["window_source"] == "Afternoon Flexible Window"
    rec_ids = [item["task"]["id"] for item in suggestions[0]["recommended_tasks"]]
    assert rec_ids[0] == t1["id"]

    # 5. Explicitly schedule t1 onto a ScheduleBlock, reschedule it, then delete the block and confirm t1 stays intact
    blk_create = c1.post(
        "/api/v1/schedule-blocks",
        headers=h1,
        json={
            "task_id": t1["id"],
            "start_at": f"{plan_date_str}T17:00:00Z",
            "end_at": f"{plan_date_str}T17:50:00Z",
        },
    )
    assert blk_create.status_code == 201
    blk_id = blk_create.get_json()["schedule_block"]["id"]

    # Verify t1 now reports is_scheduled=True and disappears from ?unscheduled=true
    unsched_after = c1.get("/api/v1/tasks?pending_only=true&unscheduled=true", headers=h1).get_json()["tasks"]
    assert t1["id"] not in [t["id"] for t in unsched_after]

    blk_patch = c1.patch(
        f"/api/v1/schedule-blocks/{blk_id}",
        headers=h1,
        json={
            "start_at": f"{plan_date_str}T18:00:00Z",
            "end_at": f"{plan_date_str}T19:00:00Z",
        },
    )
    assert blk_patch.status_code == 200
    assert blk_patch.get_json()["schedule_block"]["duration_minutes"] == 60

    # 6. Create an Assessment + Revision topic so /calendar/events shows all 4 layers
    subj = c1.post(
        "/api/v1/subjects",
        headers=h1,
        json={"track_slug": "gate", "name": "Operating Systems"},
    ).get_json()["subject"]
    c1.post(
        f"/api/v1/subjects/{subj['id']}/topics",
        headers=h1,
        json={
            "title": "Paging & Virtual Memory",
            "revision_status": "due",
            "next_revision_date": (now + timedelta(days=1)).date().isoformat(),
        },
    )
    c1.post(
        "/api/v1/assessments",
        headers=h1,
        json={
            "track_slug": "college",
            "assessment_type": "college_exam",
            "title": "Compiler Design Midsem",
            "due_at": (now + timedelta(days=3)).strftime("%Y-%m-%dT10:00:00Z"),
        },
    )

    ev_resp = c1.get("/api/v1/calendar/events", headers=h1)
    assert ev_resp.status_code == 200
    events = ev_resp.get_json()["events"]
    layers = {ev["extendedProps"]["layer"] for ev in events}
    assert {"schedule_block", "task_deadline", "assessment_deadline", "revision_due"} <= layers

    # Deleting the schedule block must NOT delete t1
    blk_del = c1.delete(f"/api/v1/schedule-blocks/{blk_id}", headers=h1)
    assert blk_del.status_code == 200
    t1_check = c1.get("/api/v1/tasks?pending_only=true&unscheduled=true", headers=h1).get_json()["tasks"]
    assert t1["id"] in [t["id"] for t in t1_check]

    # 7. Ownership isolation between users
    assert c2.patch(f"/api/v1/tasks/{t1['id']}", headers=h2, json={"title": "Hijack"}).status_code == 404
    assert c2.delete(f"/api/v1/study-patterns/{pat_id}", headers=h2).status_code == 404

    # 8. Persistence across fresh Flask app instance
    fresh_app = create_app(
        "testing",
        config_overrides={
            "JWT_SECRET_KEY": "test-only-jwt-secret-key-at-least-32-bytes-long",
        },
    )
    fresh_client = fresh_app.test_client()
    fresh_login = fresh_client.post(
        "/api/v1/auth/login",
        json={"identifier": "planner_one", "password": "StrongPassword123!"},
    )
    fresh_h = {"Authorization": f"Bearer {fresh_login.get_json()['access_token']}"}
    persisted_plan = fresh_client.get(f"/api/v1/daily-plans/{plan_date_str}", headers=fresh_h).get_json()
    assert persisted_plan["daily_plan"]["day_profile"] == "internship"
    assert len(persisted_plan["blocks"]) == 3

    with app.app_context():
        db.session.remove()
        db.drop_all()
