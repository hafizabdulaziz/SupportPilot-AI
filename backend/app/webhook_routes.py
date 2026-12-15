"""Authenticated webhook subscription management and secure inbound receiver."""

import hashlib
import hmac
import json
import logging
import re
import secrets as py_secrets
import time
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth_routes import get_auth_context
from app.automation.audit import record_audit
from app.config import settings
from app.database import get_db
from app.integrations.credentials import decrypt_text, encrypt_text, validate_secret
from app.integrations.errors import (
    IntegrationConfigurationError,
    IntegrationCredentialError,
)
from app.limiter import limiter
from app.models import WebhookDelivery, WebhookEndpoint
from app.schemas import (
    WebhookAckResponse,
    WebhookEndpointCreateRequest,
    WebhookEndpointListResponse,
    WebhookEndpointOut,
    WebhookEndpointUpdateRequest,
)

logger = logging.getLogger(__name__)

manage_router = APIRouter(prefix="/api/webhooks/endpoints", tags=["Webhooks"])
inbound_router = APIRouter(prefix="/api/webhooks", tags=["Webhooks"])

WEBHOOK_MANAGE_ROLES = frozenset({"owner", "admin"})

_EVENT_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")
_EVENT_TYPE_RE = re.compile(r"^[a-z][a-z0-9_.-]{1,63}$")
_SIGNATURE_RE = re.compile(r"^sha256=([0-9a-f]{64})$")
_TIMESTAMP_RE = re.compile(r"^[0-9]{1,12}$")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _require_manage(context: dict, action: str) -> None:
    membership = context["membership"]
    if membership.role not in WEBHOOK_MANAGE_ROLES:
        logger.warning(
            "webhook.manage.denied user_id=%s company_id=%s role=%s action=%s",
            context["user"].id,
            context["company"].id,
            membership.role,
            action,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions for webhook management.",
        )


def _endpoint_out(row: WebhookEndpoint) -> WebhookEndpointOut:
    return WebhookEndpointOut(
        endpoint_id=row.endpoint_id,
        name=row.name,
        is_active=bool(row.is_active),
        secret_version=int(row.secret_version or 1),
        secret_configured=bool(row.is_active and row.encrypted_secret),
        inbound_path=f"/api/webhooks/inbound/{row.endpoint_id}",
        created_at=row.created_at,
        updated_at=row.updated_at,
        revoked_at=row.revoked_at,
    )


def _encrypt_signing_secret(secret: str) -> str:
    validated = validate_secret(secret, max_length=256)
    return encrypt_text(validated)


@manage_router.get("", response_model=WebhookEndpointListResponse)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def list_webhook_endpoints(
    request: Request,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _require_manage(context, "list")
    company_id = int(context["company"].id)
    rows = (
        db.query(WebhookEndpoint)
        .filter(WebhookEndpoint.company_id == company_id)
        .order_by(WebhookEndpoint.id.desc())
        .limit(100)
        .all()
    )
    return WebhookEndpointListResponse(endpoints=[_endpoint_out(row) for row in rows])


@manage_router.post(
    "", response_model=WebhookEndpointOut, status_code=status.HTTP_201_CREATED
)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def create_webhook_endpoint(
    request: Request,
    payload: WebhookEndpointCreateRequest,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _require_manage(context, "create")
    company_id = int(context["company"].id)
    user_id = int(context["user"].id)
    try:
        encrypted = _encrypt_signing_secret(payload.signing_secret)
    except IntegrationCredentialError as exc:
        raise HTTPException(status_code=exc.http_status, detail=exc.safe_message)
    except IntegrationConfigurationError as exc:
        raise HTTPException(status_code=exc.http_status, detail=exc.safe_message)
    endpoint_id = py_secrets.token_urlsafe(24)
    row = WebhookEndpoint(
        endpoint_id=endpoint_id,
        company_id=company_id,
        name=payload.name.strip()[:120],
        encrypted_secret=encrypted,
        secret_version=1,
        is_active=True,
        created_by_user_id=user_id,
    )
    try:
        db.add(row)
        db.flush()
        record_audit(
            db,
            company_id=company_id,
            user_id=user_id,
            resource_type="webhook",
            resource_id=endpoint_id,
            action="webhook.endpoint_created",
            status="active",
            metadata={"secret_version": 1},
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
        "webhook.endpoint.created company_id=%s endpoint_db_id=%s", company_id, row.id
    )
    return _endpoint_out(row)


@manage_router.put("/{endpoint_id}", response_model=WebhookEndpointOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def update_webhook_endpoint(
    request: Request,
    endpoint_id: str,
    payload: WebhookEndpointUpdateRequest,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _require_manage(context, "update")
    company_id = int(context["company"].id)
    user_id = int(context["user"].id)
    row = (
        db.query(WebhookEndpoint)
        .filter(
            WebhookEndpoint.endpoint_id == endpoint_id,
            WebhookEndpoint.company_id == company_id,
        )
        .first()
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Webhook endpoint not found.")

    if payload.name is not None:
        row.name = payload.name.strip()[:120]
    if payload.signing_secret is not None:
        try:
            row.encrypted_secret = _encrypt_signing_secret(payload.signing_secret)
        except IntegrationCredentialError as exc:
            raise HTTPException(status_code=exc.http_status, detail=exc.safe_message)
        except IntegrationConfigurationError as exc:
            raise HTTPException(status_code=exc.http_status, detail=exc.safe_message)
        row.secret_version = int(row.secret_version or 0) + 1
    if payload.is_active is False:
        row.is_active = False
        row.encrypted_secret = None
        row.revoked_at = _utcnow()
    elif payload.is_active is True:
        if not row.encrypted_secret:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="A signing secret is required to activate this endpoint.",
            )
        row.is_active = True
        row.revoked_at = None
    try:
        record_audit(
            db,
            company_id=company_id,
            user_id=user_id,
            resource_type="webhook",
            resource_id=row.endpoint_id,
            action="webhook.endpoint_updated",
            status="active" if row.is_active else "revoked",
            metadata={"secret_version": int(row.secret_version or 1)},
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
        "webhook.endpoint.updated company_id=%s endpoint_db_id=%s active=%s",
        company_id,
        row.id,
        row.is_active,
    )
    return _endpoint_out(row)


@manage_router.delete("/{endpoint_id}", response_model=WebhookEndpointOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def deactivate_webhook_endpoint(
    request: Request,
    endpoint_id: str,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _require_manage(context, "deactivate")
    company_id = int(context["company"].id)
    user_id = int(context["user"].id)
    row = (
        db.query(WebhookEndpoint)
        .filter(
            WebhookEndpoint.endpoint_id == endpoint_id,
            WebhookEndpoint.company_id == company_id,
        )
        .first()
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Webhook endpoint not found.")
    row.is_active = False
    row.encrypted_secret = None
    row.revoked_at = _utcnow()
    try:
        record_audit(
            db,
            company_id=company_id,
            user_id=user_id,
            resource_type="webhook",
            resource_id=row.endpoint_id,
            action="webhook.endpoint_deactivated",
            status="revoked",
            metadata={},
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
        "webhook.endpoint.deactivated company_id=%s endpoint_db_id=%s",
        company_id,
        row.id,
    )
    return _endpoint_out(row)


def _signature_matches(
    secret: str, timestamp: str, event_id: str, body: bytes, provided: str
) -> bool:
    # Sign timestamp, event identifier and body so an attacker who captures a
    # valid delivery cannot strip/replace the event id to bypass idempotency.
    signed = (
        timestamp.encode("ascii")
        + b"."
        + event_id.encode("utf-8")
        + b"."
        + body
    )
    expected = "sha256=" + hmac.new(
        secret.encode("utf-8"), signed, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, provided)


async def _read_limited_body(request: Request, max_bytes: int) -> bytes:
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            if int(content_length) > max_bytes:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail="Webhook payload is too large.",
                )
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid webhook request.",
            )
    chunks = bytearray()
    async for chunk in request.stream():
        if not chunk:
            continue
        chunks.extend(chunk)
        if len(chunks) > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail="Webhook payload is too large.",
            )
    return bytes(chunks)


@inbound_router.post(
    "/inbound/{endpoint_id}", response_model=WebhookAckResponse
)
@limiter.limit(f"{settings.rate_limit_per_minute}/minute")
async def receive_inbound_webhook(
    request: Request,
    endpoint_id: str,
    db: Session = Depends(get_db),
):
    max_bytes = max(1024, min(int(settings.webhook_max_body_bytes or 65536), 1024 * 1024))
    tolerance = max(
        30, min(int(settings.webhook_timestamp_tolerance_seconds or 300), 3600)
    )

    row = (
        db.query(WebhookEndpoint)
        .filter(
            WebhookEndpoint.endpoint_id == endpoint_id,
            WebhookEndpoint.is_active.is_(True),
        )
        .first()
    )
    if row is None or not row.encrypted_secret:
        logger.info("webhook.inbound.rejected reason=endpoint_unavailable")
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Webhook endpoint not found.",
        )

    timestamp_header = request.headers.get("x-supportpilot-timestamp", "").strip()
    signature_header = request.headers.get("x-supportpilot-signature", "").strip()
    event_id = request.headers.get("x-supportpilot-event-id", "").strip()
    if (
        not timestamp_header
        or not _TIMESTAMP_RE.match(timestamp_header)
        or not _SIGNATURE_RE.match(signature_header)
        or not _EVENT_ID_RE.match(event_id)
    ):
        logger.info(
            "webhook.inbound.rejected company_id=%s endpoint_db_id=%s reason=invalid_headers",
            row.company_id,
            row.id,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired webhook signature.",
        )

    now_ts = int(time.time())
    try:
        if abs(now_ts - int(timestamp_header)) > tolerance:
            raise ValueError("timestamp out of range")
    except ValueError:
        logger.info(
            "webhook.inbound.rejected company_id=%s endpoint_db_id=%s reason=stale_timestamp",
            row.company_id,
            row.id,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired webhook signature.",
        )

    body = await _read_limited_body(request, max_bytes)
    if not body:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Webhook payload is required.",
        )
    try:
        secret = decrypt_text(row.encrypted_secret)
    except IntegrationConfigurationError:
        logger.error(
            "webhook.inbound.rejected company_id=%s endpoint_db_id=%s reason=secret_unavailable",
            row.company_id,
            row.id,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Webhook service temporarily unavailable.",
        )
    if not _signature_matches(secret, timestamp_header, event_id, body, signature_header):
        logger.info(
            "webhook.inbound.rejected company_id=%s endpoint_db_id=%s reason=bad_signature",
            row.company_id,
            row.id,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired webhook signature.",
        )

    try:
        payload = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Webhook payload must be valid JSON.",
        )
    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Webhook payload must be a JSON object.",
        )
    event_type = payload.get("event_type")
    if not isinstance(event_type, str) or not _EVENT_TYPE_RE.match(event_type):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Webhook event_type is invalid.",
        )
    if "company_id" in payload:
        claimed = payload.get("company_id")
        if (
            isinstance(claimed, bool)
            or not isinstance(claimed, int)
            or claimed != int(row.company_id)
        ):
            logger.info(
                "webhook.inbound.rejected company_id=%s endpoint_db_id=%s reason=company_mismatch",
                row.company_id,
                row.id,
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Company context mismatch.",
            )

    payload_sha = hashlib.sha256(body).hexdigest()
    existing = (
        db.query(WebhookDelivery)
        .filter(
            WebhookDelivery.endpoint_id == row.endpoint_id,
            WebhookDelivery.event_id == event_id,
        )
        .first()
    )
    if existing is not None:
        if existing.payload_sha256 == payload_sha:
            logger.info(
                "webhook.inbound.duplicate company_id=%s endpoint_db_id=%s",
                row.company_id,
                row.id,
            )
            return WebhookAckResponse(accepted=True, event_id=event_id, duplicate=True)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Event identifier was already used.",
        )

    now = _utcnow()
    delivery = WebhookDelivery(
        endpoint_id=row.endpoint_id,
        company_id=row.company_id,
        event_id=event_id,
        event_type=event_type,
        payload_sha256=payload_sha,
        status="accepted",
        received_at=now,
        processed_at=now,
    )
    try:
        db.add(delivery)
        record_audit(
            db,
            company_id=row.company_id,
            user_id=None,
            resource_type="webhook",
            resource_id=row.endpoint_id,
            action="webhook.event_received",
            status="accepted",
            metadata={"event_type": event_type},
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = (
            db.query(WebhookDelivery)
            .filter(
                WebhookDelivery.endpoint_id == row.endpoint_id,
                WebhookDelivery.event_id == event_id,
            )
            .first()
        )
        if existing is not None and existing.payload_sha256 == payload_sha:
            return WebhookAckResponse(accepted=True, event_id=event_id, duplicate=True)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Event identifier was already used.",
        )
    except Exception:
        db.rollback()
        logger.error(
            "webhook.inbound.persist_failed company_id=%s endpoint_db_id=%s",
            row.company_id,
            row.id,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error.",
        )
    logger.info(
        "webhook.inbound.accepted company_id=%s endpoint_db_id=%s event_type=%s",
        row.company_id,
        row.id,
        event_type,
    )
    return WebhookAckResponse(accepted=True, event_id=event_id, duplicate=False)
