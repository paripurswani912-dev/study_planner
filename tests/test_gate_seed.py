"""Tests for GATE 2027 CS Syllabus + 3 PYQ Books catalog and idempotent seeder."""

from __future__ import annotations

import os
import uuid

import pytest

from app import create_app
from app.extensions import db
from app.models.academics import GateRotationSetting, Subject, Topic
from app.models.user import User
from scripts.seed_gate_2027_pyq import (
    GATE_SUBJECT_CATALOG,
    seed_gate_data,
    validate_catalog,
)

RUN_PG_TESTS = os.getenv("RUN_PG_INTEGRATION_TESTS") == "1"


def test_gate_catalog_book_totals_and_syllabus():
    """Verify exact subject, topic, and PYQ totals from GATE 2027 CS PDF + 3 PYQ books."""
    summary = validate_catalog()
    assert summary == {"subjects": 11, "topics": 472, "pyqs": 3823}

    by_book: dict[str, int] = {}
    for spec in GATE_SUBJECT_CATALOG:
        assert spec.gate_2027_syllabus.strip()
        for ch in spec.chapters:
            by_book[ch.book] = by_book.get(ch.book, 0) + ch.expected_total

    assert by_book == {
        "Book 1": 1263,  # 358 Alg + 242 CD + 238 DS + 1 Prog + 131 C + 293 TOC
        "Book 2": 1435,  # 251 COA + 226 CN + 302 DBMS + 313 DL + 343 OS
        "Book 3": 1125,  # 51+88+78+173 DM + 69+112+125 EM + 48+197+19+165 GA
    }
    assert sum(by_book.values()) == 3823


@pytest.mark.skipif(
    not RUN_PG_TESTS,
    reason="PostgreSQL integration test disabled; set RUN_PG_INTEGRATION_TESTS=1",
)
def test_seed_gate_data_idempotent_and_preserves_progress():
    """Seeding creates all 11 subjects & 472 topics and preserves existing progress on rerun."""
    app = create_app(
        "testing",
        config_overrides={
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "postgresql+psycopg://study_planner:study_planner_dev@localhost:5432/study_planner_test",
        },
    )
    with app.app_context():
        db.create_all()
        user = User(
            id=uuid.uuid4(),
            email=f"gate_seed_{uuid.uuid4().hex[:8]}@example.com",
            username=f"gate_seed_{uuid.uuid4().hex[:8]}",
            password_hash="not-used-in-direct-seed-test",
            display_name="Gate Seed Tester",
            timezone="Asia/Kolkata",
        )
        db.session.add(user)
        db.session.commit()

        try:
            # 1. Dry-run makes no database writes.
            dry_summary = seed_gate_data(user.id, dry_run=True)
            assert dry_summary["dry_run"] is True
            assert dry_summary["subjects_created"] == 11
            assert dry_summary["topics_created"] == 472
            assert Subject.query.filter_by(user_id=user.id).count() == 0

            # 2. Live seed creates everything cleanly.
            first = seed_gate_data(user.id)
            assert first["dry_run"] is False
            assert first["subjects_created"] == 11
            assert first["topics_created"] == 472
            assert first["total_target_pyqs"] == 3823
            assert first["rotation_configured"] is True

            subjects = Subject.query.filter_by(user_id=user.id, deleted_at=None).all()
            topics = Topic.query.filter_by(user_id=user.id, deleted_at=None).all()
            assert len(subjects) == 11
            assert len(topics) == 472
            assert sum(t.pyq_target_count or 0 for t in topics) == 3823

            rot = GateRotationSetting.query.filter_by(user_id=user.id).first()
            assert rot is not None
            math_subj = next(s for s in subjects if s.code == "GATE-MATH")
            assert rot.anchor_subject_id == math_subj.id
            assert len(rot.rotation_order) == 10

            # 3. Simulate learner progress on one topic, then re-run seeder.
            dp_topic = next(t for t in topics if t.title == "Dynamic Programming")
            dp_topic.concept_status = "completed"
            dp_topic.pyq_status = "in_progress"
            dp_topic.pyq_solved_count = 7
            dp_topic.is_weak = True
            db.session.commit()

            second = seed_gate_data(user.id)
            assert second["subjects_created"] == 0
            assert second["topics_created"] == 0
            assert second["topics_preserved"] == 472

            db.session.expire_all()
            refetched = db.session.get(Topic, dp_topic.id)
            assert refetched.concept_status == "completed"
            assert refetched.pyq_status == "in_progress"
            assert refetched.pyq_solved_count == 7
            assert refetched.pyq_target_count == 10
            assert refetched.is_weak is True
        finally:
            db.session.rollback()
            db.session.delete(user)
            db.session.commit()
