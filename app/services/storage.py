"""Pluggable file/object storage abstraction for Resource Library (local dev -> Phase 6 S3)."""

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


def get_storage_backend() -> LocalDevStorage:
    """Resolve configured storage backend (S3 hook added in Phase 6 cloud deployment)."""
    backend = (current_app.config.get("STORAGE_BACKEND") or "local").strip().lower()
    if backend == "s3":
        raise RuntimeError(
            "S3 storage backend activates in Phase 6 once bucket credentials are configured."
        )
    root = current_app.config.get("UPLOAD_LOCAL_DIR") or os.path.join(
        current_app.instance_path, "local_uploads"
    )
    return LocalDevStorage(root)
