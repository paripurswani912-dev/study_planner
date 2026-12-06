"""Phase 7 tests: IndexedDB outbox sync push/pull, conflict detection, idempotency & optional SM-2."""

from __future__ import annotations

import os
import uuid

import pytest

from app import create_app
from app.extensions import db
from app.services.sm2 import compute_sm2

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
            "device_name": "Sync Pytest Client",
        },
    )
    assert resp.status_code == 201
    token = resp.get_json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_sm2_interval_progression_and_reset():
    from datetime import date

    ref = date(2026, 12, 6)
    r1 = compute_sm2(quality=5, current_ef=None, current_interval=None, revision_count=0, today_local=ref)
    assert r1["interval_days"] == 1
    assert r1["ease_factor"] == 2.6
    assert r1["suggested_next_date"] == "2026-12-07"

    r2 = compute_sm2(quality=4, current_ef=r1["ease_factor"], current_interval=r1["interval_days"], revision_count=1, today_local=ref)
    assert r2["interval_days"] == 6
    assert r2["suggested_next_date"] == "2026-12-12"

    r3 = compute_sm2(quality=4, current_ef=r2["ease_factor"], current_interval=r2["interval_days"], revision_count=2, today_local=ref)
    assert r3["interval_days"] == 16

    # Low recall resets interval to 1 day without falling below EF 1.3
    lapse = compute_sm2(quality=0, current_ef=1.4, current_interval=16, revision_count=3, today_local=ref)
    assert lapse["interval_days"] == 1
    assert lapse["ease_factor"] == 1.3


def test_offline_sync_js_and_sw_served(client):
    assert client.get("/static/js/offline_sync.js").status_code == 200
    sw_resp = client.get("/sw.js")
    assert sw_resp.status_code == 200
    assert "study-planner-shell-v2" in sw_resp.get_data(as_text=True)
    assert "offline_sync.js" in sw_resp.get_data(as_text=True)

    rev_resp = client.get("/revisions")
    assert rev_resp.status_code == 200
    assert "suggest-sm2-btn" in rev_resp.get_data(as_text=True)


@pytest.mark.skipif(
    not RUN_PG_TESTS,
    reason="Set RUN_PG_INTEGRATION_TESTS=1 to run PostgreSQL Phase 7 sync integration tests.",
)
def test_sync_push_pull_idempotency_conflict_and_sm2():
    """Verify idempotent sync push, optimistic version conflicts, incremental pull & SM-2 helper."""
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
    h1 = _register_and_headers(c1, "sync1@example.com", "sync_one")
    h2 = _register_and_headers(c2, "sync2@example.com", "sync_two")

    device_id = str(uuid.uuid4())
    offline_task_id = str(uuid.uuid4())
    offline_subj_id = str(uuid.uuid4())
    m1_id = str(uuid.uuid4())
    m2_id = str(uuid.uuid4())

    # 1. Push offline-created subject + task
    push1 = c1.post(
        "/api/v1/sync/push",
        headers=h1,
        json={
            "device_id": device_id,
            "mutations": [
                {
                    "client_mutation_id": m1_id,
                    "entity_type": "subject",
                    "entity_id": offline_subj_id,
                    "operation": "upsert",
                    "payload": {"track_slug": "gate", "name": "Discrete Mathematics"},
                },
                {
                    "client_mutation_id": m2_id,
                    "entity_type": "task",
                    "entity_id": offline_task_id,
                    "operation": "upsert",
                    "payload": {
                        "title": "Offline Graph Theory PYQs",
                        "track_slug": "gate",
                        "energy_level": "high",
                        "priority": 3,
                    },
                },
            ],
        },
    )
    assert push1.status_code == 200
    res1 = push1.get_json()["results"]
    assert [r["status"] for r in res1] == ["applied", "applied"]
    assert res1[1]["server_record"]["version"] == 1

    # 2. Replaying same client_mutation_id returns 'duplicate' without double-applying
    dup = c1.post(
        "/api/v1/sync/push",
        headers=h1,
        json={
            "device_id": device_id,
            "mutations": [
                {
                    "client_mutation_id": m2_id,
                    "entity_type": "task",
                    "entity_id": offline_task_id,
                    "operation": "upsert",
                    "payload": {"title": "Should Be Ignored"},
                }
            ],
        },
    )
    assert dup.status_code == 200
    assert dup.get_json()["results"][0]["status"] == "duplicate"

    # 3. Online edit bumps version to 2
    online_patch = c1.patch(
        f"/api/v1/tasks/{offline_task_id}",
        headers=h1,
        json={"title": "Online Newer Title"},
    )
    assert online_patch.status_code == 200
    assert online_patch.get_json()["task"]["version"] == 2

    # 4. Stale offline mutation with base_version=1 must fail as 'conflict' without overwriting
    stale_push = c1.post(
        "/api/v1/sync/push",
        headers=h1,
        json={
            "device_id": device_id,
            "mutations": [
                {
                    "client_mutation_id": str(uuid.uuid4()),
                    "entity_type": "task",
                    "entity_id": offline_task_id,
                    "operation": "upsert",
                    "base_version": 1,
                    "payload": {"title": "Stale Overwrite Attempt"},
                }
            ],
        },
    )
    assert stale_push.status_code == 200
    stale_res = stale_push.get_json()["results"][0]
    assert stale_res["status"] == "conflict"
    assert stale_res["server_record"]["title"] == "Online Newer Title"
    assert stale_res["server_record"]["version"] == 2

    # 5. Cross-user ownership conflict isolation
    hijack = c2.post(
        "/api/v1/sync/push",
        headers=h2,
        json={
            "mutations": [
                {
                    "client_mutation_id": str(uuid.uuid4()),
                    "entity_type": "task",
                    "entity_id": offline_task_id,
                    "operation": "delete",
                }
            ]
        },
    )
    assert hijack.get_json()["results"][0]["status"] == "conflict"

    # 6. Incremental /sync/pull + soft delete propagation
    pull1 = c1.get("/api/v1/sync/pull", headers=h1).get_json()
    cursor = pull1["server_now"]
    assert any(t["id"] == offline_task_id for t in pull1["changes"]["tasks"])

    c1.post(
        "/api/v1/sync/push",
        headers=h1,
        json={
            "mutations": [
                {
                    "client_mutation_id": str(uuid.uuid4()),
                    "entity_type": "task",
                    "entity_id": offline_task_id,
                    "operation": "delete",
                    "base_version": 2,
                }
            ]
        },
    )
    pull2_resp = c1.get(f"/api/v1/sync/pull?since={cursor}", headers=h1)
    assert pull2_resp.status_code == 200
    pull2 = pull2_resp.get_json()
    deleted_tasks = [t for t in pull2["changes"]["tasks"] if t["id"] == offline_task_id]
    assert len(deleted_tasks) == 1
    assert deleted_tasks[0]["deleted"] is True

    # 7. Optional SM-2 Preview & Log inside Revision Manager
    topic = c1.post(
        f"/api/v1/subjects/{offline_subj_id}/topics",
        headers=h1,
        json={"title": "Recurrence Relations", "revision_status": "due"},
    ).get_json()["topic"]

    preview = c1.post(
        "/api/v1/revisions/sm2-preview",
        headers=h1,
        json={"topic_id": topic["id"], "quality": 4},
    )
    assert preview.status_code == 200
    assert preview.get_json()["preview"]["interval_days"] == 1

    log_sm2 = c1.post(
        "/api/v1/revisions/log",
        headers=h1,
        json={"topic_id": topic["id"], "confidence_after": 4, "use_sm2": True, "quality": 4},
    )
    assert log_sm2.status_code == 201
    t_after = log_sm2.get_json()["topic"]
    assert t_after["interval_days"] == 1
    assert t_after["ease_factor"] == 2.5
    assert t_after["revision_status"] == "scheduled"

    with app.app_context():
        db.session.remove()
        db.drop_all()
