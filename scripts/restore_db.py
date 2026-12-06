"""Verify SHA-256, decrypt, restore a PostgreSQL backup, and validate table row counts."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import psycopg

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.backup_crypto import compute_sha256, decrypt_file  # noqa: E402
from scripts.backup_db import normalize_cli_pg_url  # noqa: E402

VERIFIED_TABLES = (
    "users",
    "user_sessions",
    "study_tracks",
    "subjects",
    "topics",
    "assessments",
    "gate_rotation_settings",
    "study_patterns",
    "tasks",
    "daily_plans",
    "schedule_blocks",
    "study_sessions",
    "revision_logs",
    "resources",
)


def run_pg_restore(dump_path: Path, db_url: str, docker_container: str | None) -> None:
    """Restore custom-format pg_dump archive cleanly into target database."""
    cli_url = normalize_cli_pg_url(db_url)
    base_args = [
        "pg_restore",
        "--clean",
        "--if-exists",
        "--no-owner",
        "--no-acl",
        "-d",
        cli_url,
    ]
    if docker_container:
        cmd = ["docker", "exec", "-i", docker_container] + base_args
        with dump_path.open("rb") as fh:
            proc = subprocess.run(cmd, stdin=fh, stderr=subprocess.PIPE, check=False)
    else:
        cmd = base_args + [str(dump_path)]
        proc = subprocess.run(cmd, stderr=subprocess.PIPE, check=False)

    if proc.returncode != 0:
        raise RuntimeError(
            f"pg_restore failed ({proc.returncode}): {proc.stderr.decode('utf-8', 'replace')}"
        )


def fetch_table_row_counts(db_url: str) -> dict[str, int]:
    """Query row counts across all Study Planner domain tables."""
    cli_url = normalize_cli_pg_url(db_url)
    counts: dict[str, int] = {}
    with psycopg.connect(cli_url, connect_timeout=5) as conn:
        with conn.cursor() as cur:
            for tbl in VERIFIED_TABLES:
                cur.execute(f"SELECT COUNT(*) FROM {tbl}")
                counts[tbl] = int(cur.fetchone()[0])
    return counts


def main() -> int:
    parser = argparse.ArgumentParser(description="Decrypt, verify & restore Study Planner DB.")
    parser.add_argument("--archive", required=True, help="Path to .dump or .dump.enc")
    parser.add_argument("--database-url", default=os.getenv("TARGET_DATABASE_URL"))
    parser.add_argument("--passphrase", default=os.getenv("BACKUP_PASSPHRASE"))
    parser.add_argument("--sha256-file", default=None)
    parser.add_argument("--docker-container", default=os.getenv("PG_DOCKER_CONTAINER"))
    parser.add_argument(
        "--yes-restore",
        action="store_true",
        help="Required confirmation flag to overwrite objects in target database.",
    )
    parser.add_argument(
        "--verify-rows",
        action="store_true",
        help="Print row counts across all domain tables after restore.",
    )
    args = parser.parse_args()

    if not args.yes_restore:
        raise SystemExit("Refusing to restore without --yes-restore confirmation flag.")
    if not args.database_url:
        raise SystemExit("ERROR: --database-url or TARGET_DATABASE_URL is required.")

    archive_path = Path(args.archive)
    if not archive_path.is_file():
        raise SystemExit(f"Archive not found: {archive_path}")

    sha_file = (
        Path(args.sha256_file)
        if args.sha256_file
        else Path(str(archive_path) + ".sha256")
    )
    if sha_file.is_file():
        expected = sha_file.read_text(encoding="utf-8").strip().split()[0]
        actual = compute_sha256(archive_path)
        if expected != actual:
            raise SystemExit(f"SHA-256 mismatch! expected={expected} actual={actual}")
        print(f"SHA-256 verified: {actual}")

    if archive_path.name.endswith(".enc"):
        if not args.passphrase:
            raise SystemExit("ERROR: --passphrase or BACKUP_PASSPHRASE required for .enc archive.")
        with tempfile.TemporaryDirectory() as tmpdir:
            decrypted = Path(tmpdir) / "restored.dump"
            decrypt_file(archive_path, decrypted, args.passphrase)
            run_pg_restore(decrypted, args.database_url, args.docker_container)
    else:
        run_pg_restore(archive_path, args.database_url, args.docker_container)

    print("Database restore completed cleanly.")
    if args.verify_rows:
        counts = fetch_table_row_counts(args.database_url)
        for tbl, cnt in counts.items():
            print(f"  {tbl}: {cnt}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
