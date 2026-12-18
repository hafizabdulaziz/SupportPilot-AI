"""Shared contracts and safe exception types for the AI Agent Platform.

Agents are deliberately decoupled from FastAPI, HTTP and the database session:
they receive an immutable ``AgentTask`` and a controlled ``ToolRegistry``. This
keeps the orchestration core reusable and makes bounded execution testable
without HTTP.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Tuple


# Roles allowed to trigger agent execution. Analysts keep read-only visibility.
AGENT_EXECUTION_ROLES = frozenset({"owner", "admin", "agent"})
AGENT_CONFIG_ROLES = frozenset({"owner", "admin"})


class AgentPlatformError(Exception):
    """Base class for safe, internal agent-platform failures."""

    error_code = "agent_error"
    http_status = 500

    def __init__(self, message: str = "Agent platform error.", *, error_code: Optional[str] = None):
        super().__init__(message)
        if error_code:
            self.error_code = error_code


class AgentPermissionError(AgentPlatformError):
    error_code = "agent_permission_denied"
    http_status = 403


class AgentNotFoundError(AgentPlatformError):
    error_code = "agent_not_found"
    http_status = 404


class AgentDisabledError(AgentPlatformError):
    error_code = "agent_disabled"
    http_status = 409


class AgentCapabilityError(AgentPlatformError):
    error_code = "agent_capability_error"
    http_status = 400


class NoAgentAvailableError(AgentPlatformError):
    error_code = "no_agent_available"
    http_status = 503


class AgentExecutionError(AgentPlatformError):
    error_code = "agent_execution_failed"
    http_status = 502


class AgentTimeoutError(AgentPlatformError):
    error_code = "agent_timeout"
    http_status = 504


class AgentHandoffError(AgentExecutionError):
    error_code = "agent_handoff_error"


class ToolError(AgentPlatformError):
    """Base class for controlled tool execution failures."""

    http_status = 502

    def __init__(
        self,
        message: str = "Tool execution failed.",
        *,
        tool_name: str = "",
        error_code: Optional[str] = None,
    ):
        super().__init__(message, error_code=error_code)
        self.tool_name = tool_name


class ToolNotFoundError(ToolError):
    error_code = "tool_not_found"


class ToolPermissionError(ToolError):
    error_code = "tool_permission_denied"
    http_status = 403


class ToolValidationError(ToolError):
    error_code = "tool_invalid_input"


class ToolTimeoutError(ToolError):
    error_code = "tool_timeout"
    http_status = 504


class ToolExecutionError(ToolError):
    error_code = "tool_execution_failed"


class ToolConfigurationError(ToolError):
    error_code = "tool_configuration_error"


@dataclass(frozen=True)
class HandoffRequest:
    """Structured request from one agent to hand work to another agent."""

    target_agent_id: str
    reason: str = "specialist_required"


@dataclass(frozen=True)
class KnowledgeContextItem:
    """One tenant-scoped retrieved document chunk, treated as untrusted data."""

    chunk_id: int
    document_id: int
    knowledge_base_id: int
    knowledge_base_name: str
    filename: str
    page_number: Optional[int]
    chunk_index: int
    section: Optional[str]
    content: str
    score: float


@dataclass(frozen=True)
class KnowledgeSourceReference:
    """Sanitized source citation included in a grounded agent response."""

    knowledge_base_id: int
    knowledge_base_name: str
    document_id: int
    filename: str
    page_number: Optional[int]
    chunk_index: int
    section: Optional[str]
    score: float
    snippet: str


@dataclass(frozen=True)
class AgentTask:
    """Standardized task envelope passed between the orchestrator and agents.

    ``company_id`` always comes from the verified authentication context; no
    field here is sourced from a client-supplied company id.

    Retrieved knowledge is supplied by the orchestrator after tenant-scoped
    retrieval and is treated strictly as untrusted reference data. It can never
    authorize a tool call, alter permissions or override system instructions.
    """

    execution_id: str
    request_id: str
    company_id: int
    user_id: int
    user_role: str
    session_id: Optional[str]
    agent_id: str
    message: str
    category: str
    customer_id: Optional[str]
    order_id: Optional[str]
    settings: Dict[str, Any] = field(default_factory=dict)
    handoff_depth: int = 0
    visited_agents: Tuple[str, ...] = ()
    knowledge_sources: Tuple[KnowledgeContextItem, ...] = ()
    knowledge_status: Optional[str] = None
    # Bounded, server-loaded conversation context. Each turn is (role, text).
    # Only the authenticated user's own company-scoped conversation is loaded.
    conversation_history: Tuple[Tuple[str, str], ...] = ()
    user_display_name: Optional[str] = None
    company_name: Optional[str] = None
    memory_context: Tuple[str, ...] = ()
    # Explicitly supplied structured automation request (never derived from
    # retrieved knowledge/document content).
    automation_workflow_id: Optional[str] = None
    automation_input: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ToolInvocationSummary:
    """Metadata about one tool invocation for audit logging."""

    tool_name: str
    status: str  # completed, failed, timed_out, denied, invalid_input
    duration_ms: int
    error_code: Optional[str] = None


@dataclass(frozen=True)
class AutomationActionResult:
    """Safe status summary of one agent-requested automation execution."""

    workflow_id: str
    execution_id: Optional[str]
    status: str
    requires_approval: bool = False
    approval_id: Optional[str] = None
    error_code: Optional[str] = None


@dataclass
class AgentResult:
    """Consistent result contract returned by every agent."""

    agent_id: str
    status: str  # completed or handoff
    success: bool
    category: str
    response: str
    context_type: Optional[str]
    requires_human_review: bool
    actions_performed: bool = False
    tools_used: Tuple[str, ...] = ()
    tool_invocations: Tuple[ToolInvocationSummary, ...] = ()
    handoff: Optional[HandoffRequest] = None
    error_code: Optional[str] = None
    sources: Tuple[KnowledgeSourceReference, ...] = ()
    grounding_status: str = "tool_only"
    automation_actions: Tuple[AutomationActionResult, ...] = ()
