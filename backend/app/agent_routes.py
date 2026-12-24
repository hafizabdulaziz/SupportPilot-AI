"""Authenticated FastAPI endpoints for the AI Agent Platform."""

import json
import logging
import time
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.agents import agent_registry, tool_registry
from app.agents.company_config import (
    CompanyAgentState,
    effective_state,
    get_company_config_rows,
    upsert_company_config,
)
from app.agents.contracts import (
    AGENT_CONFIG_ROLES,
    AgentDisabledError,
    AgentExecutionError,
    AgentHandoffError,
    AgentNotFoundError,
    AgentPermissionError,
    AgentPlatformError,
    AgentTimeoutError,
    AgentCapabilityError,
    NoAgentAvailableError,
)
from app.agents.orchestrator import OrchestrationRequest, orchestrator
from app.auth_routes import get_auth_context
from app.config import settings
from app.conversations import service as conversation_service
from app.database import get_db
from app.limiter import limiter
from app.models import AgentExecution
from app.schemas import (
    AgentAutomationActionOut,
    AgentConfigUpdateRequest,
    AgentExecuteRequest,
    AgentExecuteResponse,
    AgentExecutionOut,
    AgentListResponse,
    AgentOut,
    AgentToolSummary,
    KnowledgeSourceOut,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/agents", tags=["Agents"])


def _agent_out(agent, state: CompanyAgentState) -> AgentOut:
    definition = agent.definition
    tool_summaries: List[AgentToolSummary] = []
    for tool_name in definition.tools:
        spec = tool_registry.get(tool_name)
        if spec is not None:
            tool_summaries.append(
                AgentToolSummary(
                    name=spec.name,
                    description=spec.description,
                    version=spec.version,
                )
            )
    enabled = bool(state.enabled)
    available = enabled and definition.status.value == "active"
    return AgentOut(
        id=definition.agent_id,
        name=definition.name,
        description=definition.description,
        version=definition.version,
        status=definition.status.value,
        capabilities=list(definition.capabilities),
        supported_categories=list(definition.supported_categories),
        tools=tool_summaries,
        input_contract=dict(definition.input_contract),
        output_contract=dict(definition.output_contract),
        enabled=enabled,
        available=available,
        settings=dict(state.settings),
        updated_at=state.updated_at,
    )


def _execution_out(row: AgentExecution) -> AgentExecutionOut:
    tools_used: List[str] = []
    if row.tools_used:
        try:
            parsed = json.loads(row.tools_used)
            if isinstance(parsed, list):
                tools_used = [str(item) for item in parsed if isinstance(item, str)]
        except (TypeError, ValueError):
            tools_used = []
    return AgentExecutionOut(
        execution_id=row.execution_id,
        request_id=row.request_id,
        status=row.status,
        success=row.success,
        agent_id=row.agent_id,
        requested_agent_id=row.requested_agent_id,
        category=row.category,
        context_type=row.context_type,
        requires_human_review=bool(row.requires_human_review),
        actions_performed=bool(row.actions_performed),
        fallback_used=bool(row.fallback_used),
        handoff_count=int(row.handoff_count or 0),
        tools_used=tools_used,
        error_code=row.error_code,
        duration_ms=row.duration_ms,
        created_at=row.created_at,
        completed_at=row.completed_at,
    )


@router.get("", response_model=AgentListResponse)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def list_agents(
    request: Request,
    available_only: bool = Query(False),
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    """Lists registered agents with this company's availability configuration."""
    company_id = int(context["company"].id)
    rows = get_company_config_rows(db, company_id)
    results: List[AgentOut] = []
    for agent in agent_registry.list_agents():
        definition = agent.definition
        state = effective_state(rows, definition.agent_id, definition.default_enabled)
        out = _agent_out(agent, state)
        if available_only and not out.available:
            continue
        results.append(out)
    return AgentListResponse(agents=results)


@router.get("/executions", response_model=List[AgentExecutionOut])
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def list_agent_executions(
    request: Request,
    limit: int = Query(20, ge=1, le=100),
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    """Lists recent agent executions for the authenticated company only."""
    company_id = int(context["company"].id)
    rows = (
        db.query(AgentExecution)
        .filter(AgentExecution.company_id == company_id)
        .order_by(AgentExecution.id.desc())
        .limit(limit)
        .all()
    )
    return [_execution_out(row) for row in rows]


@router.get("/executions/{execution_id}", response_model=AgentExecutionOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def get_agent_execution(
    request: Request,
    execution_id: str,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    """Returns execution status metadata scoped to the authenticated company."""
    company_id = int(context["company"].id)
    row = (
        db.query(AgentExecution)
        .filter(
            AgentExecution.execution_id == execution_id,
            AgentExecution.company_id == company_id,
        )
        .first()
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Execution not found.",
        )
    return _execution_out(row)


@router.post("/execute", response_model=AgentExecuteResponse)
@limiter.limit(f"{settings.rate_limit_per_minute}/minute")
def execute_agent(
    request: Request,
    payload: AgentExecuteRequest,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    """Executes an agent request using the authenticated session's company."""
    route_started = time.perf_counter()
    request_started = getattr(request.state, "started_perf", route_started)
    company = context["company"]
    user = context["user"]
    membership = context["membership"]
    session = context.get("session")
    session_id = getattr(session, "sid", None)

    # The session company is authoritative; a mismatching echo is rejected.
    if payload.company_id is not None and payload.company_id != company.id:
        logger.warning(
            "agent.execute.company_mismatch user_id=%s session_company=%s requested_company=%s",
            user.id,
            company.id,
            payload.company_id,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Company context mismatch.",
        )

    context_started = time.perf_counter()
    try:
        if payload.conversation_id:
            conversation = conversation_service.get_owned_conversation(
                db,
                payload.conversation_id,
                company_id=int(company.id),
                user_id=int(user.id),
            )
        else:
            conversation = conversation_service.create_conversation(
                db,
                company_id=int(company.id),
                user_id=int(user.id),
            )
        history = conversation_service.recent_history(
            db,
            conversation,
            max_messages=int(settings.llm_context_messages),
            max_chars=int(settings.llm_max_context_chars),
        )
        memories = conversation_service.memory_context(
            db, company_id=int(company.id), user_id=int(user.id)
        )
    except conversation_service.ConversationNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found."
        )
    except Exception:
        db.rollback()
        logger.error(
            "agent.route.conversation_prepare_failed company_id=%s", company.id
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error.",
        )

    context_ms = int((time.perf_counter() - context_started) * 1000)
    orchestration_request = OrchestrationRequest(
        company_id=int(company.id),
        user_id=int(user.id),
        user_role=membership.role,
        session_id=session_id,
        message=payload.message,
        category=payload.category,
        agent_id=payload.agent_id,
        customer_id=payload.customer_id,
        order_id=payload.order_id,
        automation_workflow_id=(
            payload.automation.workflow_id if payload.automation is not None else None
        ),
        automation_input=(
            dict(payload.automation.input) if payload.automation is not None else {}
        ),
        conversation_history=history,
        memory_context=memories,
        company_name=getattr(company, "name", None),
        user_display_name=getattr(user, "display_name", None),
    )

    orchestration_started = time.perf_counter()
    try:
        outcome = orchestrator.execute(db, orchestration_request)
    except AgentPermissionError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Role is not permitted to execute support agents.",
        )
    except AgentNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agent not found.",
        )
    except AgentDisabledError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Agent is not available for this company.",
        )
    except NoAgentAvailableError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="No support agent is currently available.",
        )
    except AgentCapabilityError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Agent cannot handle this request.",
        )
    except AgentHandoffError:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Agent coordination failed.",
        )
    except AgentTimeoutError:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Agent request timed out. Please try again later.",
        )
    except AgentExecutionError as exc:
        if exc.error_code in ("llm_unavailable", "llm_configuration_error", "llm_model_not_found"):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="The AI provider is temporarily unavailable.",
            )
        if exc.error_code == "llm_timeout":
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="The AI provider timed out. Please try again.",
            )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Agent execution failed.",
        )
    except AgentPlatformError:
        logger.error("agent.route.platform_error company_id=%s", company.id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error.",
        )
    except Exception as exc:
        logger.error(
            "agent.route.unexpected_error company_id=%s error_type=%s",
            company.id,
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error.",
        )

    orchestration_ms = int((time.perf_counter() - orchestration_started) * 1000)
    persist_started = time.perf_counter()
    try:
        # Persist the completed user/assistant turn atomically. A failed
        # execution leaves no orphaned user message, so retrying the request
        # cannot duplicate the conversation transcript.
        conversation_service.append_message(
            db,
            conversation,
            role="user",
            content=payload.message,
            user_id=int(user.id),
            commit=False,
        )
        conversation_service.append_message(
            db,
            conversation,
            role="assistant",
            content=outcome.response,
            agent_id=outcome.agent_id,
            execution_id=outcome.execution_id,
            metadata={
                "request_id": outcome.request_id,
                "grounding_status": outcome.grounding_status,
                "requires_human_review": outcome.requires_human_review,
            },
            commit=False,
            flush=False,
        )
        db.commit()
    except Exception:
        db.rollback()
        logger.warning(
            "agent.route.conversation_reply_persist_failed company_id=%s execution_id=%s",
            company.id,
            outcome.execution_id,
        )

    persist_ms = int((time.perf_counter() - persist_started) * 1000)
    logger.info(
        "agent.route.timing auth_tenant_ms=%s context_ms=%s orchestration_ms=%s persist_ms=%s total_ms=%s",
        int((route_started - request_started) * 1000),
        context_ms,
        orchestration_ms,
        persist_ms,
        int((time.perf_counter() - request_started) * 1000),
    )

    return AgentExecuteResponse(
        success=outcome.success,
        status=outcome.status,
        execution_id=outcome.execution_id,
        request_id=outcome.request_id,
        agent_id=outcome.agent_id,
        category=outcome.category,
        response=outcome.response,
        context_type=outcome.context_type,
        requires_human_review=outcome.requires_human_review,
        actions_performed=outcome.actions_performed,
        fallback_used=outcome.fallback_used,
        handoff_count=outcome.handoff_count,
        tools_used=outcome.tools_used,
        duration_ms=outcome.duration_ms,
        sources=[
            KnowledgeSourceOut(
                knowledge_base_id=source.knowledge_base_id,
                knowledge_base_name=source.knowledge_base_name,
                document_id=source.document_id,
                filename=source.filename,
                page_number=source.page_number,
                chunk_index=source.chunk_index,
                section=source.section,
                score=source.score,
                snippet=source.snippet,
            )
            for source in outcome.sources
        ],
        grounding_status=outcome.grounding_status,
        automation_actions=[
            AgentAutomationActionOut(
                workflow_id=action.workflow_id,
                execution_id=action.execution_id,
                status=action.status,
                requires_approval=action.requires_approval,
                approval_id=action.approval_id,
                error_code=action.error_code,
            )
            for action in outcome.automation_actions
        ],
        conversation_id=conversation.id,
    )


@router.get("/{agent_id}", response_model=AgentOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def get_agent(
    request: Request,
    agent_id: str,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    """Returns safe metadata and this company's configuration for one agent."""
    agent = agent_registry.get(agent_id)
    if agent is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agent not found.",
        )
    company_id = int(context["company"].id)
    rows = get_company_config_rows(db, company_id)
    state = effective_state(
        rows, agent.definition.agent_id, agent.definition.default_enabled
    )
    return _agent_out(agent, state)


@router.put("/{agent_id}/config", response_model=AgentOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def update_agent_config(
    request: Request,
    agent_id: str,
    payload: AgentConfigUpdateRequest,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    """Enables/disables an agent and updates settings for the current company."""
    membership = context["membership"]
    if membership.role not in AGENT_CONFIG_ROLES:
        logger.warning(
            "agent.config.denied user_id=%s company_id=%s role=%s",
            context["user"].id,
            context["company"].id,
            membership.role,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions to configure agents.",
        )

    agent = agent_registry.get(agent_id)
    if agent is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agent not found.",
        )

    company_id = int(context["company"].id)
    user_id = int(context["user"].id)
    try:
        row = upsert_company_config(
            db,
            company_id=company_id,
            agent_id=agent_id,
            enabled=payload.enabled,
            settings=payload.settings,
            updated_by_user_id=user_id,
        )
    except Exception as exc:
        db.rollback()
        logger.error(
            "agent.config.update_failed company_id=%s agent_id=%s error_type=%s",
            company_id,
            agent_id,
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error.",
        )

    logger.info(
        "agent.config.updated company_id=%s agent_id=%s enabled=%s user_id=%s",
        company_id,
        agent_id,
        payload.enabled,
        user_id,
    )
    state = effective_state(
        {agent_id: row}, agent_id, agent.definition.default_enabled
    )
    return _agent_out(agent, state)
