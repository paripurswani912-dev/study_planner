"""Client-side authenticated encryption (AES-256-GCM + PBKDF2) and SHA-256 helpers for DB backups."""

from __future__ import annotations

import hashlib
import os
import struct
from pathlib import Path

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

MAGIC = b"SPENC1"
SALT_LEN = 16
NONCE_LEN = 12
CHUNK_SIZE = 4 * 1024 * 1024
PBKDF2_ITERATIONS = 600_000


def _derive_key(passphrase: str, salt: bytes) -> bytes:
    if not passphrase or len(passphrase) < 12:
        raise ValueError("Backup passphrase must be at least 12 characters.")
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=PBKDF2_ITERATIONS,
    )
    return kdf.derive(passphrase.encode("utf-8"))


def compute_sha256(file_path: Path) -> str:
    """Compute hex SHA-256 checksum of a file without loading it all into RAM."""
    h = hashlib.sha256()
    with file_path.open("rb") as fh:
        while chunk := fh.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def encrypt_file(src_path: Path, dest_path: Path, passphrase: str) -> None:
    """Encrypt src_path to dest_path using chunked AES-256-GCM."""
    salt = os.urandom(SALT_LEN)
    key = _derive_key(passphrase, salt)
    aes = AESGCM(key)

    file_size = src_path.stat().st_size
    with src_path.open("rb") as fin, dest_path.open("wb") as fout:
        fout.write(MAGIC)
        fout.write(salt)
        chunk_idx = 0
        bytes_read = 0
        while True:
            plain = fin.read(CHUNK_SIZE)
            if not plain and chunk_idx > 0:
                break
            bytes_read += len(plain)
            is_final = 1 if bytes_read >= file_size else 0
            nonce = os.urandom(NONCE_LEN)
            aad = struct.pack(">QB", chunk_idx, is_final)
            ct = aes.encrypt(nonce, plain, aad)
            fout.write(struct.pack(">IB", len(ct), is_final))
            fout.write(nonce)
            fout.write(ct)
            chunk_idx += 1
            if is_final:
                break


def decrypt_file(src_path: Path, dest_path: Path, passphrase: str) -> None:
    """Authenticate and decrypt src_path written by encrypt_file."""
    with src_path.open("rb") as fin:
        header = fin.read(len(MAGIC))
        if header != MAGIC:
            raise ValueError("Invalid encrypted backup header (expected SPENC1).")
        salt = fin.read(SALT_LEN)
        if len(salt) != SALT_LEN:
            raise ValueError("Corrupted backup salt header.")
        key = _derive_key(passphrase, salt)
        aes = AESGCM(key)

        chunk_idx = 0
        saw_final = False
        with dest_path.open("wb") as fout:
            while True:
                meta = fin.read(5)
                if not meta:
                    break
                if len(meta) != 5:
                    raise ValueError("Truncated encrypted chunk header.")
                ct_len, is_final = struct.unpack(">IB", meta)
                nonce = fin.read(NONCE_LEN)
                ct = fin.read(ct_len)
                if len(nonce) != NONCE_LEN or len(ct) != ct_len:
                    raise ValueError("Truncated encrypted chunk payload.")
                aad = struct.pack(">QB", chunk_idx, is_final)
                plain = aes.decrypt(nonce, ct, aad)
                fout.write(plain)
                chunk_idx += 1
                if is_final:
                    saw_final = True
                    break

        if not saw_final:
            raise ValueError("Encrypted backup ended unexpectedly without final marker.")
