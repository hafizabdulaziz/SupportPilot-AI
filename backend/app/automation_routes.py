"""Authenticated, tenant-scoped FastAPI endpoints for workflow automation."""

import json
import logging
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.auth_routes import get_auth_context
from app.automation.audit import record_audit
from app.automation.engine import engine
from app.automation.errors import WorkflowError, WorkflowValidationError
from app.automation.registry import WorkflowDefinition
from app.automation.workflows import workflow_registry
from app.config import settings
from app.database import get_db
from app.limiter import limiter
from app.models import (
    AutomationAuditEvent,
    WorkflowApproval,
    WorkflowConfig,
    WorkflowExecution,
)
from app.schemas import (
    ApprovalDecisionRequest,
    AutomationAuditEventOut,
    WorkflowApprovalListResponse,
    WorkflowApprovalOut,
    WorkflowConfigUpdateRequest,
    WorkflowExecuteRequest,
    WorkflowExecutionDetailOut,
    WorkflowExecutionOut,
    WorkflowInputFieldOut,
    WorkflowListResponse,
    WorkflowOut,
    WorkflowValidateRequest,
    WorkflowValidateResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/automation", tags=["Automation"])

AUTOMATION_READ_ROLES = frozenset({"owner", "admin", "agent", "analyst"})
AUTOMATION_CONFIG_ROLES = frozenset({"owner", "admin"})


def _require_role(context: dict, allowed: frozenset[str], action: str) -> None:
    membership = context["membership"]
    if membership.role not in allowed:
        logger.warning(
            "automation.access.denied user_id=%s company_id=%s role=%s action=%s",
            context["user"].id,
            context["company"].id,
            membership.role,
            action,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions for this automation operation.",
        )


def _map_workflow_error(exc: WorkflowError, *, company_id: int) -> HTTPException:
    if exc.http_status >= 500:
        logger.error(
            "automation.request.failed company_id=%s error_code=%s status=%s",
            company_id,
            exc.error_code,
            exc.http_status,
        )
        detail = (
            "Internal server error."
            if exc.error_code == "workflow_execution_failed"
            else exc.safe_message
        )
    else:
        detail = exc.safe_message
    return HTTPException(status_code=exc.http_status, detail=detail)


def _workflow_out(
    definition: WorkflowDefinition, *, enabled: bool, updated_at=None
) -> WorkflowOut:
    schema = definition.input_model.model_json_schema()
    properties = schema.get("properties", {}) if isinstance(schema, dict) else {}
    required = set(schema.get("required", [])) if isinstance(schema, dict) else set()
    contract_fields = {}
    for name, prop in properties.items():
        if not isinstance(prop, dict):
            continue
        contract_fields[name] = {
            "type": prop.get("type", "string"),
            "required": name in required,
        }
    return WorkflowOut(
        id=definition.workflow_id,
        name=definition.name,
        description=definition.description,
        version=definition.version,
        category=definition.category,
        capabilities=list(definition.capabilities),
        side_effect=definition.side_effect,
        requires_approval=definition.requires_approval,
        default_enabled=definition.default_enabled,
        enabled=enabled,
        available=enabled,
        max_retries=definition.max_retries,
        timeout_seconds=float(definition.timeout_seconds),
        input_contract={
            "fields": contract_fields,
            "additional_properties": False,
        },
        input_fields=[
            WorkflowInputFieldOut(
                name=field.name,
                label=field.label,
                input_type=field.input_type,
                required=field.required,
                placeholder=field.placeholder,
                help_text=field.help_text,
            )
            for field in definition.input_fields
        ],
        updated_at=updated_at,
    )


def _execution_summary(raw: Optional[str]) -> dict:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _execution_out(row: WorkflowExecution) -> WorkflowExecutionOut:
    return WorkflowExecutionOut(
        execution_id=row.execution_id,
        correlation_id=row.correlation_id,
        workflow_id=row.workflow_id,
        workflow_version=row.workflow_version,
        status=row.status,
        trigger_source=row.trigger_source,
        side_effect=row.side_effect,
        requires_approval=bool(row.requires_approval),
        approval_id=row.approval_id,
        approved_by_user_id=row.approved_by_user_id,
        actions_performed=bool(row.actions_performed),
        attempt_count=int(row.attempt_count or 0),
        retry_count=int(row.retry_count or 0),
        max_retries=int(row.max_retries or 0),
        parent_execution_id=row.parent_execution_id,
        chain_depth=int(row.chain_depth or 0),
        result_summary=_execution_summary(row.result_summary),
        error_code=row.error_code,
        error_message=row.error_message,
        duration_ms=row.duration_ms,
        created_at=row.created_at,
        accepted_at=row.accepted_at,
        started_at=row.started_at,
        completed_at=row.completed_at,
    )


def _audit_out(event: AutomationAuditEvent) -> AutomationAuditEventOut:
    try:
        metadata = json.loads(event.metadata_json) if event.metadata_json else {}
    except (TypeError, ValueError):
        metadata = {}
    if not isinstance(metadata, dict):
        metadata = {}
    return AutomationAuditEventOut(
        user_id=event.user_id,
        action=event.action,
        status=event.status,
        metadata=metadata,
        created_at=event.created_at,
    )


def _approval_out(row: WorkflowApproval) -> WorkflowApprovalOut:
    return WorkflowApprovalOut(
        approval_id=row.approval_id,
        workflow_id=row.workflow_id,
        execution_id=row.execution_id,
        status=row.status,
        requested_by_user_id=int(row.requested_by_user_id),
        decided_by_user_id=row.decided_by_user_id,
        decision_reason=row.decision_reason,
        created_at=row.created_at,
        expires_at=row.expires_at,
        decided_at=row.decided_at,
    )


def _definition_or_404(workflow_id: str) -> WorkflowDefinition:
    definition = workflow_registry.maybe_get(workflow_id)
    if definition is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workflow not found.")
    return definition


@router.get("/workflows", response_model=WorkflowListResponse)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def list_workflows(
    request: Request,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _require_role(context, AUTOMATION_READ_ROLES, "list_workflows")
    company_id = int(context["company"].id)
    rows = {
        row.workflow_id: row
        for row in db.query(WorkflowConfig)
        .filter(WorkflowConfig.company_id == company_id)
        .all()
    }
    results: List[WorkflowOut] = []
    for definition in workflow_registry.list():
        row = rows.get(definition.workflow_id)
        enabled = bool(row.enabled) if row is not None else bool(definition.default_enabled)
        results.append(
            _workflow_out(
                definition,
                enabled=enabled,
                updated_at=row.updated_at if row is not None else None,
            )
        )
    return WorkflowListResponse(workflows=results)


@router.get("/workflows/{workflow_id}", response_model=WorkflowOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def get_workflow(
    request: Request,
    workflow_id: str,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _require_role(context, AUTOMATION_READ_ROLES, "get_workflow")
    definition = _definition_or_404(workflow_id)
    company_id = int(context["company"].id)
    row = (
        db.query(WorkflowConfig)
        .filter(
            WorkflowConfig.company_id == company_id,
            WorkflowConfig.workflow_id == workflow_id,
        )
        .first()
    )
    enabled = bool(row.enabled) if row is not None else bool(definition.default_enabled)
    return _workflow_out(
        definition, enabled=enabled, updated_at=row.updated_at if row is not None else None
    )


@router.put("/workflows/{workflow_id}/config", response_model=WorkflowOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def update_workflow_config(
    request: Request,
    workflow_id: str,
    payload: WorkflowConfigUpdateRequest,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _require_role(context, AUTOMATION_CONFIG_ROLES, "configure_workflow")
    definition = _definition_or_404(workflow_id)
    company_id = int(context["company"].id)
    user_id = int(context["user"].id)
    row = (
        db.query(WorkflowConfig)
        .filter(
            WorkflowConfig.company_id == company_id,
            WorkflowConfig.workflow_id == workflow_id,
        )
        .first()
    )
    if row is None:
        row = WorkflowConfig(
            company_id=company_id,
            workflow_id=workflow_id,
            enabled=payload.enabled,
            updated_by_user_id=user_id,
        )
        db.add(row)
    else:
        row.enabled = payload.enabled
        row.updated_by_user_id = user_id
    try:
        db.flush()
        record_audit(
            db,
            company_id=company_id,
            user_id=user_id,
            resource_type="workflow",
            resource_id=workflow_id,
            action="workflow.config_updated",
            status="enabled" if payload.enabled else "disabled",
            metadata={"enabled": payload.enabled},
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
        "workflow.config.updated company_id=%s workflow_id=%s enabled=%s user_id=%s",
        company_id,
        workflow_id,
        payload.enabled,
        user_id,
    )
    return _workflow_out(definition, enabled=row.enabled, updated_at=row.updated_at)


@router.post("/workflows/{workflow_id}/validate", response_model=WorkflowValidateResponse)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def validate_workflow(
    request: Request,
    workflow_id: str,
    payload: WorkflowValidateRequest,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _require_role(context, AUTOMATION_READ_ROLES, "validate_workflow")
    definition = _definition_or_404(workflow_id)
    company_id = int(context["company"].id)
    enabled = engine.effective_enabled(db, company_id, definition)
    from app.automation.registry import safe_validation_errors

    errors = safe_validation_errors(definition, payload.input)
    if not errors:
        try:
            engine.preflight(db, company_id, definition)
        except WorkflowError as exc:
            errors.append(exc.safe_message)
    return WorkflowValidateResponse(
        valid=not errors,
        errors=errors,
        enabled=enabled,
        requires_approval=bool(definition.requires_approval),
    )


@router.post(
    "/workflows/{workflow_id}/execute",
    response_model=WorkflowExecutionOut,
    status_code=status.HTTP_201_CREATED,
)
@limiter.limit(f"{settings.rate_limit_per_minute}/minute")
def execute_workflow(
    request: Request,
    workflow_id: str,
    payload: WorkflowExecuteRequest,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    company = context["company"]
    user = context["user"]
    membership = context["membership"]
    session = context.get("session")
    if payload.company_id is not None and payload.company_id != company.id:
        logger.warning(
            "automation.execute.company_mismatch user_id=%s session_company=%s requested_company=%s",
            user.id,
            company.id,
            payload.company_id,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Company context mismatch.",
        )
    try:
        execution = engine.execute_request(
            db,
            company_id=int(company.id),
            user_id=int(user.id),
            user_role=membership.role,
            workflow_id=workflow_id,
            payload=payload.input,
            trigger_source="api",
            session_id=getattr(session, "sid", None),
        )
    except WorkflowError as exc:
        raise _map_workflow_error(exc, company_id=int(company.id))
    except Exception as exc:
        db.rollback()
        logger.error(
            "automation.execute.unexpected_error company_id=%s workflow_id=%s error_type=%s",
            company.id,
            workflow_id,
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error.",
        )
    return _execution_out(execution)


@router.get("/executions", response_model=List[WorkflowExecutionOut])
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def list_executions(
    request: Request,
    limit: int = Query(20, ge=1, le=100),
    status_filter: Optional[str] = Query(None, alias="status", max_length=32),
    workflow_id: Optional[str] = Query(None, max_length=64),
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _require_role(context, AUTOMATION_READ_ROLES, "list_executions")
    company_id = int(context["company"].id)
    query = db.query(WorkflowExecution).filter(WorkflowExecution.company_id == company_id)
    if status_filter:
        query = query.filter(WorkflowExecution.status == status_filter)
    if workflow_id:
        query = query.filter(WorkflowExecution.workflow_id == workflow_id)
    rows = query.order_by(WorkflowExecution.id.desc()).limit(limit).all()
    return [_execution_out(row) for row in rows]


@router.get("/executions/{execution_id}", response_model=WorkflowExecutionDetailOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def get_execution(
    request: Request,
    execution_id: str,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _require_role(context, AUTOMATION_READ_ROLES, "get_execution")
    company_id = int(context["company"].id)
    row = (
        db.query(WorkflowExecution)
        .filter(
            WorkflowExecution.execution_id == execution_id,
            WorkflowExecution.company_id == company_id,
        )
        .first()
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Execution not found.",
        )
    base = _execution_out(row)
    audit_rows = engine.execution_audit(
        db,
        company_id=company_id,
        execution_id=row.execution_id,
        approval_id=row.approval_id,
    )
    return WorkflowExecutionDetailOut(
        **base.model_dump(),
        audit=[_audit_out(item) for item in audit_rows],
    )


@router.post("/executions/{execution_id}/retry", response_model=WorkflowExecutionOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def retry_execution(
    request: Request,
    execution_id: str,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    company_id = int(context["company"].id)
    try:
        execution = engine.retry_execution(
            db,
            company_id=company_id,
            user_id=int(context["user"].id),
            user_role=context["membership"].role,
            execution_id=execution_id,
        )
    except WorkflowError as exc:
        raise _map_workflow_error(exc, company_id=company_id)
    except Exception as exc:
        db.rollback()
        logger.error(
            "automation.retry.unexpected_error company_id=%s execution_id=%s error_type=%s",
            company_id,
            execution_id,
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error.",
        )
    return _execution_out(execution)


@router.get("/approvals", response_model=WorkflowApprovalListResponse)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def list_approvals(
    request: Request,
    approval_status: Optional[str] = Query(None, alias="status", max_length=32),
    limit: int = Query(50, ge=1, le=100),
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _require_role(context, AUTOMATION_READ_ROLES, "list_approvals")
    company_id = int(context["company"].id)
    query = db.query(WorkflowApproval).filter(
        WorkflowApproval.company_id == company_id
    )
    if approval_status:
        query = query.filter(WorkflowApproval.status == approval_status)
    rows = query.order_by(WorkflowApproval.id.desc()).limit(limit).all()
    return WorkflowApprovalListResponse(
        approvals=[_approval_out(row) for row in rows]
    )


def _decide_approval_route(
    *,
    request: Request,
    approval_id: str,
    approve: bool,
    payload: Optional[ApprovalDecisionRequest],
    context: dict,
    db: Session,
) -> WorkflowExecutionOut:
    company_id = int(context["company"].id)
    try:
        execution = engine.decide_approval(
            db,
            company_id=company_id,
            actor_user_id=int(context["user"].id),
            actor_role=context["membership"].role,
            approval_id=approval_id,
            approve=approve,
            reason=payload.reason if payload is not None else None,
        )
    except WorkflowError as exc:
        raise _map_workflow_error(exc, company_id=company_id)
    except Exception as exc:
        db.rollback()
        logger.error(
            "automation.approval.unexpected_error company_id=%s approval_id=%s error_type=%s",
            company_id,
            approval_id,
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error.",
        )
    return _execution_out(execution)


@router.post("/approvals/{approval_id}/approve", response_model=WorkflowExecutionOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def approve_approval(
    request: Request,
    approval_id: str,
    payload: Optional[ApprovalDecisionRequest] = None,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    return _decide_approval_route(
        request=request,
        approval_id=approval_id,
        approve=True,
        payload=payload,
        context=context,
        db=db,
    )


@router.post("/approvals/{approval_id}/reject", response_model=WorkflowExecutionOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def reject_approval(
    request: Request,
    approval_id: str,
    payload: Optional[ApprovalDecisionRequest] = None,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    return _decide_approval_route(
        request=request,
        approval_id=approval_id,
        approve=False,
        payload=payload,
        context=context,
        db=db,
    )
