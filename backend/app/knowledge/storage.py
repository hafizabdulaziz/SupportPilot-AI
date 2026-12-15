"""Secure local storage for uploaded knowledge documents.

Stored files use opaque server-generated keys under a configurable directory.
The original filename is never part of a filesystem path. Every read/write
resolves and checks the path boundary to prevent traversal even if a stored
key were corrupted.
"""

from __future__ import annotations

import logging
import os
import re
import uuid
from pathlib import Path

from app.config import settings
from app.knowledge.errors import KnowledgeStorageError

logger = logging.getLogger(__name__)

_KEY_RE = re.compile(r"^(\d+)/([a-f0-9]{32})$")


def _base_dir() -> Path:
    try:
        base = Path(settings.knowledge_storage_dir).expanduser().resolve()
        base.mkdir(parents=True, exist_ok=True)
        return base
    except OSError as exc:
        raise KnowledgeStorageError("Document storage is unavailable.") from exc


def _path_for_key(storage_key: str) -> Path:
    match = _KEY_RE.match(storage_key or "")
    if not match:
        raise KnowledgeStorageError("Document storage key is invalid.")
    base = _base_dir()
    path = (base / match.group(1) / match.group(2)).resolve()
    try:
        path.relative_to(base)
    except ValueError as exc:
        raise KnowledgeStorageError("Document storage path is invalid.") from exc
    return path


def save_document_bytes(company_id: int, data: bytes) -> str:
    try:
        base = _base_dir()
        company_dir = (base / str(int(company_id))).resolve()
        company_dir.relative_to(base)
        company_dir.mkdir(parents=True, exist_ok=True)
        storage_key = f"{int(company_id)}/{uuid.uuid4().hex}"
        path = _path_for_key(storage_key)
        with open(path, "xb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        return storage_key
    except KnowledgeStorageError:
        raise
    except (OSError, ValueError) as exc:
        logger.error("knowledge.storage.write_failed company_id=%s", company_id)
        raise KnowledgeStorageError("Could not store the uploaded document.") from exc


def read_document_bytes(company_id: int, storage_key: str) -> bytes:
    path = _path_for_key(storage_key)
    expected_prefix = f"{int(company_id)}/"
    if not storage_key.startswith(expected_prefix):
        raise KnowledgeStorageError("Document storage key is invalid.")
    try:
        return path.read_bytes()
    except FileNotFoundError as exc:
        raise KnowledgeStorageError("Stored document file is unavailable.") from exc
    except OSError as exc:
        raise KnowledgeStorageError("Stored document file is unavailable.") from exc


def delete_document_bytes(company_id: int, storage_key: str) -> None:
    try:
        path = _path_for_key(storage_key)
        if not storage_key.startswith(f"{int(company_id)}/"):
            raise KnowledgeStorageError("Document storage key is invalid.")
        try:
            path.unlink()
        except FileNotFoundError:
            return
    except KnowledgeStorageError:
        raise
    except OSError as exc:
        logger.warning(
            "knowledge.storage.delete_failed company_id=%s error_type=%s",
            company_id,
            type(exc).__name__,
        )
        raise KnowledgeStorageError("Could not remove stored document.") from exc
