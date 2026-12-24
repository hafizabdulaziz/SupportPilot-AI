"""Agent orchestration layer.

Responsibilities:
  * accept a support request and resolve its category;
  * load the authenticated company's agent availability/settings;
  * select an appropriate agent (or honor an explicit enabled agent);
  * dispatch work with timeout, role and tenant boundaries;
  * process structured handoffs with loop/depth limits;
  * perform controlled fallback to the customer support agent on failure;
  * persist tenant-scoped execution/tool audit metadata;
  * return one consistent response contract.

The orchestrator never trusts a client-supplied company id and is not coupled
to n8n, Ollama or any other AI provider.
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from app.agents import agent_registry, tool_registry
from app.agents.company_config import (
    CompanyAgentState,
    effective_state,
    get_company_config_rows,
)
from app.agents.contracts import (
    AGENT_EXECUTION_ROLES,
    AgentDisabledError,
    AgentExecutionError,
    AgentHandoffError,
    AgentNotFoundError,
    AgentPermissionError,
    AgentPlatformError,
    AgentResult,
    AgentTask,
    AgentTimeoutError,
    AutomationActionResult,
    KnowledgeContextItem,
    KnowledgeSourceReference,
    NoAgentAvailableError,
    ToolError,
    ToolExecutionError,
    ToolInvocationSummary,
    ToolNotFoundError,
    ToolPermissionError,
    ToolTimeoutError,
    ToolValidationError,
)
from app.agents.conversation import explicit_web_query
from app.agents.intent import classify_intent, normalize_category
from app.agents.registry import AgentRegistry, AgentStatus, BaseAgent
from app.agents.tools import ToolRegistry
from app.config import settings
from app.knowledge.retrieval import create_retrieval_log, search_knowledge
from app.models import AgentExecution, AgentToolExecution

logger = logging.getLogger(__name__)

FALLBACK_AGENT_ID = "customer_support"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


@dataclass(frozen=True)
class OrchestrationRequest:
    company_id: int
    user_id: int
    user_role: str
    session_id: Optional[str]
    message: str
    category: Optional[str] = None
    agent_id: Optional[str] = None
    customer_id: Optional[str] = None
    order_id: Optional[str] = None
    request_id: Optional[str] = None
    execution_id: Optional[str] = None
    automation_workflow_id: Optional[str] = None
    automation_input: Dict[str, object] = field(default_factory=dict)
    conversation_history: Tuple[Tuple[str, str], ...] = ()
    user_display_name: Optional[str] = None
    company_name: Optional[str] = None
    memory_context: Tuple[str, ...] = ()


@dataclass
class OrchestrationOutcome:
    execution_id: str
    request_id: str
    success: bool
    status: str
    agent_id: str
    requested_agent_id: Optional[str]
    category: str
    response: str
    context_type: Optional[str]
    requires_human_review: bool
    actions_performed: bool
    fallback_used: bool
    handoff_count: int
    tools_used: List[str]
    duration_ms: int
    sources: List[KnowledgeSourceReference] = field(default_factory=list)
    grounding_status: str = "tool_only"
    automation_actions: List[AutomationActionResult] = field(default_factory=list)


class AgentOrchestrator:
    def __init__(
        self,
        registry: Optional[AgentRegistry] = None,
        tools: Optional[ToolRegistry] = None,
    ) -> None:
        self.registry = registry or agent_registry
        self.tools = tools or tool_registry

    # ------------------------------------------------------------------
    # Configuration / selection
    # ------------------------------------------------------------------

    def _company_states(self, db: Session, company_id: int) -> Dict[str, CompanyAgentState]:
        rows = get_company_config_rows(db, company_id)
        states: Dict[str, CompanyAgentState] = {}
        for agent in self.registry.list_agents():
            definition = agent.definition
            states[definition.agent_id] = effective_state(
                rows, definition.agent_id, definition.default_enabled
            )
        return states

    def _max_handoffs(self) -> int:
        try:
            value = int(settings.agent_max_handoffs)
        except (TypeError, ValueError):
            value = 0
        return max(0, min(value, 10))

    def _agent_timeout(self, agent: BaseAgent) -> float:
        timeout = agent.definition.timeout_seconds
        if timeout is None:
            timeout = settings.agent_timeout_seconds
        try:
            timeout_value = float(timeout)
        except (TypeError, ValueError) as exc:
            raise AgentExecutionError(
                "Agent timeout is not configured.", error_code="agent_configuration_error"
            ) from exc
        if timeout_value <= 0:
            raise AgentExecutionError(
                "Agent timeout must be positive.", error_code="agent_configuration_error"
            )
        return min(timeout_value, 120.0)

    def _select_primary(
        self,
        requested_agent_id: Optional[str],
        category: str,
        states: Dict[str, CompanyAgentState],
    ) -> Tuple[str, bool]:
        if requested_agent_id:
            agent = self.registry.get(requested_agent_id)
            if agent is None:
                raise AgentNotFoundError("Agent not found.")
            if agent.definition.status != AgentStatus.ACTIVE:
                raise AgentDisabledError("Agent is not available for this company.")
            state = states.get(requested_agent_id)
            if state is None or not state.enabled:
                raise AgentDisabledError("Agent is not available for this company.")
            return requested_agent_id, False

        for agent in self.registry.list_agents():
            definition = agent.definition
            if definition.status != AgentStatus.ACTIVE:
                continue
            state = states.get(definition.agent_id)
            if state is None or not state.enabled:
                continue
            if category in definition.supported_categories:
                return definition.agent_id, False

        fallback = self.registry.get(FALLBACK_AGENT_ID)
        fallback_state = states.get(FALLBACK_AGENT_ID)
        if (
            fallback is not None
            and fallback.definition.status == AgentStatus.ACTIVE
            and fallback_state is not None
            and fallback_state.enabled
        ):
            return FALLBACK_AGENT_ID, True

        raise NoAgentAvailableError("No support agent is currently available.")

    def _retrieve_knowledge(
        self,
        db: Session,
        *,
        company_id: int,
        user_id: int,
        execution_id: str,
        agent_id: str,
        message: str,
    ) -> Tuple[List[KnowledgeContextItem], str]:
        """Tenant-scoped retrieval for an agent request.

        Retrieval is supplementary: provider/config failures are reported
        honestly via grounding status but never prevent the controlled
        business tool path from completing.
        """

        default_top_k = int(getattr(settings, "knowledge_retrieval_default_top_k", 5) or 5)
        try:
            outcome = search_knowledge(
                db, company_id=company_id, query=message
            )
        except Exception as exc:
            error_code = getattr(exc, "error_code", "retrieval_failed")
            logger.warning(
                "knowledge.retrieval.failed execution_id=%s company_id=%s agent_id=%s error_code=%s",
                execution_id,
                company_id,
                agent_id,
                error_code,
            )
            try:
                # A database/provider failure must not leave the session in a
                # failed state that would break the controlled tool path.
                db.rollback()
            except Exception:
                pass
            try:
                db.add(
                    create_retrieval_log(
                        company_id=company_id,
                        user_id=user_id,
                        execution_id=execution_id,
                        source="agent_orchestrator",
                        knowledge_base_ids=None,
                        top_k=default_top_k,
                        result_count=0,
                        status=str(error_code),
                        duration_ms=0,
                    )
                )
            except Exception:
                logger.warning(
                    "knowledge.retrieval.audit_build_failed execution_id=%s",
                    execution_id,
                )
            return [], "retrieval_failed"

        if outcome.performed:
            try:
                db.add(
                    create_retrieval_log(
                        company_id=company_id,
                        user_id=user_id,
                        execution_id=execution_id,
                        source="agent_orchestrator",
                        knowledge_base_ids=None,
                        top_k=default_top_k,
                        result_count=len(outcome.results),
                        status=outcome.status,
                        duration_ms=outcome.duration_ms,
                    )
                )
            except Exception:
                logger.warning(
                    "knowledge.retrieval.audit_build_failed execution_id=%s",
                    execution_id,
                )

        items: List[KnowledgeContextItem] = [
            KnowledgeContextItem(
                chunk_id=item.chunk_id,
                document_id=item.document_id,
                knowledge_base_id=item.knowledge_base_id,
                knowledge_base_name=item.knowledge_base_name,
                filename=item.filename,
                page_number=item.page_number,
                chunk_index=item.chunk_index,
                section=item.section,
                content=item.content,
                score=item.score,
            )
            for item in outcome.results
            if isinstance(item.content, str) and item.content.strip()
        ]
        return items, outcome.status

    # ------------------------------------------------------------------
    # Execution primitives
    # ------------------------------------------------------------------

    def _execute_agent_once(self, agent: BaseAgent, task: AgentTask) -> AgentResult:
        timeout = self._agent_timeout(agent)
        executor = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix=f"agent-{agent.definition.agent_id}"
        )
        try:
            future = executor.submit(agent.execute, task, self.tools)
            result = future.result(timeout=timeout)
        except FutureTimeoutError as exc:
            logger.warning(
                "agent.execution.timeout execution_id=%s company_id=%s agent_id=%s timeout_s=%s",
                task.execution_id,
                task.company_id,
                agent.definition.agent_id,
                timeout,
            )
            raise AgentTimeoutError("Agent execution timed out.") from exc
        except AgentPlatformError:
            raise
        except ToolError:
            raise
        except Exception as exc:
            logger.warning(
                "agent.execution.unexpected_error execution_id=%s company_id=%s agent_id=%s error_type=%s",
                task.execution_id,
                task.company_id,
                agent.definition.agent_id,
                type(exc).__name__,
            )
            raise AgentExecutionError("Agent execution failed.") from exc
        finally:
            executor.shutdown(wait=False, cancel_futures=True)

        if not isinstance(result, AgentResult):
            raise AgentExecutionError("Agent returned an invalid result.")
        if result.status not in ("completed", "handoff"):
            raise AgentExecutionError("Agent returned an unsupported status.")
        return result

    @staticmethod
    def _audit_from_exception(
        agent: BaseAgent, exc: Exception, elapsed_ms: int
    ) -> Optional[ToolInvocationSummary]:
        tool_name = getattr(exc, "tool_name", "") if isinstance(exc, ToolError) else ""
        if not tool_name and agent.definition.tools:
            tool_name = agent.definition.tools[0]
        if not tool_name:
            return None
        if isinstance(exc, (AgentTimeoutError, ToolTimeoutError)):
            status = "timed_out"
        elif isinstance(exc, ToolPermissionError):
            status = "denied"
        elif isinstance(exc, ToolValidationError):
            status = "invalid_input"
        else:
            status = "failed"
        return ToolInvocationSummary(
            tool_name=tool_name,
            status=status,
            duration_ms=max(0, elapsed_ms),
            error_code=getattr(exc, "error_code", None),
        )

    @staticmethod
    def _classify_failure(exc: Exception) -> Tuple[str, str]:
        if isinstance(exc, (AgentTimeoutError, ToolTimeoutError)):
            return "timeout", getattr(exc, "error_code", "agent_timeout")
        if isinstance(exc, (AgentPermissionError, ToolPermissionError)):
            return "permission", getattr(exc, "error_code", "agent_permission_denied")
        if isinstance(exc, AgentHandoffError):
            return "handoff", exc.error_code
        if isinstance(exc, (AgentNotFoundError, AgentDisabledError)):
            return "unavailable", getattr(exc, "error_code", "agent_unavailable")
        if isinstance(exc, ToolValidationError):
            return "error", getattr(exc, "error_code", "tool_invalid_input")
        if isinstance(exc, (ToolNotFoundError, ToolExecutionError, AgentExecutionError)):
            return "error", getattr(exc, "error_code", "agent_execution_failed")
        return "error", "agent_execution_failed"

    @staticmethod
    def _persist_audits(
        db: Session,
        *,
        execution_id: str,
        company_id: int,
        audits: List[Tuple[str, ToolInvocationSummary]],
    ) -> None:
        for agent_id, audit in audits:
            db.add(
                AgentToolExecution(
                    execution_id=execution_id,
                    company_id=company_id,
                    agent_id=agent_id,
                    tool_name=audit.tool_name,
                    status=audit.status,
                    error_code=audit.error_code,
                    duration_ms=audit.duration_ms,
                )
            )

    def _finalize_success(
        self,
        db: Session,
        execution: AgentExecution,
        outcome: OrchestrationOutcome,
        audits: List[Tuple[str, ToolInvocationSummary]],
    ) -> None:
        try:
            execution.agent_id = outcome.agent_id
            execution.status = "completed"
            execution.success = outcome.success
            execution.context_type = outcome.context_type
            execution.requires_human_review = outcome.requires_human_review
            execution.actions_performed = outcome.actions_performed
            execution.fallback_used = outcome.fallback_used
            execution.handoff_count = outcome.handoff_count
            execution.tools_used = json.dumps(outcome.tools_used)
            execution.duration_ms = outcome.duration_ms
            execution.completed_at = _utcnow()
            self._persist_audits(
                db,
                execution_id=outcome.execution_id,
                company_id=execution.company_id,
                audits=audits,
            )
            db.commit()
        except Exception:
            db.rollback()
            logger.error(
                "agent.execution.audit_persist_failed execution_id=%s",
                outcome.execution_id,
            )

    def _finalize_failure(
        self,
        db: Session,
        execution: AgentExecution,
        *,
        agent_id: Optional[str],
        status: str,
        error_code: str,
        duration_ms: int,
        audits: List[Tuple[str, ToolInvocationSummary]],
    ) -> None:
        try:
            execution.agent_id = agent_id
            execution.status = status
            execution.success = False
            execution.error_code = error_code
            execution.duration_ms = duration_ms
            execution.completed_at = _utcnow()
            self._persist_audits(
                db,
                execution_id=execution.execution_id,
                company_id=execution.company_id,
                audits=audits,
            )
            db.commit()
        except Exception:
            db.rollback()
            logger.error(
                "agent.execution.audit_persist_failed execution_id=%s",
                execution.execution_id,
            )

    # ------------------------------------------------------------------
    # Public orchestration entry point
    # ------------------------------------------------------------------

    def execute(self, db: Session, request: OrchestrationRequest) -> OrchestrationOutcome:
        execution_enter = time.perf_counter()
        if request.user_role not in AGENT_EXECUTION_ROLES:
            raise AgentPermissionError("Role is not permitted to execute support agents.")

        category = normalize_category(request.category) or classify_intent(request.message)
        if request.agent_id is None and explicit_web_query(request.message) is not None:
            # An explicit public web request is handled by the general support
            # agent, which owns the web_search tool. Keywords inside the query
            # ("refund", "delivery", ...) must not route it to a specialist
            # agent that has no web access.
            category = "general_support"
        execution_id = request.execution_id or uuid.uuid4().hex
        request_id = request.request_id or uuid.uuid4().hex

        states = self._company_states(db, request.company_id)
        primary_id, pre_fallback = self._select_primary(
            request.agent_id, category, states
        )

        execution = AgentExecution(
            execution_id=execution_id,
            request_id=request_id,
            company_id=request.company_id,
            user_id=request.user_id,
            session_id=request.session_id,
            requested_agent_id=request.agent_id,
            agent_id=primary_id,
            category=category,
            status="running",
            success=None,
            requires_human_review=False,
            actions_performed=False,
            fallback_used=pre_fallback,
            handoff_count=0,
            created_at=_utcnow(),
        )
        try:
            db.add(execution)
            db.commit()
        except Exception:
            db.rollback()
            logger.error("agent.execution.create_failed execution_id=%s", execution_id)
            raise AgentExecutionError("Could not start agent execution.")

        setup_ms = int((time.perf_counter() - execution_enter) * 1000)
        logger.info(
            "agent.execution.started execution_id=%s request_id=%s company_id=%s user_id=%s agent_id=%s category=%s",
            execution_id,
            request_id,
            request.company_id,
            request.user_id,
            primary_id,
            category,
        )

        started = time.monotonic()
        audits: List[Tuple[str, ToolInvocationSummary]] = []
        tools_used: List[str] = []
        visited: List[str] = []
        hop_count = 0
        current_id = primary_id
        fallback_used = pre_fallback
        max_handoffs = self._max_handoffs()
        knowledge_cache: Dict[str, object] = {}
        knowledge_ms = 0

        def resolve_knowledge(
            active_agent_id: str, active_state: CompanyAgentState
        ) -> Tuple[List[KnowledgeContextItem], str]:
            nonlocal knowledge_ms
            if not bool(getattr(settings, "knowledge_rag_enabled", True)):
                return [], "disabled"
            if not bool(active_state.settings.get("knowledge_enabled", True)):
                return [], "disabled"
            if "items" not in knowledge_cache:
                knowledge_started = time.perf_counter()
                items, status = self._retrieve_knowledge(
                    db,
                    company_id=request.company_id,
                    user_id=request.user_id,
                    execution_id=execution_id,
                    agent_id=active_agent_id,
                    message=request.message,
                )
                knowledge_ms = int((time.perf_counter() - knowledge_started) * 1000)
                knowledge_cache["items"] = items
                knowledge_cache["status"] = status
            return (
                knowledge_cache.get("items", []),  # type: ignore[return-value]
                str(knowledge_cache.get("status") or "no_knowledge"),
            )

        try:
            while True:
                if current_id in visited:
                    raise AgentHandoffError(
                        "Agent handoff loop detected.",
                        error_code="handoff_loop",
                    )
                agent = self.registry.get(current_id)
                if agent is None:
                    if hop_count > 0:
                        raise AgentHandoffError(
                            "Agent handoff target not found.",
                            error_code="handoff_target_not_found",
                        )
                    raise AgentNotFoundError("Agent not found.")

                state = states.get(current_id)
                if (
                    agent.definition.status != AgentStatus.ACTIVE
                    or state is None
                    or not state.enabled
                ):
                    raise AgentDisabledError("Agent is not available for this company.")

                knowledge_items, knowledge_status = resolve_knowledge(current_id, state)
                task = AgentTask(
                    execution_id=execution_id,
                    request_id=request_id,
                    company_id=request.company_id,
                    user_id=request.user_id,
                    user_role=request.user_role,
                    session_id=request.session_id,
                    agent_id=current_id,
                    message=request.message,
                    category=category,
                    customer_id=request.customer_id,
                    order_id=request.order_id,
                    settings=dict(state.settings),
                    handoff_depth=hop_count,
                    visited_agents=tuple(visited),
                    knowledge_sources=tuple(knowledge_items),
                    knowledge_status=knowledge_status,
                    automation_workflow_id=request.automation_workflow_id,
                    automation_input=dict(request.automation_input or {}),
                    conversation_history=tuple(request.conversation_history or ()),
                    user_display_name=request.user_display_name,
                    company_name=request.company_name,
                    memory_context=tuple(request.memory_context or ()),
                )

                logger.info(
                    "agent.execution.dispatched execution_id=%s company_id=%s agent_id=%s handoff_depth=%s",
                    execution_id,
                    request.company_id,
                    current_id,
                    hop_count,
                )
                agent_started = time.monotonic()
                agent_exec_started = time.perf_counter()
                try:
                    result = self._execute_agent_once(agent, task)
                except Exception as exc:
                    elapsed_ms = int((time.monotonic() - agent_started) * 1000)
                    audit = self._audit_from_exception(agent, exc, elapsed_ms)
                    if audit is not None:
                        audits.append((current_id, audit))
                    raise

                agent_exec_ms = int((time.perf_counter() - agent_exec_started) * 1000)

                for audit in result.tool_invocations:
                    audits.append((current_id, audit))
                for tool_name in result.tools_used:
                    if tool_name not in tools_used:
                        tools_used.append(tool_name)

                if result.status == "handoff":
                    handoff = result.handoff
                    if handoff is None or not handoff.target_agent_id:
                        raise AgentHandoffError(
                            "Invalid handoff request.", error_code="invalid_handoff"
                        )
                    target = handoff.target_agent_id
                    logger.info(
                        "agent.handoff.requested execution_id=%s company_id=%s from_agent=%s to_agent=%s depth=%s",
                        execution_id,
                        request.company_id,
                        current_id,
                        target,
                        hop_count + 1,
                    )
                    if target in visited or target == current_id:
                        raise AgentHandoffError(
                            "Agent handoff loop detected.",
                            error_code="handoff_loop",
                        )
                    if hop_count >= max_handoffs:
                        raise AgentHandoffError(
                            "Agent handoff limit exceeded.",
                            error_code="handoff_limit_exceeded",
                        )
                    target_agent = self.registry.get(target)
                    if target_agent is None:
                        raise AgentHandoffError(
                            "Agent handoff target not found.",
                            error_code="handoff_target_not_found",
                        )
                    target_state = states.get(target)
                    if (
                        target_agent.definition.status != AgentStatus.ACTIVE
                        or target_state is None
                        or not target_state.enabled
                    ):
                        raise AgentHandoffError(
                            "Agent handoff target is not available.",
                            error_code="handoff_target_unavailable",
                        )
                    visited.append(current_id)
                    hop_count += 1
                    current_id = target
                    continue

                if fallback_used:
                    result.requires_human_review = True
                duration_ms = int((time.monotonic() - started) * 1000)
                outcome = OrchestrationOutcome(
                    execution_id=execution_id,
                    request_id=request_id,
                    success=result.success,
                    status="completed",
                    agent_id=current_id,
                    requested_agent_id=request.agent_id,
                    category=result.category or category,
                    response=result.response,
                    context_type=result.context_type,
                    requires_human_review=result.requires_human_review,
                    actions_performed=result.actions_performed,
                    fallback_used=fallback_used,
                    handoff_count=hop_count,
                    tools_used=tools_used,
                    duration_ms=duration_ms,
                    sources=list(result.sources),
                    grounding_status=result.grounding_status,
                    automation_actions=list(result.automation_actions),
                )
                finalize_started = time.perf_counter()
                self._finalize_success(db, execution, outcome, audits)
                finalize_ms = int((time.perf_counter() - finalize_started) * 1000)
                logger.info(
                    "agent.execution.timing execution_id=%s setup_ms=%s knowledge_ms=%s agent_ms=%s finalize_ms=%s total_ms=%s",
                    execution_id,
                    setup_ms,
                    knowledge_ms,
                    agent_exec_ms,
                    finalize_ms,
                    int((time.perf_counter() - execution_enter) * 1000),
                )
                logger.info(
                    "agent.execution.completed execution_id=%s request_id=%s company_id=%s agent_id=%s success=%s fallback_used=%s handoffs=%s duration_ms=%s",
                    execution_id,
                    request_id,
                    request.company_id,
                    current_id,
                    result.success,
                    fallback_used,
                    hop_count,
                    duration_ms,
                )
                return outcome

        except Exception as exc:
            failure_type, error_code = self._classify_failure(exc)
            can_fallback = failure_type in ("timeout", "error") and not isinstance(
                exc,
                (
                    AgentHandoffError,
                    AgentPermissionError,
                    ToolPermissionError,
                    AgentNotFoundError,
                    AgentDisabledError,
                ),
            )

            fallback_id = FALLBACK_AGENT_ID
            fallback_agent = self.registry.get(fallback_id)
            fallback_state = states.get(fallback_id)
            current_settings = states.get(current_id).settings if current_id in states else {}
            primary_allows_handoff = bool(current_settings.get("handoff_enabled", True))

            if (
                can_fallback
                and current_id != fallback_id
                and primary_allows_handoff
                and fallback_agent is not None
                and fallback_agent.definition.status == AgentStatus.ACTIVE
                and fallback_state is not None
                and fallback_state.enabled
                and fallback_id not in visited
                and hop_count < max_handoffs
            ):
                logger.info(
                    "agent.fallback.started execution_id=%s company_id=%s from_agent=%s to_agent=%s",
                    execution_id,
                    request.company_id,
                    current_id,
                    fallback_id,
                )
                fallback_knowledge, fallback_knowledge_status = resolve_knowledge(
                    fallback_id, fallback_state
                )
                fallback_task = AgentTask(
                    execution_id=execution_id,
                    request_id=request_id,
                    company_id=request.company_id,
                    user_id=request.user_id,
                    user_role=request.user_role,
                    session_id=request.session_id,
                    agent_id=fallback_id,
                    message=request.message,
                    category=category,
                    customer_id=request.customer_id,
                    order_id=request.order_id,
                    settings=dict(fallback_state.settings),
                    handoff_depth=hop_count + 1,
                    visited_agents=tuple(visited + [current_id]),
                    knowledge_sources=tuple(fallback_knowledge),
                    knowledge_status=fallback_knowledge_status,
                    conversation_history=tuple(request.conversation_history or ()),
                    user_display_name=request.user_display_name,
                    company_name=request.company_name,
                    memory_context=tuple(request.memory_context or ()),
                )
                try:
                    fallback_result = self._execute_agent_once(
                        fallback_agent, fallback_task
                    )
                    if fallback_result.status != "completed":
                        raise AgentExecutionError(
                            "Fallback agent did not complete the request."
                        )
                    for audit in fallback_result.tool_invocations:
                        audits.append((fallback_id, audit))
                    for tool_name in fallback_result.tools_used:
                        if tool_name not in tools_used:
                            tools_used.append(tool_name)
                    hop_count += 1
                    fallback_used = True
                    duration_ms = int((time.monotonic() - started) * 1000)
                    outcome = OrchestrationOutcome(
                        execution_id=execution_id,
                        request_id=request_id,
                        success=fallback_result.success,
                        status="completed",
                        agent_id=fallback_id,
                        requested_agent_id=request.agent_id,
                        category=fallback_result.category or category,
                        response=fallback_result.response,
                        context_type=fallback_result.context_type,
                        requires_human_review=True,
                        actions_performed=False,
                        fallback_used=True,
                        handoff_count=hop_count,
                        tools_used=tools_used,
                        duration_ms=duration_ms,
                        sources=list(fallback_result.sources),
                        grounding_status=fallback_result.grounding_status,
                    )
                    self._finalize_success(db, execution, outcome, audits)
                    logger.info(
                        "agent.fallback.completed execution_id=%s request_id=%s company_id=%s agent_id=%s duration_ms=%s",
                        execution_id,
                        request_id,
                        request.company_id,
                        fallback_id,
                        duration_ms,
                    )
                    return outcome
                except Exception as fallback_exc:
                    logger.warning(
                        "agent.fallback.failed execution_id=%s company_id=%s error_type=%s",
                        execution_id,
                        request.company_id,
                        type(fallback_exc).__name__,
                    )

            duration_ms = int((time.monotonic() - started) * 1000)
            db_status = "timed_out" if failure_type == "timeout" else "failed"
            self._finalize_failure(
                db,
                execution,
                agent_id=current_id,
                status=db_status,
                error_code=error_code,
                duration_ms=duration_ms,
                audits=audits,
            )
            logger.warning(
                "agent.execution.failed execution_id=%s request_id=%s company_id=%s agent_id=%s error_code=%s duration_ms=%s",
                execution_id,
                request_id,
                request.company_id,
                current_id,
                error_code,
                duration_ms,
            )

            if isinstance(exc, AgentHandoffError):
                raise AgentHandoffError(str(exc), error_code=exc.error_code) from exc
            if isinstance(exc, AgentPermissionError):
                raise AgentPermissionError(str(exc)) from exc
            if isinstance(exc, ToolPermissionError):
                raise AgentPermissionError("Role is not permitted to execute support agents.") from exc
            if failure_type == "timeout":
                raise AgentTimeoutError(
                    "Agent request timed out.", error_code=error_code or "agent_timeout"
                ) from exc
            raise AgentExecutionError(
                "Agent execution failed.", error_code=error_code or "agent_execution_failed"
            ) from exc


orchestrator = AgentOrchestrator()
