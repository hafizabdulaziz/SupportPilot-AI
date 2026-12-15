"""Company-scoped integration configuration and credential helpers."""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, Optional, Tuple

from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.integrations.credentials import decrypt_text
from app.integrations.errors import (
    IntegrationConfigurationError,
    IntegrationNotFoundError,
    IntegrationValidationError,
)
from app.integrations.providers import BaseIntegrationProvider, IntegrationContext
from app.models import IntegrationConfig, IntegrationCredential

logger = logging.getLogger(__name__)


def safe_config_dict(row: Optional[IntegrationConfig]) -> Dict[str, Any]:
    if row is None or not row.config_json:
        return {}
    try:
        parsed = json.loads(row.config_json)
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def get_config_row(
    db: Session, company_id: int, integration_id: str
) -> Optional[IntegrationConfig]:
    return (
        db.query(IntegrationConfig)
        .filter(
            IntegrationConfig.company_id == company_id,
            IntegrationConfig.integration_id == integration_id,
        )
        .first()
    )


def get_credential_row(
    db: Session, company_id: int, integration_id: str
) -> Optional[IntegrationCredential]:
    return (
        db.query(IntegrationCredential)
        .filter(
            IntegrationCredential.company_id == company_id,
            IntegrationCredential.integration_id == integration_id,
        )
        .first()
    )


def has_active_credential(row: Optional[IntegrationCredential]) -> bool:
    return bool(
        row is not None
        and row.status == "active"
        and bool(row.encrypted_value)
    )


def integration_status(
    provider: BaseIntegrationProvider,
    config_row: Optional[IntegrationConfig],
    credential_row: Optional[IntegrationCredential],
) -> Tuple[str, bool, bool]:
    """Returns ``(status, enabled, configured)`` without external calls."""

    enabled = bool(config_row.enabled) if config_row is not None else provider.default_enabled
    if not enabled:
        return "disabled", False, False

    raw = safe_config_dict(config_row)
    try:
        validated = provider.validate_config(raw)
        configured = provider.config_ready(validated)
    except IntegrationValidationError:
        configured = False

    if provider.integration_id == "n8n_support":
        configured = bool(getattr(provider, "server_configured", lambda: False)())
    if provider.requires_credential and not has_active_credential(credential_row):
        configured = False
    if not configured:
        return "needs_configuration", True, False

    if config_row is not None and config_row.last_test_status == "failed":
        return "error", True, True
    if config_row is not None and config_row.last_test_status == "connected":
        return "connected", True, True
    return "configured", True, True


def public_config(provider: BaseIntegrationProvider, raw: Dict[str, Any]) -> Dict[str, Any]:
    """Returns only schema-declared, non-secret configuration values."""

    try:
        validated = provider.validate_config(raw)
    except IntegrationValidationError:
        # Keep a safe subset if a stored row is invalid so the UI can correct it.
        allowed = {field.name for field in provider.config_fields}
        return {
            key: value
            for key, value in raw.items()
            if key in allowed and isinstance(value, (str, int, float, bool))
        }
    dumped = validated.model_dump()
    return {
        key: value
        for key, value in dumped.items()
        if key in {field.name for field in provider.config_fields}
    }


def load_runtime_context(
    db: Session,
    provider: BaseIntegrationProvider,
    *,
    company_id: int,
    user_id: int,
    request_id: str,
) -> IntegrationContext:
    """Loads enabled, validated config and decrypted credential for an adapter.

    Fails closed on disabled integration, invalid configuration, missing
    credential, missing encryption key or decryption failure.
    """

    row = get_config_row(db, company_id, provider.integration_id)
    if row is None:
        raise IntegrationConfigurationError(
            "Integration is not configured for this company.",
            error_code="integration_not_enabled",
            http_status=409,
        )
    if not row.enabled:
        raise IntegrationConfigurationError(
            "Integration is disabled for this company.",
            error_code="integration_disabled",
            http_status=409,
        )
    raw = safe_config_dict(row)
    try:
        validated = provider.validate_config(raw)
    except IntegrationValidationError as exc:
        raise IntegrationConfigurationError(
            "Integration configuration is incomplete.",
            error_code="integration_config_invalid",
            http_status=409,
        ) from exc

    secret: Optional[str] = None
    if provider.requires_credential:
        credential = get_credential_row(db, company_id, provider.integration_id)
        if not has_active_credential(credential):
            raise IntegrationConfigurationError(
                "Integration credential is not configured.",
                error_code="credential_not_configured",
                http_status=409,
            )
        secret = decrypt_text(credential.encrypted_value if credential else None)
    return IntegrationContext(
        company_id=company_id,
        user_id=user_id,
        request_id=request_id,
        config=validated,
        secret=secret,
    )


def require_provider(provider: Optional[BaseIntegrationProvider]) -> BaseIntegrationProvider:
    if provider is None:
        raise IntegrationNotFoundError("Integration not found.")
    return provider
