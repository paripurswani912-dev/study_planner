"""Pluggable file/object storage abstraction for Resource Library (LocalDev <-> S3-compatible)."""

from __future__ import annotations

import hashlib
import os
import uuid
from dataclasses import dataclass
from pathlib import Path

from flask import current_app
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

ALLOWED_EXTENSIONS = {"pdf", "png", "jpg", "jpeg", "md", "txt"}
ALLOWED_MIME_PREFIXES = (
    "application/pdf",
    "image/png",
    "image/jpeg",
    "text/plain",
    "text/markdown",
)
MAX_FILE_BYTES = 15 * 1024 * 1024


@dataclass
class StoredObject:
    storage_key: str
    original_filename: str
    mime_type: str
    file_size_bytes: int
    checksum_sha256: str


def _validate_upload(file_obj: FileStorage) -> tuple[str, str, bytes]:
    filename = secure_filename(file_obj.filename or "")
    if not filename or "." not in filename:
        raise ValueError("Uploaded file must have a valid filename and extension.")
    ext = filename.rsplit(".", 1)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError(
            f"Unsupported file type '.{ext}'. Allowed: {sorted(ALLOWED_EXTENSIONS)}."
        )
    mime_type = (file_obj.mimetype or "application/octet-stream").lower()
    if mime_type != "application/octet-stream" and not any(
        mime_type.startswith(p) for p in ALLOWED_MIME_PREFIXES
    ):
        raise ValueError(f"Unsupported MIME type '{mime_type}'.")

    raw = file_obj.read()
    if not raw:
        raise ValueError("Uploaded file is empty.")
    if len(raw) > MAX_FILE_BYTES:
        raise ValueError("File exceeds maximum allowed size of 15 MB.")
    return filename, mime_type, raw


class LocalDevStorage:
    """Development & testing file store isolated outside application source code."""

    def __init__(self, root_dir: str):
        self.root = Path(root_dir).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def put_object(self, user_id: uuid.UUID, file_obj: FileStorage) -> StoredObject:
        filename, mime_type, raw = _validate_upload(file_obj)
        checksum = hashlib.sha256(raw).hexdigest()
        key = f"{user_id}/{uuid.uuid4()}_{filename}"
        dest = (self.root / key).resolve()
        if not str(dest).startswith(str(self.root)):
            raise ValueError("Invalid storage key path.")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(raw)
        return StoredObject(
            storage_key=key,
            original_filename=filename,
            mime_type=mime_type,
            file_size_bytes=len(raw),
            checksum_sha256=checksum,
        )

    def read_object(self, storage_key: str) -> bytes:
        target = (self.root / storage_key).resolve()
        if not str(target).startswith(str(self.root)) or not target.is_file():
            raise FileNotFoundError("Stored resource object not found.")
        return target.read_bytes()

    def delete_object(self, storage_key: str) -> None:
        target = (self.root / storage_key).resolve()
        if str(target).startswith(str(self.root)) and target.is_file():
            target.unlink()


class S3Storage:
    """Persistent S3-compatible object storage backend (Backblaze B2 / Cloudflare R2 / S3)."""

    def __init__(
        self,
        *,
        bucket_name: str,
        access_key_id: str,
        secret_access_key: str,
        endpoint_url: str | None = None,
        region_name: str = "auto",
        key_prefix: str = "resources",
    ):
        import boto3

        self.bucket_name = bucket_name
        self.key_prefix = key_prefix.strip("/")
        client_kwargs = {
            "aws_access_key_id": access_key_id,
            "aws_secret_access_key": secret_access_key,
            "region_name": region_name or "auto",
        }
        if endpoint_url:
            client_kwargs["endpoint_url"] = endpoint_url
        self.client = boto3.client("s3", **client_kwargs)

    def put_object(self, user_id: uuid.UUID, file_obj: FileStorage) -> StoredObject:
        filename, mime_type, raw = _validate_upload(file_obj)
        checksum = hashlib.sha256(raw).hexdigest()
        prefix = f"{self.key_prefix}/" if self.key_prefix else ""
        key = f"{prefix}{user_id}/{uuid.uuid4()}_{filename}"
        self.client.put_object(
            Bucket=self.bucket_name,
            Key=key,
            Body=raw,
            ContentType=mime_type,
            Metadata={"sha256": checksum},
        )
        return StoredObject(
            storage_key=key,
            original_filename=filename,
            mime_type=mime_type,
            file_size_bytes=len(raw),
            checksum_sha256=checksum,
        )

    def read_object(self, storage_key: str) -> bytes:
        from botocore.exceptions import ClientError

        try:
            resp = self.client.get_object(Bucket=self.bucket_name, Key=storage_key)
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code")
            if code in ("NoSuchKey", "404"):
                raise FileNotFoundError("Stored resource object not found in S3.") from exc
            raise
        return resp["Body"].read()

    def delete_object(self, storage_key: str) -> None:
        self.client.delete_object(Bucket=self.bucket_name, Key=storage_key)


def get_storage_backend() -> LocalDevStorage | S3Storage:
    """Resolve configured persistent storage backend."""
    backend = (current_app.config.get("STORAGE_BACKEND") or "local").strip().lower()
    if backend == "s3":
        return S3Storage(
            bucket_name=current_app.config["S3_BUCKET_NAME"],
            access_key_id=current_app.config["S3_ACCESS_KEY_ID"],
            secret_access_key=current_app.config["S3_SECRET_ACCESS_KEY"],
            endpoint_url=current_app.config.get("S3_ENDPOINT_URL"),
            region_name=current_app.config.get("S3_REGION") or "auto",
            key_prefix=current_app.config.get("S3_KEY_PREFIX") or "resources",
        )
    root = current_app.config.get("UPLOAD_LOCAL_DIR") or os.path.join(
        current_app.instance_path, "local_uploads"
    )
    return LocalDevStorage(root)
