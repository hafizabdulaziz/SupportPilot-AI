"""Tenant-scoped operational dashboard, analytics and unified activity APIs.

Every aggregate query filters by the company id from the verified access token
membership. There is no endpoint that accepts a browser-supplied company id.
Queries are bounded (windowed date ranges, SQL aggregates, capped history scans)
and never return secrets or raw workflow/agent payloads.
"""

import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.auth_routes import get_auth_context
from app.config import settings
from app.database import get_db
from app.integrations.providers import list_providers
from app.integrations.service import (
    get_config_row,
    get_credential_row,
    has_active_credential,
    integration_status,
)
from app.limiter import limiter
from app.models import (
    AgentExecution,
    AutomationAuditEvent,
    CompanyAuditEvent,
    CompanyMembership,
    KnowledgeBase,
    KnowledgeChunk,
    KnowledgeDocument,
    KnowledgeRetrievalLog,
    User,
    WebhookDelivery,
    WebhookEndpoint,
    WorkflowApproval,
    WorkflowExecution,
)
from app.schemas import (
    ActivityEventOut,
    ActivityListResponse,
    AnalyticsPointOut,
    DashboardAgentMetrics,
    DashboardAnalyticsOut,
    DashboardIntegrationHealthOut,
    DashboardKnowledgeMetrics,
    DashboardSummaryOut,
    DashboardTeamMetrics,
    DashboardUnavailableMetricOut,
    DashboardWebhookMetrics,
    DashboardWorkflowMetrics,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/dashboard", tags=["Dashboard"])

DASHBOARD_READ_ROLES = frozenset({"owner", "admin", "agent", "analyst"})
SENSITIVE_ACTIVITY_ROLES = frozenset({"owner", "admin"})
SENSITIVE_ACTIVITY_TYPES = frozenset({"company", "membership"})
ACTIVITY_TYPES = frozenset(
    {
        "all",
        "company",
        "membership",
        "agent",
        "knowledge",
        "automation",
        "integration",
        "webhook",
        "approval",
    }
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _since(days: int) -> datetime:
    return _utcnow() - timedelta(days=max(1, min(int(days), 365)))


def _window_start(days: int) -> datetime:
    """UTC midnight of the first day shown in a windowed analytics series.

    The series renders exactly ``days`` calendar days ending today, so the
    query lower bound must match the first rendered day. Using a rolling
    ``now - days`` bound would count records from the hidden partial day and
    silently drop them from every displayed row.
    """
    bounded = max(1, min(int(days), 365))
    first_day = _utcnow().date() - timedelta(days=bounded - 1)
    return datetime(first_day.year, first_day.month, first_day.day)


def _count(
    db: Session,
    model,
    company_id: int,
    *conditions,
    since: Optional[datetime] = None,
    time_column=None,
) -> int:
    query = db.query(func.count(model.id)).filter(model.company_id == company_id)
    if since is not None:
        query = query.filter(
            (time_column if time_column is not None else model.created_at) >= since
        )
    for condition in conditions:
        query = query.filter(condition)
    return int(query.scalar() or 0)


def _metadata(raw: Optional[str]) -> Dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _safe_meta(meta: Dict[str, Any], key: str, max_len: int = 60) -> Optional[str]:
    value = meta.get(key)
    if isinstance(value, (str, int, float, bool)) and not isinstance(value, bool):
        return str(value)[:max_len]
    if isinstance(value, bool):
        return "true" if value else "false"
    return None


# ---------------------------------------------------------------------------
# Unified activity (shared by dashboard summary and activity endpoint)
# ---------------------------------------------------------------------------


def _collect_activity(
    db: Session,
    *,
    company_id: int,
    role: str,
    limit: int,
    offset: int,
    days: int,
    type_filter: str,
) -> Tuple[List[ActivityEventOut], bool]:
    since = _since(days)
    # Bounded per source but large enough to honor the maximum allowed offset.
    per_source = min(offset + limit + 1, 1001)
    events: List[ActivityEventOut] = []
    include_sensitive = role in SENSITIVE_ACTIVITY_ROLES

    if type_filter in ("all", "company", "membership") and include_sensitive:
        rows = (
            db.query(CompanyAuditEvent)
            .filter(
                CompanyAuditEvent.company_id == company_id,
                CompanyAuditEvent.created_at >= since,
            )
            .order_by(CompanyAuditEvent.created_at.desc(), CompanyAuditEvent.id.desc())
            .limit(per_source)
            .all()
        )
        for row in rows:
            meta = _metadata(row.metadata_json)
            event_type = (
                row.resource_type
                if row.resource_type in ("company", "membership", "invitation")
                else "company"
            )
            if type_filter != "all" and event_type != type_filter:
                continue
            summary = row.action
            if event_type == "membership":
                if meta.get("new_role"):
                    summary = (
                        f"{row.action}: {meta.get('previous_role', '?')} -> "
                        f"{meta.get('new_role')}"
                    )
                elif meta.get("role"):
                    summary = f"{row.action} ({meta.get('role')})"
            events.append(
                ActivityEventOut(
                    id=f"company:{row.id}",
                    source="company",
                    type=event_type,
                    action=row.action,
                    status=row.status,
                    resource_type=row.resource_type,
                    resource_id=row.resource_id,
                    actor_user_id=row.actor_user_id,
                    summary=summary,
                    created_at=row.created_at,
                )
            )

    if type_filter in ("all", "automation", "integration", "webhook", "approval"):
        rows = (
            db.query(AutomationAuditEvent)
            .filter(
                AutomationAuditEvent.company_id == company_id,
                AutomationAuditEvent.created_at >= since,
            )
            .order_by(AutomationAuditEvent.created_at.desc(), AutomationAuditEvent.id.desc())
            .limit(per_source)
            .all()
        )
        for row in rows:
            meta = _metadata(row.metadata_json)
            event_type = {
                "integration": "integration",
                "webhook": "webhook",
                "approval": "approval",
            }.get(row.resource_type, "automation")
            if type_filter != "all" and event_type != type_filter:
                continue
            summary = row.action
            workflow_id = _safe_meta(meta, "workflow_id")
            if workflow_id:
                summary = f"{summary} ({workflow_id})"
            error_code = _safe_meta(meta, "error_code")
            if error_code:
                summary = f"{summary} - {error_code}"
            events.append(
                ActivityEventOut(
                    id=f"automation:{row.id}",
                    source="automation",
                    type=event_type,
                    action=row.action,
                    status=row.status,
                    resource_type=row.resource_type,
                    resource_id=row.resource_id,
                    actor_user_id=row.user_id,
                    summary=summary,
                    created_at=row.created_at,
                )
            )

    if type_filter in ("all", "agent"):
        rows = (
            db.query(AgentExecution)
            .filter(
                AgentExecution.company_id == company_id,
                AgentExecution.created_at >= since,
            )
            .order_by(AgentExecution.created_at.desc(), AgentExecution.id.desc())
            .limit(per_source)
            .all()
        )
        for row in rows:
            agent_label = row.agent_id or "auto routing"
            events.append(
                ActivityEventOut(
                    id=f"agent:{row.id}",
                    source="agent",
                    type="agent",
                    action="agent.execution",
                    status=row.status,
                    resource_type="agent_execution",
                    resource_id=row.execution_id,
                    actor_user_id=row.user_id,
                    summary=f"Agent execution {row.status} ({agent_label})",
                    created_at=row.created_at,
                )
            )

    if type_filter in ("all", "knowledge"):
        rows = (
            db.query(KnowledgeDocument)
            .filter(
                KnowledgeDocument.company_id == company_id,
                KnowledgeDocument.created_at >= since,
            )
            .order_by(KnowledgeDocument.created_at.desc(), KnowledgeDocument.id.desc())
            .limit(per_source)
            .all()
        )
        for row in rows:
            events.append(
                ActivityEventOut(
                    id=f"knowledge:{row.id}",
                    source="knowledge",
                    type="knowledge",
                    action="knowledge.document",
                    status=row.status,
                    resource_type="knowledge_document",
                    resource_id=str(row.id),
                    actor_user_id=row.uploaded_by_user_id,
                    summary=f"Knowledge document {row.status} ({row.filename})",
                    created_at=row.created_at,
                )
            )

    events.sort(key=lambda event: (event.created_at, event.id), reverse=True)
    page = events[offset : offset + limit]
    has_more = len(events) > offset + limit

    actor_ids = {event.actor_user_id for event in page if event.actor_user_id}
    if actor_ids:
        emails = {
            user_id: email
            for user_id, email in db.query(User.id, User.email)
            .filter(User.id.in_(actor_ids))
            .all()
        }
        for event in page:
            if event.actor_user_id:
                event.actor_email = emails.get(event.actor_user_id)

    return page, has_more


# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------


def _team_metrics(db: Session, company_id: int) -> DashboardTeamMetrics:
    rows = (
        db.query(CompanyMembership.status, CompanyMembership.role, func.count(CompanyMembership.id))
        .filter(CompanyMembership.company_id == company_id)
        .group_by(CompanyMembership.status, CompanyMembership.role)
        .all()
    )
    total = sum(int(count) for _status, _role, count in rows)
    active = sum(int(count) for status_value, _role, count in rows if status_value == "active")
    pending = sum(
        int(count) for status_value, _role, count in rows if status_value == "pending_invite"
    )
    owners = sum(
        int(count)
        for status_value, role_value, count in rows
        if status_value == "active" and role_value == "owner"
    )
    return DashboardTeamMetrics(
        total_members=total,
        active_members=active,
        pending_invites=pending,
        active_owners=owners,
    )


def _agent_metrics(db: Session, company_id: int, since: datetime) -> DashboardAgentMetrics:
    status_rows = (
        db.query(AgentExecution.status, func.count(AgentExecution.id))
        .filter(
            AgentExecution.company_id == company_id,
            AgentExecution.created_at >= since,
        )
        .group_by(AgentExecution.status)
        .all()
    )
    counts = {str(status_value): int(count) for status_value, count in status_rows}
    last_execution_at = (
        db.query(func.max(AgentExecution.created_at))
        .filter(AgentExecution.company_id == company_id)
        .scalar()
    )
    average_duration_ms = (
        db.query(func.avg(AgentExecution.duration_ms))
        .filter(
            AgentExecution.company_id == company_id,
            AgentExecution.created_at >= since,
            AgentExecution.duration_ms.isnot(None),
        )
        .scalar()
    )
    return DashboardAgentMetrics(
        total_executions=sum(counts.values()),
        completed=counts.get("completed", 0),
        failed=counts.get("failed", 0),
        timed_out=counts.get("timed_out", 0),
        running=counts.get("running", 0),
        requires_human_review=_count(
            db,
            AgentExecution,
            company_id,
            AgentExecution.requires_human_review.is_(True),
            since=since,
        ),
        average_duration_ms=(
            float(average_duration_ms) if average_duration_ms is not None else None
        ),
        last_execution_at=last_execution_at,
    )


def _workflow_metrics(
    db: Session, company_id: int, since: datetime
) -> DashboardWorkflowMetrics:
    status_rows = (
        db.query(WorkflowExecution.status, func.count(WorkflowExecution.id))
        .filter(
            WorkflowExecution.company_id == company_id,
            WorkflowExecution.created_at >= since,
        )
        .group_by(WorkflowExecution.status)
        .all()
    )
    counts = {str(status_value): int(count) for status_value, count in status_rows}
    pending_approvals = (
        db.query(func.count(WorkflowApproval.id))
        .filter(
            WorkflowApproval.company_id == company_id,
            WorkflowApproval.status == "pending",
        )
        .scalar()
        or 0
    )
    return DashboardWorkflowMetrics(
        total_executions=sum(counts.values()),
        completed=counts.get("completed", 0),
        failed=counts.get("failed", 0),
        timed_out=counts.get("timed_out", 0),
        rejected=counts.get("rejected", 0),
        requires_approval=counts.get("requires_approval", 0),
        pending_approvals=int(pending_approvals),
    )


def _knowledge_metrics(
    db: Session, company_id: int, since: datetime
) -> DashboardKnowledgeMetrics:
    status_rows = (
        db.query(KnowledgeDocument.status, func.count(KnowledgeDocument.id))
        .filter(KnowledgeDocument.company_id == company_id)
        .group_by(KnowledgeDocument.status)
        .all()
    )
    counts = {str(status_value): int(count) for status_value, count in status_rows}
    return DashboardKnowledgeMetrics(
        knowledge_bases=_count(db, KnowledgeBase, company_id),
        documents=sum(counts.values()),
        documents_completed=counts.get("completed", 0),
        documents_processing=counts.get("processing", 0),
        documents_failed=counts.get("failed", 0),
        chunks=_count(db, KnowledgeChunk, company_id),
        retrievals=_count(db, KnowledgeRetrievalLog, company_id, since=since),
    )


def _integration_health(db: Session, company_id: int) -> List[DashboardIntegrationHealthOut]:
    health: List[DashboardIntegrationHealthOut] = []
    for provider in list_providers():
        config_row = get_config_row(db, company_id, provider.integration_id)
        credential_row = get_credential_row(db, company_id, provider.integration_id)
        status_value, enabled, _configured = integration_status(
            provider, config_row, credential_row
        )
        health.append(
            DashboardIntegrationHealthOut(
                id=provider.integration_id,
                name=provider.name,
                status=status_value,
                enabled=enabled,
                credential_configured=has_active_credential(credential_row),
                last_test_status=config_row.last_test_status if config_row else None,
                last_test_error_code=config_row.last_test_error_code if config_row else None,
                last_tested_at=config_row.last_tested_at if config_row else None,
            )
        )
    return health


@router.get("/summary", response_model=DashboardSummaryOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def dashboard_summary(
    request: Request,
    days: int = Query(30, ge=1, le=90),
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    company_id = int(context["company"].id)
    role = context["membership"].role
    since = _since(days)
    recent_activity, _has_more = _collect_activity(
        db,
        company_id=company_id,
        role=role,
        limit=10,
        offset=0,
        days=days,
        type_filter="all",
    )
    active_endpoints = (
        db.query(func.count(WebhookEndpoint.id))
        .filter(
            WebhookEndpoint.company_id == company_id,
            WebhookEndpoint.is_active.is_(True),
        )
        .scalar()
        or 0
    )
    return DashboardSummaryOut(
        generated_at=_utcnow(),
        window_days=days,
        team=_team_metrics(db, company_id),
        agents=_agent_metrics(db, company_id, since),
        workflows=_workflow_metrics(db, company_id, since),
        knowledge=_knowledge_metrics(db, company_id, since),
        integrations=_integration_health(db, company_id),
        webhooks=DashboardWebhookMetrics(
            active_endpoints=int(active_endpoints),
            deliveries_received=_count(
                db,
                WebhookDelivery,
                company_id,
                WebhookDelivery.status == "accepted",
                since=since,
                time_column=WebhookDelivery.received_at,
            ),
        ),
        recent_activity=recent_activity,
        unavailable_metrics=[
            DashboardUnavailableMetricOut(
                key="support_conversations",
                reason=(
                    "Conversation and message counts are not aggregated on this "
                    "dashboard; they are available per signed-in user in Support "
                    "Workspace and Profile & Memory."
                ),
            ),
            DashboardUnavailableMetricOut(
                key="resolved_conversations",
                reason=(
                    "Conversations have no resolved/open state persisted, so a "
                    "resolution breakdown cannot be reported accurately."
                ),
            ),
        ],
    )


# ---------------------------------------------------------------------------
# Analytics
# ---------------------------------------------------------------------------


def _daily_counts(
    db: Session,
    model,
    company_id: int,
    since: datetime,
    until: datetime | None = None,
    *conditions,
) -> Dict[str, int]:
    date_column = func.date(model.created_at)
    query = db.query(date_column, func.count(model.id)).filter(
        model.company_id == company_id,
        model.created_at >= since,
    )
    if until is not None:
        query = query.filter(model.created_at < until)
    for condition in conditions:
        query = query.filter(condition)
    rows = query.group_by(date_column).all()
    result: Dict[str, int] = {}
    for day, count in rows:
        key = day[:10] if isinstance(day, str) else day.strftime("%Y-%m-%d")
        result[key] = int(count)
    return result


@router.get("/analytics", response_model=DashboardAnalyticsOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def dashboard_analytics(
    request: Request,
    days: int = Query(30, ge=1, le=90),
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    company_id = int(context["company"].id)
    # One consistent UTC calendar window for both the query and the rows.
    since = _window_start(days)
    until = since + timedelta(days=days)

    agent_all = _daily_counts(db, AgentExecution, company_id, since, until)
    agent_failures = _daily_counts(
        db,
        AgentExecution,
        company_id,
        since,
        until,
        AgentExecution.status.in_(("failed", "timed_out")),
    )
    workflow_all = _daily_counts(db, WorkflowExecution, company_id, since, until)
    workflow_failures = _daily_counts(
        db,
        WorkflowExecution,
        company_id,
        since,
        until,
        WorkflowExecution.status.in_(("failed", "timed_out")),
    )
    retrievals = _daily_counts(db, KnowledgeRetrievalLog, company_id, since, until)
    approvals = _daily_counts(db, WorkflowApproval, company_id, since, until)

    today = _utcnow().date()
    start = today - timedelta(days=days - 1)
    points: List[AnalyticsPointOut] = []
    for index in range(days):
        day = (start + timedelta(days=index)).isoformat()
        points.append(
            AnalyticsPointOut(
                date=day,
                agent_executions=agent_all.get(day, 0),
                agent_failures=agent_failures.get(day, 0),
                workflow_executions=workflow_all.get(day, 0),
                workflow_failures=workflow_failures.get(day, 0),
                knowledge_retrievals=retrievals.get(day, 0),
                approvals_requested=approvals.get(day, 0),
            )
        )
    return DashboardAnalyticsOut(window_days=days, points=points)


# ---------------------------------------------------------------------------
# Unified activity
# ---------------------------------------------------------------------------


@router.get("/activity", response_model=ActivityListResponse)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def dashboard_activity(
    request: Request,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0, le=1000),
    days: int = Query(30, ge=1, le=365),
    type: str = Query("all", alias="type"),
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    role = context["membership"].role
    if type not in ACTIVITY_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unknown activity type filter.",
        )
    if type in SENSITIVE_ACTIVITY_TYPES and role not in SENSITIVE_ACTIVITY_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions to view company administration activity.",
        )
    events, has_more = _collect_activity(
        db,
        company_id=int(context["company"].id),
        role=role,
        limit=limit,
        offset=offset,
        days=days,
        type_filter=type,
    )
    return ActivityListResponse(
        events=events, limit=limit, offset=offset, has_more=has_more
    )
