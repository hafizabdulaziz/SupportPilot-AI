"""Built-in registered workflows for the Phase 8 platform."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.automation.errors import (
    WorkflowConfigurationError,
    WorkflowExecutionError,
)
from app.automation.registry import (
    WorkflowContext,
    WorkflowDefinition,
    WorkflowInputField,
    WorkflowRegistry,
)
from app.integrations.errors import IntegrationError
from app.integrations.providers import (
    OutboundWebhookProvider,
    get_provider,
    send_signed_webhook,
)
from app.integrations.service import load_runtime_context
from app.knowledge.retrieval import search_knowledge

ALLOWED_WORKFLOW_EXECUTION_ROLES = frozenset({"owner", "admin", "agent"})


class KnowledgeSearchWorkflowInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    query: str = Field(..., min_length=1, max_length=1000)
    knowledge_base_ids: Optional[List[int]] = Field(None, max_length=10)
    top_k: Optional[int] = Field(None, ge=1, le=10)

    @field_validator("query")
    @classmethod
    def query_not_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Query cannot be blank.")
        return cleaned

    @field_validator("knowledge_base_ids")
    @classmethod
    def clean_kb_ids(cls, value: Optional[List[int]]) -> Optional[List[int]]:
        if value is None:
            return None
        seen: List[int] = []
        for item in value:
            if isinstance(item, bool) or not isinstance(item, int) or item <= 0:
                raise ValueError("Knowledge base ids must be positive integers.")
            if item not in seen:
                seen.append(item)
        return seen


class SendWebhookNotificationInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    event_type: str = Field(..., min_length=2, max_length=64, pattern=r"^[a-z][a-z0-9_.-]+$")
    message: str = Field(..., min_length=1, max_length=500)

    @field_validator("message")
    @classmethod
    def message_not_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Message cannot be blank.")
        return cleaned


def _knowledge_search_handler(
    db, context: WorkflowContext, payload: KnowledgeSearchWorkflowInput
) -> Dict[str, Any]:
    try:
        outcome = search_knowledge(
            db,
            company_id=context.company_id,
            query=payload.query,
            knowledge_base_ids=payload.knowledge_base_ids,
            top_k=payload.top_k,
        )
    except Exception as exc:
        code = getattr(exc, "error_code", "knowledge_search_failed")
        raise WorkflowExecutionError(
            "Knowledge search workflow failed.",
            error_code=str(code)[:64],
        ) from exc
    return {
        "status": outcome.status,
        "result_count": len(outcome.results),
        "embedding_provider": outcome.provider,
        "embedding_model": outcome.model,
        "knowledge_used": bool(outcome.results),
    }


def _preflight_outbound_webhook(db, company_id: int) -> None:
    provider = get_provider("outbound_webhook")
    try:
        load_runtime_context(
            db,
            provider,
            company_id=company_id,
            user_id=0,
            request_id="workflow-preflight",
        )
    except IntegrationError as exc:
        raise WorkflowConfigurationError(
            "Outbound webhook integration is not ready.",
            error_code=exc.error_code,
        ) from exc


def _send_webhook_notification_handler(
    db, context: WorkflowContext, payload: SendWebhookNotificationInput
) -> Dict[str, Any]:
    provider = get_provider("outbound_webhook")
    if not isinstance(provider, OutboundWebhookProvider):
        raise WorkflowConfigurationError(
            "Outbound webhook provider is unavailable.",
            error_code="integration_provider_unavailable",
        )
    try:
        integration_context = load_runtime_context(
            db,
            provider,
            company_id=context.company_id,
            user_id=context.user_id or 0,
            request_id=context.correlation_id,
        )
    except IntegrationError as exc:
        raise WorkflowConfigurationError(
            "Outbound webhook integration is not ready.",
            error_code=exc.error_code,
        ) from exc
    url = str(getattr(integration_context.config, "endpoint_url", ""))
    secret = integration_context.secret or ""
    try:
        status_code = send_signed_webhook(
            url=url,
            secret=secret,
            event_type=payload.event_type,
            payload={
                "event_type": payload.event_type,
                "message": payload.message,
                "workflow_id": context.workflow_id,
                "execution_id": context.execution_id,
                "correlation_id": context.correlation_id,
            },
            idempotency_key=context.execution_id,
            correlation_id=context.correlation_id,
        )
    except IntegrationError as exc:
        raise WorkflowExecutionError(
            "Webhook notification delivery failed.",
            error_code=exc.error_code,
        ) from exc
    return {
        "delivered": True,
        "status_code": status_code,
        "event_type": payload.event_type,
    }


def register_builtin_workflows(registry: WorkflowRegistry) -> None:
    registry.register(
        WorkflowDefinition(
            workflow_id="knowledge_search",
            name="Tenant Knowledge Search",
            description=(
                "Runs a tenant-scoped knowledge base retrieval and returns only a safe "
                "summary (no document contents or raw query are persisted)."
            ),
            version="1.0.0",
            category="knowledge",
            capabilities=("knowledge_retrieval", "read_only", "auditable"),
            side_effect="read_only",
            requires_approval=False,
            default_enabled=True,
            max_retries=2,
            timeout_seconds=10.0,
            input_model=KnowledgeSearchWorkflowInput,
            input_fields=(
                WorkflowInputField(
                    name="query",
                    label="Search query",
                    input_type="text",
                    required=True,
                    placeholder="return policy",
                    help_text="Search query text. Not persisted after completion.",
                ),
                WorkflowInputField(
                    name="top_k",
                    label="Maximum results",
                    input_type="number",
                    required=False,
                    placeholder="5",
                    help_text="Optional 1-10 result limit.",
                ),
            ),
            allowed_roles=ALLOWED_WORKFLOW_EXECUTION_ROLES,
            handler=_knowledge_search_handler,
        ),
        replace=True,
    )
    registry.register(
        WorkflowDefinition(
            workflow_id="send_webhook_notification",
            name="Send Signed Webhook Notification",
            description=(
                "Delivers a signed event to the company's allowlisted outbound webhook. "
                "Requires explicit owner/admin approval before delivery."
            ),
            version="1.0.0",
            category="notifications",
            capabilities=("external_notification", "signed_webhook", "approval_required"),
            side_effect="notify",
            requires_approval=True,
            default_enabled=False,
            max_retries=1,
            timeout_seconds=12.0,
            input_model=SendWebhookNotificationInput,
            input_fields=(
                WorkflowInputField(
                    name="event_type",
                    label="Event type",
                    input_type="text",
                    required=True,
                    placeholder="support.escalation",
                    help_text="Lowercase event identifier, e.g. support.escalation.",
                ),
                WorkflowInputField(
                    name="message",
                    label="Notification message",
                    input_type="textarea",
                    required=True,
                    placeholder="Customer escalation requires attention.",
                    help_text="Sent only to the configured allowlisted destination after approval.",
                ),
            ),
            allowed_roles=ALLOWED_WORKFLOW_EXECUTION_ROLES,
            handler=_send_webhook_notification_handler,
            preflight=_preflight_outbound_webhook,
        ),
        replace=True,
    )


workflow_registry = WorkflowRegistry()
register_builtin_workflows(workflow_registry)
