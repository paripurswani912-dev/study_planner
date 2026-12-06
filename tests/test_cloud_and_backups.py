"""Phase 6 tests: S3 storage abstraction, encrypted backup/restore, retention & live PG drill."""

from __future__ import annotations

import io
import os
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from unittest.mock import MagicMock, patch

import psycopg
import pytest
from werkzeug.datastructures import FileStorage

from app import create_app
from app.extensions import db
from app.services.storage import S3Storage
from scripts.backup_crypto import compute_sha256, decrypt_file, encrypt_file
from scripts.backup_db import select_keys_to_prune

RUN_PG_TESTS = os.getenv("RUN_PG_INTEGRATION_TESTS") == "1"


def test_production_s3_config_validation(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "prod-app-secret-8f2a9c4b71e04d65a9c8f11e2b3d4e5f")
    monkeypatch.setenv("JWT_SECRET_KEY", "prod-jwt-secret-1d9e4f6a20c84b1793e5d7a1c4f8b290")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@host:5432/db")
    monkeypatch.setenv("STORAGE_BACKEND", "s3")
    monkeypatch.delenv("S3_BUCKET_NAME", raising=False)
    monkeypatch.delenv("S3_ACCESS_KEY_ID", raising=False)
    monkeypatch.delenv("S3_SECRET_ACCESS_KEY", raising=False)

    with pytest.raises(RuntimeError, match="S3_BUCKET_NAME"):
        create_app("production")

    monkeypatch.setenv("S3_BUCKET_NAME", "study-planner-assets")
    monkeypatch.setenv("S3_ACCESS_KEY_ID", "test-key")
    monkeypatch.setenv("S3_SECRET_ACCESS_KEY", "test-secret")
    prod_app = create_app("production")
    assert prod_app.config["STORAGE_BACKEND"] == "s3"


def test_s3_storage_put_read_delete_roundtrip():
    mock_client = MagicMock()
    stored_blobs: dict[str, bytes] = {}

    def fake_put_object(Bucket, Key, Body, ContentType, Metadata):
        stored_blobs[Key] = Body

    def fake_get_object(Bucket, Key):
        return {"Body": io.BytesIO(stored_blobs[Key])}

    def fake_delete_object(Bucket, Key):
        stored_blobs.pop(Key, None)

    mock_client.put_object.side_effect = fake_put_object
    mock_client.get_object.side_effect = fake_get_object
    mock_client.delete_object.side_effect = fake_delete_object

    with patch("boto3.client", return_value=mock_client):
        storage = S3Storage(
            bucket_name="my-bucket",
            access_key_id="ak",
            secret_access_key="sk",
            endpoint_url="https://s3.us-west-004.backblazeb2.com",
            key_prefix="study_docs",
        )
        uid = uuid.uuid4()
        fs = FileStorage(
            stream=io.BytesIO(b"%PDF-1.4\nhello"),
            filename="notes.pdf",
            content_type="application/pdf",
        )
        obj = storage.put_object(uid, fs)
        assert obj.storage_key.startswith(f"study_docs/{uid}/")
        assert storage.read_object(obj.storage_key) == b"%PDF-1.4\nhello"
        storage.delete_object(obj.storage_key)
        assert obj.storage_key not in stored_blobs


def test_backup_crypto_roundtrip_and_tamper_detection():
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        src = tmp_dir / "sample.dump"
        enc = tmp_dir / "sample.dump.enc"
        dec = tmp_dir / "restored.dump"

        payload = b"PGDMP_SYNTHETIC_CONTENT_" * 500
        src.write_bytes(payload)

        encrypt_file(src, enc, "VeryStrongBackupPassphrase#2026")
        assert enc.read_bytes() != payload
        assert compute_sha256(enc) == compute_sha256(enc)

        decrypt_file(enc, dec, "VeryStrongBackupPassphrase#2026")
        assert dec.read_bytes() == payload

        # Wrong passphrase must fail authentication
        with pytest.raises(Exception):
            decrypt_file(enc, tmp_dir / "bad.dump", "WrongPassphrase123!")

        # Byte tampering must fail GCM tag verification
        tampered = bytearray(enc.read_bytes())
        tampered[-10] ^= 0xFF
        enc.write_bytes(bytes(tampered))
        with pytest.raises(Exception):
            decrypt_file(enc, tmp_dir / "tampered.dump", "VeryStrongBackupPassphrase#2026")


def test_retention_policy_7_daily_4_weekly_3_monthly():
    # Build 45 consecutive daily keys (2026-10-01 through 2026-11-14)
    from datetime import date, timedelta

    start = date(2026, 9, 1)
    keys = [
        f"backups/study_planner_{(start + timedelta(days=i)).strftime('%Y%m%d')}_203000Z.dump.enc"
        for i in range(75)
    ]
    to_prune = select_keys_to_prune(keys)
    kept = set(keys) - set(to_prune)
    # Must keep latest 7 daily + up to 4 Sundays + up to 3 1st-of-month snapshots
    assert "backups/study_planner_20261114_203000Z.dump.enc" in kept
    assert "backups/study_planner_20261101_203000Z.dump.enc" in kept
    assert "backups/study_planner_20261001_203000Z.dump.enc" in kept
    assert len(kept) <= 14
    assert len(to_prune) > 55


@pytest.mark.skipif(
    not RUN_PG_TESTS,
    reason="Set RUN_PG_INTEGRATION_TESTS=1 to run live PostgreSQL backup & restore drill.",
)
def test_live_encrypted_backup_and_restore_drill():
    """Real pg_dump -> AES-256-GCM encrypt -> SHA-256 verify -> pg_restore into clean DB."""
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
    reg = c.post(
        "/api/v1/auth/register",
        json={
            "email": "drill@example.com",
            "username": "drill_owner",
            "password": "StrongPassword123!",
            "display_name": "Drill Owner",
            "device_id": str(uuid.uuid4()),
            "device_name": "Drill Laptop",
        },
    )
    assert reg.status_code == 201
    h = {"Authorization": f"Bearer {reg.get_json()['access_token']}"}

    subj = c.post(
        "/api/v1/subjects",
        headers=h,
        json={"track_slug": "gate", "name": "Theory of Computation"},
    ).get_json()["subject"]
    c.post(
        f"/api/v1/subjects/{subj['id']}/topics",
        headers=h,
        json={"title": "DFA & NFA", "concept_status": "completed", "pyq_status": "completed"},
    )
    c.post(
        "/api/v1/tasks",
        headers=h,
        json={"title": "Solve Pumping Lemma PYQs", "track_slug": "gate", "priority": 3},
    )
    c.post(
        "/api/v1/sessions/manual",
        headers=h,
        json={"track_slug": "gate", "subject_id": subj["id"], "duration_minutes": 45},
    )
    c.post(
        "/api/v1/resources",
        headers=h,
        json={"title": "Sipser Notes", "resource_type": "note", "markdown_content": "Ch 1"},
    )

    # Create fresh target database inside PostgreSQL server
    admin_url = "postgresql://study_planner:study_planner_dev@localhost:5432/postgres"
    drill_db = "study_planner_restore_drill"
    with psycopg.connect(admin_url, autocommit=True, connect_timeout=5) as conn:
        with conn.cursor() as cur:
            cur.execute(f"DROP DATABASE IF EXISTS {drill_db}")
            cur.execute(f"CREATE DATABASE {drill_db} OWNER study_planner")

    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            env = os.environ.copy()
            docker_bin = r"C:\Users\Pari\AppData\Local\Programs\DockerDesktop\resources\bin"
            if os.path.isdir(docker_bin) and docker_bin not in env.get("PATH", ""):
                env["PATH"] = docker_bin + os.pathsep + env.get("PATH", "")

            passphrase = "DrillStrongPassphrase#2026"
            source_docker_url = "postgresql://study_planner:study_planner_dev@127.0.0.1:5432/study_planner_test"
            target_docker_url = f"postgresql://study_planner:study_planner_dev@127.0.0.1:5432/{drill_db}"

            bak = subprocess.run(
                [
                    sys.executable,
                    "scripts/backup_db.py",
                    "--database-url",
                    source_docker_url,
                    "--output-dir",
                    tmpdir,
                    "--passphrase",
                    passphrase,
                    "--docker-container",
                    "study_planner_postgres",
                ],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            assert bak.returncode == 0, bak.stderr
            enc_files = list(Path(tmpdir).glob("*.dump.enc"))
            assert len(enc_files) == 1

            # Restore encrypted dump into clean drill database (no Alembic schema pre-created)
            rst = subprocess.run(
                [
                    sys.executable,
                    "scripts/restore_db.py",
                    "--archive",
                    str(enc_files[0]),
                    "--database-url",
                    target_docker_url,
                    "--passphrase",
                    passphrase,
                    "--docker-container",
                    "study_planner_postgres",
                    "--yes-restore",
                    "--verify-rows",
                ],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            assert rst.returncode == 0, rst.stderr
            assert "users: 1" in rst.stdout
            assert "subjects: 1" in rst.stdout
            assert "topics: 1" in rst.stdout
            assert "tasks: 1" in rst.stdout
            assert "study_sessions: 1" in rst.stdout
            assert "resources: 1" in rst.stdout

        # Boot a Flask app pointed at the restored database and verify health + auth + restored data
        restored_app = create_app(
            "testing",
            config_overrides={
                "JWT_SECRET_KEY": "test-only-jwt-secret-key-at-least-32-bytes-long",
                "SQLALCHEMY_DATABASE_URI": f"postgresql+psycopg://study_planner:study_planner_dev@localhost:5432/{drill_db}",
            },
        )
        rc = restored_app.test_client()
        assert rc.get("/api/v1/health").status_code == 200
        r_login = rc.post(
            "/api/v1/auth/login",
            json={"identifier": "drill_owner", "password": "StrongPassword123!"},
        )
        assert r_login.status_code == 200
        r_h = {"Authorization": f"Bearer {r_login.get_json()['access_token']}"}
        restored_subjects = rc.get("/api/v1/subjects?track_slug=gate", headers=r_h).get_json()["subjects"]
        assert len(restored_subjects) == 1
        assert restored_subjects[0]["name"] == "Theory of Computation"
        with restored_app.app_context():
            db.session.remove()
            db.engine.dispose()
    finally:
        with psycopg.connect(admin_url, autocommit=True, connect_timeout=5) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = %s AND pid <> pg_backend_pid()",
                    (drill_db,),
                )
                cur.execute(f"DROP DATABASE IF EXISTS {drill_db}")

    with app.app_context():
        db.session.remove()
        db.drop_all()
