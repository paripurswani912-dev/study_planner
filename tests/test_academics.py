"""Phase 2 tests for tracks, subjects, independent topic states, assessments, and GATE rotation."""

from __future__ import annotations

import os
import uuid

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


def test_workspace_routes_render(client):
    """Verify all 4 Phase 2 OneNote 3-panel workspace pages render cleanly."""
    for path, title in [
        ("/workspace/gate", "GATE Manager"),
        ("/workspace/college", "College Manager"),
        ("/workspace/ai", "AI Learning Manager"),
        ("/workspace/internship", "Internship Prep"),
    ]:
        resp = client.get(path)
        assert resp.status_code == 200
        assert title in resp.get_data(as_text=True)


@pytest.mark.skipif(
    not RUN_PG_TESTS,
    reason="Set RUN_PG_INTEGRATION_TESTS=1 to run PostgreSQL Phase 2 integration tests.",
)
def test_academics_independent_topics_rotation_and_isolation():
    """Verify tracks, independent topic tracking, assessments, GATE rotation, and ownership."""
    app = create_app(
        "testing",
        config_overrides={
            "JWT_SECRET_KEY": "test-only-jwt-secret-key-at-least-32-bytes-long",
        },
    )
    with app.app_context():
        db.drop_all()
        db.create_all()

    client1 = app.test_client()
    client2 = app.test_client()
    h1 = _register_and_headers(client1, "u1@example.com", "user_one")
    h2 = _register_and_headers(client2, "u2@example.com", "user_two")

    # 1. Verify auto-seeded default tracks use official 5-colour palette
    tracks_resp = client1.get("/api/v1/tracks", headers=h1)
    assert tracks_resp.status_code == 200
    tracks = tracks_resp.get_json()["tracks"]
    slugs = [t["slug"] for t in tracks]
    assert slugs == ["gate", "college", "ai_learning", "internship_prep", "general"]
    colors = {t["slug"]: t["color"] for t in tracks}
    assert colors["gate"] == "#3A405A"
    assert colors["college"] == "#AEC5EB"
    assert colors["ai_learning"] == "#E9AFA3"
    assert colors["internship_prep"] == "#F9DEC9"
    assert colors["general"] == "#685044"

    # 2. Create GATE subjects (Math anchor + OS + Algorithms) and College/AI/Internship subjects
    math_subj = client1.post(
        "/api/v1/subjects",
        headers=h1,
        json={"track_slug": "gate", "name": "Engineering Mathematics", "weightage_marks": 13},
    ).get_json()["subject"]
    os_subj = client1.post(
        "/api/v1/subjects",
        headers=h1,
        json={"track_slug": "gate", "name": "Operating Systems", "code": "GATE-OS", "weightage_marks": 9},
    ).get_json()["subject"]
    algo_subj = client1.post(
        "/api/v1/subjects",
        headers=h1,
        json={"track_slug": "gate", "name": "Algorithms", "weightage_marks": 8},
    ).get_json()["subject"]

    college_subj = client1.post(
        "/api/v1/subjects",
        headers=h1,
        json={"track_slug": "college", "name": "ML Systems", "code": "CS401", "semester": "Sem 6", "credits": 4.0},
    )
    assert college_subj.status_code == 201

    intern_subj = client1.post(
        "/api/v1/subjects",
        headers=h1,
        json={"track_slug": "internship_prep", "name": "DSA & Dynamic Programming", "category": "Coding"},
    )
    assert intern_subj.status_code == 201

    # 3. Independent topic states: concept completed, PYQ in progress, revision due, weak flagged
    t1_resp = client1.post(
        f"/api/v1/subjects/{os_subj['id']}/topics",
        headers=h1,
        json={
            "title": "Deadlocks & Banker's Algorithm",
            "concept_status": "completed",
            "pyq_status": "in_progress",
            "pyq_solved_count": 12,
            "pyq_target_count": 20,
            "revision_status": "due",
            "next_revision_date": "2026-12-10",
            "confidence_level": 3,
            "is_weak": True,
            "practice_accuracy_pct": 68.5,
            "practice_attempts_count": 2,
        },
    )
    assert t1_resp.status_code == 201
    t1 = t1_resp.get_json()["topic"]
    assert t1["concept_status"] == "completed"
    assert t1["concept_completed_at"] is not None
    assert t1["pyq_status"] == "in_progress"
    assert t1["pyq_completed_at"] is None
    assert t1["revision_status"] == "due"
    assert t1["next_revision_date"] == "2026-12-10"
    assert t1["is_weak"] is True
    assert t1["practice_accuracy_pct"] == 68.5

    t2_resp = client1.post(
        f"/api/v1/subjects/{os_subj['id']}/topics",
        headers=h1,
        json={
            "title": "CPU Scheduling",
            "concept_status": "completed",
            "pyq_status": "completed",
            "pyq_solved_count": 25,
            "pyq_target_count": 25,
            "confidence_level": 5,
        },
    )
    assert t2_resp.status_code == 201
    prog = t2_resp.get_json()["subject_progress"]
    assert prog["concept_progress_pct"] == 100.0
    assert prog["pyq_progress_pct"] == 50.0
    assert prog["weak_topics_count"] == 1
    assert prog["revision_pending_count"] == 1

    # Filter weak topics & log a user-controlled revision
    weak_list = client1.get(
        f"/api/v1/subjects/{os_subj['id']}/topics?weak_only=true", headers=h1
    ).get_json()["topics"]
    assert len(weak_list) == 1
    assert weak_list[0]["id"] == t1["id"]

    rev_patch = client1.patch(
        f"/api/v1/topics/{t1['id']}",
        headers=h1,
        json={"revision_status": "revised", "next_revision_date": "2026-12-17", "confidence_level": 4},
    )
    assert rev_patch.status_code == 200
    assert rev_patch.get_json()["topic"]["revision_count"] == 1

    # 4. Assessments across tracks
    mock_resp = client1.post(
        "/api/v1/assessments",
        headers=h1,
        json={
            "track_slug": "gate",
            "subject_id": os_subj["id"],
            "assessment_type": "gate_mock",
            "title": "OS Subject Mock #1",
            "score": 18.5,
            "max_score": 25,
            "accuracy_pct": 82.0,
            "status": "completed",
        },
    )
    assert mock_resp.status_code == 201

    # 5. GATE Mathematics Daily Anchor + Editable Rotation
    rot_put = client1.put(
        "/api/v1/gate/rotation",
        headers=h1,
        json={
            "anchor_subject_id": math_subj["id"],
            "anchor_daily_minutes": 75,
            "rotation_order": [os_subj["id"], algo_subj["id"]],
        },
    )
    assert rot_put.status_code == 200
    rot = rot_put.get_json()
    assert rot["anchor_subject"]["id"] == math_subj["id"]
    assert rot["anchor_daily_minutes"] == 75
    assert rot["current_subject"]["id"] == os_subj["id"]
    assert rot["next_subject"]["id"] == algo_subj["id"]

    rot_adv = client1.post("/api/v1/gate/rotation/advance", headers=h1)
    assert rot_adv.status_code == 200
    assert rot_adv.get_json()["current_subject"]["id"] == algo_subj["id"]

    # 6. Ownership isolation: User 2 cannot read or modify User 1's subject
    forbidden_subj = client2.get(f"/api/v1/subjects/{os_subj['id']}", headers=h2)
    assert forbidden_subj.status_code == 404
    forbidden_topic = client2.patch(
        f"/api/v1/topics/{t1['id']}", headers=h2, json={"is_weak": False}
    )
    assert forbidden_topic.status_code == 404

    # 7. Persistence across fresh Flask app instance
    fresh_app = create_app(
        "testing",
        config_overrides={
            "JWT_SECRET_KEY": "test-only-jwt-secret-key-at-least-32-bytes-long",
        },
    )
    fresh_client = fresh_app.test_client()
    fresh_login = fresh_client.post(
        "/api/v1/auth/login",
        json={"identifier": "user_one", "password": "StrongPassword123!"},
    )
    fresh_headers = {"Authorization": f"Bearer {fresh_login.get_json()['access_token']}"}
    persisted_subjects = fresh_client.get(
        "/api/v1/subjects?track_slug=gate", headers=fresh_headers
    ).get_json()["subjects"]
    assert len(persisted_subjects) == 3

    # Soft-deleting OS cleans it out of GATE rotation
    del_os = fresh_client.delete(f"/api/v1/subjects/{os_subj['id']}", headers=fresh_headers)
    assert del_os.status_code == 200
    rot_after = fresh_client.get("/api/v1/gate/rotation", headers=fresh_headers).get_json()
    assert rot_after["rotation_order"] == [algo_subj["id"]]

    with app.app_context():
        db.session.remove()
        db.drop_all()
