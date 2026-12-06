"""Automated and manual encrypted PostgreSQL backup tool with off-site S3 retention."""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.backup_crypto import compute_sha256, encrypt_file  # noqa: E402


def normalize_cli_pg_url(url: str) -> str:
    if url.startswith("postgresql+psycopg://"):
        return "postgresql://" + url[len("postgresql+psycopg://") :]
    if url.startswith("postgres://"):
        return "postgresql://" + url[len("postgres://") :]
    return url


def run_pg_dump(db_url: str, out_dump: Path, docker_container: str | None) -> None:
    """Execute pg_dump --format=custom --no-owner --no-acl."""
    cli_url = normalize_cli_pg_url(db_url)
    base_args = ["pg_dump", "--format=custom", "--no-owner", "--no-acl", cli_url]
    if docker_container:
        cmd = ["docker", "exec", "-i", docker_container] + base_args
        with out_dump.open("wb") as fh:
            proc = subprocess.run(cmd, stdout=fh, stderr=subprocess.PIPE, check=False)
        if proc.returncode != 0:
            raise RuntimeError(
                f"docker pg_dump failed ({proc.returncode}): {proc.stderr.decode('utf-8', 'replace')}"
            )
    else:
        cmd = base_args + ["-f", str(out_dump)]
        proc = subprocess.run(cmd, stderr=subprocess.PIPE, check=False)
        if proc.returncode != 0:
            raise RuntimeError(
                f"pg_dump failed ({proc.returncode}): {proc.stderr.decode('utf-8', 'replace')}"
            )


def select_keys_to_prune(keys: list[str]) -> list[str]:
    """Keep 7 daily + 4 weekly (Sunday) + 3 monthly (1st of month) backups."""
    stamp_re = re.compile(r"study_planner_(\d{8})_\d{6}Z\.dump\.enc$")
    dated: list[tuple[datetime, str]] = []
    for k in keys:
        m = stamp_re.search(k)
        if m:
            dt = datetime.strptime(m.group(1), "%Y%m%d").replace(tzinfo=timezone.utc)
            dated.append((dt, k))
    dated.sort(key=lambda item: item[0], reverse=True)

    keep: set[str] = set()
    daily_kept = 0
    weekly_kept = 0
    monthly_kept = 0
    seen_days: set[str] = set()
    seen_weeks: set[tuple[int, int]] = set()
    seen_months: set[tuple[int, int]] = set()

    for dt, key in dated:
        day_key = dt.strftime("%Y-%m-%d")
        week_key = dt.isocalendar()[:2]
        month_key = (dt.year, dt.month)
        kept = False
        if day_key not in seen_days and daily_kept < 7:
            seen_days.add(day_key)
            daily_kept += 1
            kept = True
        if dt.weekday() == 6 and week_key not in seen_weeks and weekly_kept < 4:
            seen_weeks.add(week_key)
            weekly_kept += 1
            kept = True
        if dt.day == 1 and month_key not in seen_months and monthly_kept < 3:
            seen_months.add(month_key)
            monthly_kept += 1
            kept = True
        if kept:
            keep.add(key)

    return [key for _, key in dated if key not in keep]


def upload_to_backup_s3(enc_path: Path, sha_path: Path, prefix: str = "backups") -> None:
    import boto3

    bucket = os.environ["BACKUP_S3_BUCKET_NAME"]
    client_kwargs = {
        "aws_access_key_id": os.environ["BACKUP_S3_ACCESS_KEY_ID"],
        "aws_secret_access_key": os.environ["BACKUP_S3_SECRET_ACCESS_KEY"],
        "region_name": os.getenv("BACKUP_S3_REGION", "auto"),
    }
    if endpoint := os.getenv("BACKUP_S3_ENDPOINT_URL"):
        client_kwargs["endpoint_url"] = endpoint

    client = boto3.client("s3", **client_kwargs)
    clean_prefix = prefix.strip("/")
    for local_file in (enc_path, sha_path):
        key = f"{clean_prefix}/{local_file.name}"
        client.upload_file(str(local_file), bucket, key)
        print(f"Uploaded s3://{bucket}/{key}")

    resp = client.list_objects_v2(Bucket=bucket, Prefix=f"{clean_prefix}/study_planner_")
    existing_enc = [
        obj["Key"]
        for obj in resp.get("Contents", [])
        if obj["Key"].endswith(".dump.enc")
    ]
    for old_enc in select_keys_to_prune(existing_enc):
        client.delete_object(Bucket=bucket, Key=old_enc)
        client.delete_object(Bucket=bucket, Key=old_enc + ".sha256")
        print(f"Pruned expired backup s3://{bucket}/{old_enc}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Create an encrypted PostgreSQL backup.")
    parser.add_argument("--database-url", default=os.getenv("DATABASE_URL"))
    parser.add_argument("--output-dir", default="instance/backups")
    parser.add_argument("--passphrase", default=os.getenv("BACKUP_PASSPHRASE"))
    parser.add_argument("--no-encrypt", action="store_true")
    parser.add_argument("--upload-s3", action="store_true")
    parser.add_argument("--docker-container", default=os.getenv("PG_DOCKER_CONTAINER"))
    args = parser.parse_args()

    if not args.database_url:
        raise SystemExit("ERROR: --database-url or DATABASE_URL is required.")
    if not args.no_encrypt and not args.passphrase:
        raise SystemExit("ERROR: BACKUP_PASSPHRASE or --passphrase is required unless --no-encrypt.")

    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%SZ")
    raw_dump = out_dir / f"study_planner_{stamp}.dump"

    run_pg_dump(args.database_url, raw_dump, args.docker_container)

    if args.no_encrypt:
        final_artifact = raw_dump
    else:
        final_artifact = out_dir / f"study_planner_{stamp}.dump.enc"
        encrypt_file(raw_dump, final_artifact, args.passphrase)
        raw_dump.unlink(missing_ok=True)

    digest = compute_sha256(final_artifact)
    sha_path = Path(str(final_artifact) + ".sha256")
    sha_path.write_text(f"{digest}  {final_artifact.name}\n", encoding="utf-8")
    print(f"Backup created: {final_artifact} ({final_artifact.stat().st_size} bytes)")
    print(f"SHA-256: {digest}")

    if args.upload_s3:
        upload_to_backup_s3(final_artifact, sha_path)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
