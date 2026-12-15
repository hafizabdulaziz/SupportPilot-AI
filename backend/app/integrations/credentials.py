"""Fail-closed encryption and validation for stored integration secrets.

No plaintext fallback exists: if ``INTEGRATION_ENCRYPTION_KEY`` is missing or
is not a valid Fernet key, encryption/decryption raises a safe configuration
error. Secret values are never logged or returned by API serializers.
"""

from __future__ import annotations

import re
from typing import Optional

from cryptography.fernet import Fernet, InvalidToken

from app.config import settings
from app.integrations.errors import (
    IntegrationConfigurationError,
    IntegrationCredentialError,
)

_MIN_SECRET_LENGTH = 16
_MAX_SECRET_LENGTH = 2048
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


def _fernet() -> Fernet:
    raw_key = (settings.integration_encryption_key or "").strip()
    if not raw_key:
        raise IntegrationConfigurationError(
            "Integration credential storage is not configured.",
            error_code="integration_encryption_not_configured",
        )
    try:
        key = raw_key.encode("ascii")
        # Fernet validates the key length/encoding when constructed.
        return Fernet(key)
    except (ValueError, TypeError, UnicodeEncodeError) as exc:
        raise IntegrationConfigurationError(
            "Integration credential storage is misconfigured.",
            error_code="integration_encryption_invalid",
        ) from exc


def validate_secret(secret: str, *, max_length: int = _MAX_SECRET_LENGTH) -> str:
    if not isinstance(secret, str):
        raise IntegrationCredentialError("Credential must be text.")
    if len(secret) < _MIN_SECRET_LENGTH or len(secret) > max_length:
        raise IntegrationCredentialError(
            "Credential does not meet length requirements.",
            error_code="credential_length_invalid",
        )
    if secret != secret.strip():
        raise IntegrationCredentialError(
            "Credential must not contain leading or trailing whitespace.",
            error_code="credential_format_invalid",
        )
    if _CONTROL_RE.search(secret):
        raise IntegrationCredentialError(
            "Credential contains unsupported control characters.",
            error_code="credential_format_invalid",
        )
    return secret


def encrypt_text(value: str) -> str:
    cipher = _fernet()
    try:
        token = cipher.encrypt(value.encode("utf-8"))
    except Exception as exc:  # defensive: never expose internal details
        raise IntegrationConfigurationError(
            "Integration credential storage failed.",
            error_code="integration_encryption_failed",
        ) from exc
    return token.decode("ascii")


def decrypt_text(token: Optional[str]) -> str:
    if not token:
        raise IntegrationCredentialError(
            "Credential is not configured.",
            error_code="credential_not_configured",
        )
    cipher = _fernet()
    try:
        return cipher.decrypt(token.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError, TypeError, UnicodeEncodeError, UnicodeDecodeError) as exc:
        raise IntegrationConfigurationError(
            "Stored credential could not be decrypted.",
            error_code="credential_decryption_failed",
        ) from exc


def encrypt_secret(secret: str) -> str:
    return encrypt_text(validate_secret(secret))


def decrypt_secret(token: Optional[str]) -> str:
    return validate_secret(decrypt_text(token))
