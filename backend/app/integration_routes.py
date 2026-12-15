"""Authenticated, tenant-scoped FastAPI endpoints for integrations."""

import json
import logging
import time
import uuid
from datetime import datetime, timezone
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.auth_routes import get_auth_context
from app.automation.audit import record_audit
from app.config import settings
from app.database import get_db
from app.integrations.credentials import encrypt_secret, validate_secret
from app.integrations.errors import (
    IntegrationConfigurationError,
    IntegrationCredentialError,
    IntegrationError,
    IntegrationNotFoundError,
    IntegrationValidationError,
)
from app.integrations.providers import (
    BaseIntegrationProvider,
    IntegrationConfigField,
    get_provider,
    list_providers,
)
from app.integrations.service import (
    get_config_row,
    get_credential_row,
    has_active_credential,
    integration_status,
    load_runtime_context,
    public_config,
    safe_config_dict,
)
from app.limiter import limiter
from app.models import IntegrationConfig, IntegrationCredential
from app.schemas import (
    IntegrationConfigFieldOut,
    IntegrationConfigUpdateRequest,
    IntegrationCredentialUpdateRequest,
    IntegrationListResponse,
    IntegrationOut,
    IntegrationTestResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/integrations", tags=["Integrations"])

INTEGRATION_READ_ROLES = frozenset({"owner", "admin", "agent", "analyst"})
INTEGRATION_CONFIG_ROLES = frozenset({"owner", "admin"})


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _require_role(context: dict, allowed: frozenset[str], action: str) -> None:
    membership = context["membership"]
    if membership.role not in allowed:
        logger.warning(
            "integration.access.denied user_id=%s company_id=%s role=%s action=%s",
            context["user"].id,
            context["company"].id,
            membership.role,
            action,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions for this integration operation.",
        )


def _field_out(field: IntegrationConfigField) -> IntegrationConfigFieldOut:
    return IntegrationConfigFieldOut(
        name=field.name,
        label=field.label,
        input_type=field.input_type,
        required=field.required,
        placeholder=field.placeholder,
        help_text=field.help_text,
    )


def _integration_out(
    db: Session,
    *,
    company_id: int,
    provider: BaseIntegrationProvider,
    config_row: IntegrationConfig | None = None,
    credential_row: IntegrationCredential | None = None,
) -> IntegrationOut:
    row = config_row if config_row is not None else get_config_row(db, company_id, provider.integration_id)
    cred = credential_row if credential_row is not None else get_credential_row(db, company_id, provider.integration_id)
    raw_config = safe_config_dict(row)
    status_value, enabled, configured = integration_status(provider, row, cred)
    credential_configured = has_active_credential(cred)
    return IntegrationOut(
        id=provider.integration_id,
        name=provider.name,
        description=provider.description,
        version=provider.version,
        capabilities=list(provider.capabilities),
        status=status_value,
        enabled=enabled,
        configured=configured,
        credential_required=provider.requires_credential,
        credential_configured=credential_configured,
        credential_version=int(cred.credential_version) if cred is not None and credential_configured else None,
        config=public_config(provider, raw_config),
        config_fields=[_field_out(field) for field in provider.config_fields],
        last_test_status=row.last_test_status if row is not None else None,
        last_test_error_code=row.last_test_error_code if row is not None else None,
        last_test_duration_ms=row.last_test_duration_ms if row is not None else None,
        last_tested_at=row.last_tested_at if row is not None else None,
        updated_at=row.updated_at if row is not None else None,
    )


def _provider_or_404(integration_id: str) -> BaseIntegrationProvider:
    try:
        return get_provider(integration_id)
    except IntegrationNotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Integration not found.")


@router.get("", response_model=IntegrationListResponse)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def list_integrations(
    request: Request,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _require_role(context, INTEGRATION_READ_ROLES, "list")
    company_id = int(context["company"].id)
    return IntegrationListResponse(
        integrations=[
            _integration_out(db, company_id=company_id, provider=provider)
            for provider in list_providers()
        ]
    )


@router.get("/{integration_id}", response_model=IntegrationOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def get_integration(
    request: Request,
    integration_id: str,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _require_role(context, INTEGRATION_READ_ROLES, "get")
    provider = _provider_or_404(integration_id)
    return _integration_out(
        db, company_id=int(context["company"].id), provider=provider
    )


@router.put("/{integration_id}/config", response_model=IntegrationOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def update_integration_config(
    request: Request,
    integration_id: str,
    payload: IntegrationConfigUpdateRequest,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _require_role(context, INTEGRATION_CONFIG_ROLES, "configure")
    provider = _provider_or_404(integration_id)
    company_id = int(context["company"].id)
    user_id = int(context["user"].id)

    try:
        validated = provider.validate_config(payload.config)
    except IntegrationValidationError as exc:
        logger.info(
            "integration.config.invalid company_id=%s integration_id=%s error_code=%s",
            company_id,
            integration_id,
            exc.error_code,
        )
        raise HTTPException(status_code=exc.http_status, detail=exc.safe_message)

    row = get_config_row(db, company_id, integration_id)
    if row is None:
        row = IntegrationConfig(
            company_id=company_id,
            integration_id=integration_id,
            enabled=False,
            config_json="{}",
        )
        db.add(row)
    row.enabled = bool(payload.enabled)
    row.config_json = json.dumps(
        validated.model_dump(), separators=(",", ":"), sort_keys=True
    )
    row.last_test_status = None
    row.last_test_error_code = None
    row.last_test_duration_ms = None
    row.last_tested_at = None
    row.updated_by_user_id = user_id
    try:
        db.flush()
        record_audit(
            db,
            company_id=company_id,
            user_id=user_id,
            resource_type="integration",
            resource_id=integration_id,
            action="integration.config_updated",
            status="enabled" if payload.enabled else "disabled",
            metadata={
                "enabled": bool(payload.enabled),
                "config_keys": sorted(validated.model_dump().keys()),
            },
        )
        db.commit()
        db.refresh(row)
    except Exception:
        db.rollback()
        logger.error(
            "integration.config.update_failed company_id=%s integration_id=%s",
            company_id,
            integration_id,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error.",
        )

    logger.info(
        "integration.config.updated company_id=%s integration_id=%s enabled=%s user_id=%s",
        company_id,
        integration_id,
        payload.enabled,
        user_id,
    )
    return _integration_out(
        db, company_id=company_id, provider=provider, config_row=row
    )


@router.put("/{integration_id}/credential", response_model=IntegrationOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def rotate_integration_credential(
    request: Request,
    integration_id: str,
    payload: IntegrationCredentialUpdateRequest,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _require_role(context, INTEGRATION_CONFIG_ROLES, "credential")
    provider = _provider_or_404(integration_id)
    if not provider.requires_credential:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This integration does not use a stored credential.",
        )
    company_id = int(context["company"].id)
    user_id = int(context["user"].id)
    try:
        secret = validate_secret(payload.secret)
        encrypted = encrypt_secret(secret)
    except IntegrationCredentialError as exc:
        raise HTTPException(status_code=exc.http_status, detail=exc.safe_message)
    except IntegrationConfigurationError as exc:
        logger.error(
            "integration.credential.configuration_error company_id=%s integration_id=%s error_code=%s",
            company_id,
            integration_id,
            exc.error_code,
        )
        raise HTTPException(status_code=exc.http_status, detail=exc.safe_message)

    row = get_credential_row(db, company_id, integration_id)
    action = "integration.credential_set"
    if row is None:
        row = IntegrationCredential(
            company_id=company_id,
            integration_id=integration_id,
            credential_version=0,
        )
        db.add(row)
    elif has_active_credential(row):
        action = "integration.credential_rotated"
    row.credential_version = int(row.credential_version or 0) + 1
    row.encryption_key_version = 1
    row.encrypted_value = encrypted
    row.status = "active"
    row.revoked_at = None
    row.updated_by_user_id = user_id
    config_row = get_config_row(db, company_id, integration_id)
    if config_row is not None:
        config_row.last_test_status = None
        config_row.last_test_error_code = None
        config_row.last_tested_at = None
        config_row.updated_by_user_id = user_id
    try:
        db.flush()
        record_audit(
            db,
            company_id=company_id,
            user_id=user_id,
            resource_type="integration",
            resource_id=integration_id,
            action=action,
            status="active",
            metadata={"credential_version": row.credential_version},
        )
        db.commit()
        db.refresh(row)
    except Exception:
        db.rollback()
        logger.error(
            "integration.credential.update_failed company_id=%s integration_id=%s",
            company_id,
            integration_id,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error.",
        )
    logger.info(
        "integration.credential.updated company_id=%s integration_id=%s version=%s action=%s",
        company_id,
        integration_id,
        row.credential_version,
        action,
    )
    return _integration_out(
        db, company_id=company_id, provider=provider, config_row=config_row, credential_row=row
    )


@router.delete("/{integration_id}/credential", response_model=IntegrationOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def revoke_integration_credential(
    request: Request,
    integration_id: str,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _require_role(context, INTEGRATION_CONFIG_ROLES, "credential_revoke")
    provider = _provider_or_404(integration_id)
    if not provider.requires_credential:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This integration does not use a stored credential.",
        )
    company_id = int(context["company"].id)
    user_id = int(context["user"].id)
    row = get_credential_row(db, company_id, integration_id)
    if row is not None:
        row.encrypted_value = None
        row.status = "revoked"
        row.revoked_at = _utcnow()
        row.updated_by_user_id = user_id
    config_row = get_config_row(db, company_id, integration_id)
    if config_row is not None:
        config_row.last_test_status = None
        config_row.last_test_error_code = None
        config_row.last_tested_at = None
        config_row.updated_by_user_id = user_id
    try:
        record_audit(
            db,
            company_id=company_id,
            user_id=user_id,
            resource_type="integration",
            resource_id=integration_id,
            action="integration.credential_revoked",
            status="revoked",
            metadata={},
        )
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error.",
        )
    logger.info(
        "integration.credential.revoked company_id=%s integration_id=%s",
        company_id,
        integration_id,
    )
    return _integration_out(
        db, company_id=company_id, provider=provider, config_row=config_row, credential_row=row
    )


@router.post("/{integration_id}/test", response_model=IntegrationTestResponse)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def test_integration(
    request: Request,
    integration_id: str,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _require_role(context, INTEGRATION_CONFIG_ROLES, "test")
    provider = _provider_or_404(integration_id)
    company_id = int(context["company"].id)
    user_id = int(context["user"].id)
    row = get_config_row(db, company_id, integration_id)
    if row is None or not row.enabled:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Enable and configure the integration before testing connectivity.",
        )

    started = time.monotonic()
    connected = False
    error_code = None
    message = "Connection test failed."
    try:
        runtime_context = load_runtime_context(
            db,
            provider,
            company_id=company_id,
            user_id=user_id,
            request_id=uuid.uuid4().hex,
        )
        outcome = provider.test_connection(runtime_context)
        connected = bool(outcome.connected)
        error_code = outcome.error_code
        message = outcome.message
    except IntegrationError as exc:
        error_code = exc.error_code
        message = exc.safe_message
    except Exception as exc:
        logger.warning(
            "integration.test.unexpected_error company_id=%s integration_id=%s error_type=%s",
            company_id,
            integration_id,
            type(exc).__name__,
        )
        error_code = "integration_test_failed"
        message = "Connection test failed."
    duration_ms = int((time.monotonic() - started) * 1000)

    row.last_test_status = "connected" if connected else "failed"
    row.last_test_error_code = None if connected else (error_code or "integration_test_failed")[:64]
    row.last_test_duration_ms = duration_ms
    row.last_tested_at = _utcnow()
    row.updated_by_user_id = user_id
    try:
        record_audit(
            db,
            company_id=company_id,
            user_id=user_id,
            resource_type="integration",
            resource_id=integration_id,
            action="integration.tested",
            status="connected" if connected else "failed",
            metadata={"error_code": row.last_test_error_code, "duration_ms": duration_ms},
        )
        db.commit()
        db.refresh(row)
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error.",
        )
    logger.info(
        "integration.tested company_id=%s integration_id=%s connected=%s error_code=%s duration_ms=%s",
        company_id,
        integration_id,
        connected,
        row.last_test_error_code,
        duration_ms,
    )
    return IntegrationTestResponse(
        connected=connected,
        status="connected" if connected else "failed",
        error_code=row.last_test_error_code,
        duration_ms=duration_ms,
        message=message,
    )


@router.post("/{integration_id}/disconnect", response_model=IntegrationOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def disconnect_integration(
    request: Request,
    integration_id: str,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _require_role(context, INTEGRATION_CONFIG_ROLES, "disconnect")
    provider = _provider_or_404(integration_id)
    company_id = int(context["company"].id)
    user_id = int(context["user"].id)
    config_row = get_config_row(db, company_id, integration_id)
    if config_row is None:
        config_row = IntegrationConfig(
            company_id=company_id,
            integration_id=integration_id,
            enabled=False,
            config_json="{}",
        )
        db.add(config_row)
    config_row.enabled = False
    config_row.last_test_status = None
    config_row.last_test_error_code = None
    config_row.last_test_duration_ms = None
    config_row.last_tested_at = None
    config_row.updated_by_user_id = user_id
    credential_row = get_credential_row(db, company_id, integration_id)
    if credential_row is not None:
        credential_row.encrypted_value = None
        credential_row.status = "revoked"
        credential_row.revoked_at = _utcnow()
        credential_row.updated_by_user_id = user_id
    try:
        record_audit(
            db,
            company_id=company_id,
            user_id=user_id,
            resource_type="integration",
            resource_id=integration_id,
            action="integration.disconnected",
            status="disabled",
            metadata={"credential_revoked": credential_row is not None},
        )
        db.commit()
        db.refresh(config_row)
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error.",
        )
    logger.info(
        "integration.disconnected company_id=%s integration_id=%s",
        company_id,
        integration_id,
    )
    return _integration_out(
        db,
        company_id=company_id,
        provider=provider,
        config_row=config_row,
        credential_row=credential_row,
    )
