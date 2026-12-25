"""Customer avatar validation and persistent storage abstraction.

Avatars are stored as binary columns on the customer account row, never on the
container filesystem. In production the row lives in the external PostgreSQL
database, so uploads survive container restarts and redeploys. A different
object-storage backend can implement the same ``store``/``load``/``remove``
interface later without changing the routes.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional, Protocol, Tuple

from fastapi import UploadFile

MAX_AVATAR_BYTES = 1024 * 1024  # 1 MiB
ALLOWED_AVATAR_TYPES = frozenset({"image/png", "image/jpeg", "image/webp"})


class CustomerAvatarError(Exception):
    """Safe, user-facing avatar validation failure."""

    def __init__(self, detail: str, status_code: int = 400) -> None:
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code


def detect_image_type(data: bytes) -> Optional[str]:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def read_validated_avatar(file: UploadFile) -> Tuple[bytes, str]:
    """Validates MIME declaration, size and magic bytes before storing."""
    declared = (file.content_type or "").strip().lower()
    if declared == "image/jpg":
        declared = "image/jpeg"
    if declared not in ALLOWED_AVATAR_TYPES:
        raise CustomerAvatarError("Avatar must be a PNG, JPEG or WebP image.")
    data = file.file.read(MAX_AVATAR_BYTES + 1)
    if len(data) > MAX_AVATAR_BYTES:
        raise CustomerAvatarError(
            "Avatar must be 1 MiB or smaller.", status_code=413
        )
    if not data:
        raise CustomerAvatarError("Avatar file is empty.")
    detected = detect_image_type(data)
    if detected is None or detected != declared:
        raise CustomerAvatarError(
            "Avatar content does not match a supported image type."
        )
    return data, detected


class AvatarStorage(Protocol):
    def store(self, account, data: bytes, content_type: str) -> None: ...

    def load(self, account) -> Optional[Tuple[bytes, str]]: ...

    def remove(self, account) -> None: ...


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class DatabaseAvatarStorage:
    """Persists avatar bytes on the account row in the primary database."""

    def store(self, account, data: bytes, content_type: str) -> None:
        account.avatar_data = data
        account.avatar_content_type = content_type
        account.avatar_updated_at = _utcnow()

    def load(self, account) -> Optional[Tuple[bytes, str]]:
        if not account.avatar_data or not account.avatar_content_type:
            return None
        return account.avatar_data, account.avatar_content_type

    def remove(self, account) -> None:
        account.avatar_data = None
        account.avatar_content_type = None
        account.avatar_updated_at = _utcnow()


avatar_storage: AvatarStorage = DatabaseAvatarStorage()
