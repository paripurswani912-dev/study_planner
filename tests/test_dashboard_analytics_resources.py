"""Phase 5 tests for Live Dashboard Summary, Progress Analytics & Resource Library."""

from __future__ import annotations

import io
import os
import tempfile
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


def test_phase5_web_routes_and_chartjs_asset(client):
    """Verify Dashboard, Analytics, Resource Library pages and local Chart.js asset serve 200."""
    for path, marker in [
        ("/dashboard", "dash-planned-actual-chart"),
        ("/analytics", "an-pva-chart"),
        ("/resources", "Resource Folders"),
    ]:
        resp = client.get(path)
        assert resp.status_code == 200
        assert marker in resp.get_data(as_text=True)

    chart_resp = client.get("/static/vendor/chartjs/chart.umd.min.js")
    assert chart_resp.status_code == 200
    assert b"Chart" in chart_resp.data


@pytest.mark.skipif(
    not RUN_PG_TESTS,
    reason="Set RUN_PG_INTEGRATION_TESTS=1 to run PostgreSQL Phase 5 integration tests.",
)
def test_phase5_dashboard_analytics_and_resources():
    """Verify Dashboard metrics, Planned-vs-Actual analytics, GATE mocks & Resource upload/download."""
    with tempfile.TemporaryDirectory() as upload_dir:
        app = create_app(
            "testing",
            config_overrides={
                "JWT_SECRET_KEY": "test-only-jwt-secret-key-at-least-32-bytes-long",
                "UPLOAD_LOCAL_DIR": upload_dir,
            },
        )
        with app.app_context():
            db.drop_all()
            db.create_all()

        c1 = app.test_client()
        c2 = app.test_client()
        h1 = _register_and_headers(c1, "dash1@example.com", "dash_one")
        h2 = _register_and_headers(c2, "dash2@example.com", "dash_two")

        now = datetime.now(timezone.utc)
        today = now.date()

        # 1. Seed GATE subject, weak/due topic, completed mock, pending/overdue tasks, block & sessions
        os_subj = c1.post(
            "/api/v1/subjects",
            headers=h1,
            json={"track_slug": "gate", "name": "Operating Systems"},
        ).get_json()["subject"]

        c1.post(
            f"/api/v1/subjects/{os_subj['id']}/topics",
            headers=h1,
            json={
                "title": "Semaphores & Mutex",
                "concept_status": "completed",
                "pyq_status": "in_progress",
                "revision_status": "due",
                "next_revision_date": today.isoformat(),
                "is_weak": True,
                "confidence_level": 2,
            },
        )

        c1.post(
            "/api/v1/assessments",
            headers=h1,
            json={
                "track_slug": "gate",
                "subject_id": os_subj["id"],
                "assessment_type": "gate_mock",
                "title": "GATE Mock Test #1",
                "score": 58,
                "max_score": 100,
                "accuracy_pct": 76.5,
                "status": "completed",
            },
        )

        c1.post(
            "/api/v1/tasks",
            headers=h1,
            json={
                "title": "Overdue OS Lab Task",
                "track_slug": "college",
                "priority": 4,
                "energy_level": "high",
                "due_at": (now - timedelta(days=1)).strftime("%Y-%m-%dT12:00:00Z"),
            },
        )

        c1.post(
            "/api/v1/schedule-blocks",
            headers=h1,
            json={
                "title": "GATE Morning Block",
                "track_slug": "gate",
                "subject_id": os_subj["id"],
                "start_at": f"{today.isoformat()}T08:00:00Z",
                "end_at": f"{today.isoformat()}T10:00:00Z",
            },
        )

        c1.post(
            "/api/v1/sessions/manual",
            headers=h1,
            json={
                "track_slug": "gate",
                "subject_id": os_subj["id"],
                "duration_minutes": 90,
                "focus_rating": 5,
                "notes": "Synchronization notes & PYQs",
            },
        )

        # 2. Dashboard Summary Endpoint
        dash_resp = c1.get("/api/v1/dashboard/summary", headers=h1)
        assert dash_resp.status_code == 200
        dash = dash_resp.get_json()
        assert dash["today_planned_minutes"] == 120
        assert dash["today_actual_seconds"] == 5400
        assert dash["tasks_summary"]["pending_count"] == 1
        assert dash["tasks_summary"]["overdue_count"] == 1
        assert dash["revisions_summary"]["due_count"] == 1
        assert dash["revisions_summary"]["weak_count"] == 1
        assert len(dash["weekly_planned_vs_actual"]) == 7
        assert len(dash["track_distribution"]) == 5
        gate_dist = next(t for t in dash["track_distribution"] if t["slug"] == "gate")
        assert gate_dist["actual_hours"] == 1.5

        # 3. Progress Analytics Overview Endpoint
        an_resp = c1.get("/api/v1/analytics/overview?days=14", headers=h1)
        assert an_resp.status_code == 200
        an = an_resp.get_json()
        assert an["totals"]["planned_hours"] == 2.0
        assert an["totals"]["actual_hours"] == 1.5
        assert an["totals"]["adherence_pct"] == 75.0
        assert an["totals"]["session_count"] == 1
        assert an["by_subject"][0]["subject_name"] == "Operating Systems"
        assert an["gate_mocks"][0]["accuracy_pct"] == 76.5
        assert an["weak_topics"][0]["title"] == "Semaphores & Mutex"

        # 4. Resource Library: Link, Markdown Note, PDF Upload + Download + Unsafe Extension Rejection
        link_res = c1.post(
            "/api/v1/resources",
            headers=h1,
            json={
                "title": "OSTEP Semaphore Chapter",
                "resource_type": "link",
                "track_slug": "gate",
                "subject_id": os_subj["id"],
                "external_url": "https://pages.cs.wisc.edu/~remzi/OSTEP/",
                "tags": ["ostep", "concurrency"],
                "is_favorite": True,
            },
        )
        assert link_res.status_code == 201

        pdf_bytes = b"%PDF-1.4\n%Study Planner Test PDF\n%%EOF\n"
        pdf_res = c1.post(
            "/api/v1/resources",
            headers=h1,
            data={
                "title": "OS Cheatsheet PDF",
                "track_slug": "gate",
                "subject_id": os_subj["id"],
                "file": (io.BytesIO(pdf_bytes), "os_cheatsheet.pdf", "application/pdf"),
            },
            content_type="multipart/form-data",
        )
        assert pdf_res.status_code == 201
        pdf_id = pdf_res.get_json()["resource"]["id"]
        assert pdf_res.get_json()["resource"]["has_file"] is True

        # Reject disallowed executable upload
        bad_upload = c1.post(
            "/api/v1/resources",
            headers=h1,
            data={
                "title": "Bad Binary",
                "file": (io.BytesIO(b"MZ..."), "payload.exe", "application/octet-stream"),
            },
            content_type="multipart/form-data",
        )
        assert bad_upload.status_code == 400

        # Download & verify bytes
        dl_resp = c1.get(f"/api/v1/resources/{pdf_id}/download", headers=h1)
        assert dl_resp.status_code == 200
        assert dl_resp.data == pdf_bytes
        assert "attachment" in dl_resp.headers["Content-Disposition"]

        # Search & filter resources
        favs = c1.get("/api/v1/resources?favorites_only=true", headers=h1).get_json()["resources"]
        assert len(favs) == 1
        assert favs[0]["title"] == "OSTEP Semaphore Chapter"

        # 5. Cross-user isolation & fresh app persistence
        assert c2.get(f"/api/v1/resources/{pdf_id}/download", headers=h2).status_code == 404
        assert c2.delete(f"/api/v1/resources/{pdf_id}", headers=h2).status_code == 404

        fresh_app = create_app(
            "testing",
            config_overrides={
                "JWT_SECRET_KEY": "test-only-jwt-secret-key-at-least-32-bytes-long",
                "UPLOAD_LOCAL_DIR": upload_dir,
            },
        )
        fresh_client = fresh_app.test_client()
        fresh_login = fresh_client.post(
            "/api/v1/auth/login",
            json={"identifier": "dash_one", "password": "StrongPassword123!"},
        )
        fresh_h = {"Authorization": f"Bearer {fresh_login.get_json()['access_token']}"}
        persisted_resources = fresh_client.get(
            f"/api/v1/resources?subject_id={os_subj['id']}", headers=fresh_h
        ).get_json()["resources"]
        assert len(persisted_resources) == 2

        with app.app_context():
            db.session.remove()
            db.drop_all()
