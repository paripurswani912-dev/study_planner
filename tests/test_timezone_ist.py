"""Timezone correctness tests for Asia/Kolkata (IST, UTC+05:30) and midnight boundaries."""

from __future__ import annotations

import os
import uuid
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from app import create_app
from app.extensions import db
from app.services.timeutils import (
    clip_interval_seconds_by_local_day,
    local_day_bounds_utc,
)

RUN_PG_TESTS = os.getenv("RUN_PG_INTEGRATION_TESTS") == "1"
IST = ZoneInfo("Asia/Kolkata")


def _register_and_headers(client, email: str, username: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "username": username,
            "password": "StrongPassword123!",
            "display_name": username,
            "device_id": str(uuid.uuid4()),
            "device_name": "IST Pytest Client",
        },
    )
    assert resp.status_code == 201
    token = resp.get_json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_ist_day_bounds_and_midnight_interval_clipping():
    """Unit test local IST calendar day bounds, 4 AM IST, midnight, and cross-midnight splits."""
    start_utc, end_utc = local_day_bounds_utc(date(2026, 12, 6), IST)
    assert start_utc == datetime(2026, 12, 5, 18, 30, tzinfo=timezone.utc)
    assert end_utc == datetime(2026, 12, 6, 18, 30, tzinfo=timezone.utc)

    # 4:00 AM IST -> 2026-12-05T22:30Z must belong completely to 2026-12-06 IST
    early_split = clip_interval_seconds_by_local_day(
        datetime(2026, 12, 5, 22, 30, tzinfo=timezone.utc),
        datetime(2026, 12, 5, 23, 30, tzinfo=timezone.utc),
        3600,
        IST,
    )
    assert early_split == {date(2026, 12, 6): 3600}

    # Crossing midnight IST: 23:30 IST (18:00Z) -> 01:00 IST (19:30Z) = 1800s Dec 6 + 3600s Dec 7
    cross_split = clip_interval_seconds_by_local_day(
        datetime(2026, 12, 6, 18, 0, tzinfo=timezone.utc),
        datetime(2026, 12, 6, 19, 30, tzinfo=timezone.utc),
        5400,
        IST,
    )
    assert cross_split == {
        date(2026, 12, 6): 1800,
        date(2026, 12, 7): 3600,
    }


@pytest.mark.skipif(
    not RUN_PG_TESTS,
    reason="Set RUN_PG_INTEGRATION_TESTS=1 to run PostgreSQL IST timezone integration tests.",
)
def test_ist_sessions_dashboard_analytics_planner_and_calendar(monkeypatch):
    """End-to-end PostgreSQL tests for 4 AM IST, midnight, cross-midnight, Dashboard & Calendar."""
    app = create_app(
        "testing",
        config_overrides={
            "JWT_SECRET_KEY": "test-only-jwt-secret-key-at-least-32-bytes-long",
        },
    )
    with app.app_context():
        db.drop_all()
        db.create_all()

    c = app.test_client()
    h = _register_and_headers(c, "ist_user@example.com", "ist_learner")

    # Confirm default Asia/Kolkata and reject invalid IANA timezone
    me = c.get("/api/v1/auth/me", headers=h).get_json()["user"]
    assert me["timezone"] == "Asia/Kolkata"
    bad_tz = c.patch("/api/v1/auth/me", headers=h, json={"timezone": "Invalid/Zone"})
    assert bad_tz.status_code == 400

    # 1. Log 4:00 AM - 5:00 AM IST session on 2026-12-06 (2026-12-05T22:30Z - 23:30Z)
    r_4am = c.post(
        "/api/v1/sessions/manual",
        headers=h,
        json={
            "track_slug": "gate",
            "started_at": "2026-12-06T04:00:00+05:30",
            "ended_at": "2026-12-06T05:00:00+05:30",
            "notes": "4 AM IST Math Anchor",
        },
    )
    assert r_4am.status_code == 201

    # History date filters respect IST bounds (2026-12-06 includes it; 2026-12-05 excludes it)
    hist_dec6 = c.get("/api/v1/sessions?from=2026-12-06&to=2026-12-06", headers=h).get_json()
    assert hist_dec6["summary"]["session_count"] == 1
    assert hist_dec6["summary"]["total_seconds"] == 3600

    hist_dec5 = c.get("/api/v1/sessions?from=2026-12-05&to=2026-12-05", headers=h).get_json()
    assert hist_dec5["summary"]["session_count"] == 0

    # 2. Log session right before midnight IST: 23:40 - 23:55 IST on 2026-12-06 (15m = 900s)
    r_pre_mid = c.post(
        "/api/v1/sessions/manual",
        headers=h,
        json={
            "track_slug": "gate",
            "started_at": "2026-12-06T23:40:00+05:30",
            "ended_at": "2026-12-06T23:55:00+05:30",
        },
    )
    assert r_pre_mid.status_code == 201

    # 3. Log session crossing midnight IST: 2026-12-06 23:30 IST -> 2026-12-07 01:00 IST (90m = 5400s)
    # 30m (1800s) on Dec 6 + 60m (3600s) on Dec 7
    r_cross = c.post(
        "/api/v1/sessions/manual",
        headers=h,
        json={
            "track_slug": "college",
            "started_at": "2026-12-06T23:30:00+05:30",
            "ended_at": "2026-12-07T01:00:00+05:30",
        },
    )
    assert r_cross.status_code == 201

    # 4. Log session shortly after midnight IST: 2026-12-07 00:15 IST -> 00:45 IST (30m = 1800s)
    r_post_mid = c.post(
        "/api/v1/sessions/manual",
        headers=h,
        json={
            "track_slug": "ai_learning",
            "started_at": "2026-12-07T00:15:00+05:30",
            "ended_at": "2026-12-07T00:45:00+05:30",
        },
    )
    assert r_post_mid.status_code == 201

    # 5. Create & edit schedule blocks across IST 4 AM and midnight
    # Pattern slot 08:00-09:00 must create 02:30Z-03:30Z on 2026-12-07
    pat = c.post(
        "/api/v1/study-patterns",
        headers=h,
        json={
            "name": "IST Morning",
            "day_profile": "college",
            "target_minutes": 240,
            "template_slots": [
                {
                    "start_time": "08:00",
                    "end_time": "09:00",
                    "title": "IST 8 AM Pattern Slot",
                    "block_kind": "planned_study",
                    "energy_level": "high",
                }
            ],
        },
    ).get_json()["pattern"]
    applied = c.post(
        "/api/v1/daily-plans/2026-12-07/apply-pattern",
        headers=h,
        json={"pattern_id": pat["id"]},
    ).get_json()
    pat_blk = applied["created_blocks"][0]
    assert pat_blk["start_at"].startswith("2026-12-07T02:30:00")

    # Calendar creation at 4 AM IST (2026-12-07) + editing to cross IST midnight (Dec 7 -> Dec 8)
    cal_blk = c.post(
        "/api/v1/schedule-blocks",
        headers=h,
        json={
            "title": "Early Morning GATE",
            "start_at": "2026-12-07T04:00:00+05:30",
            "end_at": "2026-12-07T05:00:00+05:30",
        },
    ).get_json()["schedule_block"]

    dp_dec6 = c.get("/api/v1/daily-plans/2026-12-06", headers=h).get_json()["blocks"]
    assert all(b["id"] != cal_blk["id"] for b in dp_dec6)
    dp_dec7 = c.get("/api/v1/daily-plans/2026-12-07", headers=h).get_json()["blocks"]
    assert any(b["id"] == cal_blk["id"] for b in dp_dec7)

    # Edit block via PATCH to 2026-12-07T23:00+05:30 -> 2026-12-08T00:30+05:30 (1.0h Dec 7, 0.5h Dec 8)
    edited = c.patch(
        f"/api/v1/schedule-blocks/{cal_blk['id']}",
        headers=h,
        json={
            "start_at": "2026-12-07T23:00:00+05:30",
            "end_at": "2026-12-08T00:30:00+05:30",
        },
    )
    assert edited.status_code == 200
    assert edited.get_json()["schedule_block"]["start_at"].startswith("2026-12-07T17:30:00")

    # Calendar feed lists assessment due at 02:00 IST on Dec 7 under 2026-12-07 (not Dec 6 UTC)
    c.post(
        "/api/v1/assessments",
        headers=h,
        json={
            "track_slug": "college",
            "assessment_type": "college_assignment",
            "title": "Midnight IST Lab Submission",
            "due_at": "2026-12-07T02:00:00+05:30",
        },
    )
    cal_events = c.get(
        "/api/v1/calendar/events?start=2026-12-06T00:00:00%2B05:30&end=2026-12-09T00:00:00%2B05:30",
        headers=h,
    ).get_json()["events"]
    assess_ev = next(e for e in cal_events if e["extendedProps"]["layer"] == "assessment_deadline")
    assert assess_ev["start"] == "2026-12-07"

    # 6. Pin server utc_now to 2026-12-06T20:00:00Z == 2026-12-07 01:30 AM IST
    # Dashboard & Analytics MUST report today="2026-12-07" (NOT "2026-12-06" UTC)!
    monkeypatch.setattr(
        "app.api.analytics.utc_now",
        lambda: datetime(2026, 12, 6, 20, 0, tzinfo=timezone.utc),
    )

    dash = c.get("/api/v1/dashboard/summary", headers=h).get_json()
    assert dash["today"] == "2026-12-07"
    assert dash["timezone"] == "Asia/Kolkata"
    # Actual on Dec 7 IST: 60m (cross-midnight post-00:00) + 30m (00:15-00:45) = 5400s
    assert dash["today_actual_seconds"] == 5400
    # Planned on Dec 7 IST: 60m (08:00-09:00 pattern) + 60m (23:00-00:00 portion of edited block) = 120m
    assert dash["today_planned_minutes"] == 120

    an = c.get("/api/v1/analytics/overview?days=7", headers=h).get_json()
    assert an["today"] == "2026-12-07"
    by_day = {row["date"]: row for row in an["daily_series"]}
    # Dec 6 IST actual: 60m (4 AM) + 15m (23:40-23:55) + 30m (23:30-00:00) = 105m = 1.75h
    assert by_day["2026-12-06"]["actual_hours"] == 1.75
    # Dec 7 IST actual: 60m (00:00-01:00) + 30m (00:15-00:45) = 90m = 1.5h
    assert by_day["2026-12-07"]["actual_hours"] == 1.5
    assert by_day["2026-12-07"]["planned_hours"] == 2.0

    with app.app_context():
        db.session.remove()
        db.drop_all()
