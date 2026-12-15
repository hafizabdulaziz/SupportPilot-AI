from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator

VALID_CATEGORIES = {
    "order_issue",
    "refund_request",
    "product_inquiry",
    "delivery_issue",
    "general_support",
}

class SupportRequest(BaseModel):
    category: str = Field(..., description="Support category classification")
    customer_message: str = Field(..., min_length=1, max_length=2000, description="Customer inquiry message")
    customer_id: Optional[str] = Field(None, max_length=50, description="Customer identifier e.g. CUST-1001")
    order_id: Optional[str] = Field(None, max_length=50, description="Order identifier e.g. ORD-1042")
    # Trusted company context supplied by the backend-to-n8n boundary. When
    # present it is only ever used to *constrain* the tenant resolved from
    # verified record ownership (or as an explicit context when no customer or
    # order identifier is supplied by the internal caller).
    company_id: Optional[int] = Field(None, gt=0)
    request_id: Optional[str] = Field(None, max_length=64)

    @field_validator("category")
    @classmethod
    def case_must_be_valid(cls, v: str) -> str:
        v_lower = v.strip().lower()
        if v_lower not in VALID_CATEGORIES:
            raise ValueError(f"Invalid category '{v}'. Must be one of: {list(VALID_CATEGORIES)}")
        return v_lower

    @field_validator("customer_message")
    @classmethod
    def message_must_not_be_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("Customer message cannot be empty or whitespace.")
        return v.strip()


class SupportResponse(BaseModel):
    success: bool
    category: str
    context_type: str
    context: Dict[str, Any]
    assistant_instructions: str
    requires_human_review: bool
    actions_performed: bool = False


class ClientSupportRequest(BaseModel):
    customer_message: str = Field(..., min_length=1, max_length=2000)
    customer_id: Optional[str] = Field(None, max_length=50)
    order_id: Optional[str] = Field(None, max_length=50)
    category: str = Field("general_support", max_length=50)
    # Optional echo of the caller's belief about the active company. It is
    # never forwarded to n8n: the authenticated session is authoritative and a
    # mismatch is rejected.
    company_id: Optional[int] = Field(None, gt=0)


class ClientSupportResponse(BaseModel):
    success: bool
    category: str
    response: str
    context_type: Optional[str] = None
    requires_human_review: bool = False


# ---------------------------------------------------------------------------
# Authentication request/response schemas (Step 5.5 Milestone 3)
# ---------------------------------------------------------------------------


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=1, max_length=1024)


class LoginResponse(BaseModel):
    access_token: str
    company_id: int


class SwitchCompanyRequest(BaseModel):
    company_id: int = Field(..., gt=0)


class CompanyMembershipOut(BaseModel):
    id: int
    user_id: int
    company_id: int
    role: str
    status: str


class AuthMeResponse(BaseModel):
    user_id: int
    email: str
    company_id: int
    company_name: str
    role: str
    memberships: List[CompanyMembershipOut]


class RefreshResponse(BaseModel):
    access_token: str
    company_id: int


# ---------------------------------------------------------------------------
# AI Agent Platform schemas (Phase 6)
# ---------------------------------------------------------------------------


class AgentSettingsSchema(BaseModel):
    """Company-level, allow-listed agent settings (unknown keys rejected)."""

    model_config = ConfigDict(extra="forbid")

    handoff_enabled: bool = True
    knowledge_enabled: bool = True


class AgentConfigUpdateRequest(BaseModel):
    enabled: bool
    settings: AgentSettingsSchema = Field(default_factory=AgentSettingsSchema)


class AgentAutomationRequest(BaseModel):
    """Explicit structured automation request attached to an agent execution.

    This is never inferred from retrieved knowledge or free-form document
    content. The orchestrator/tool registry still enforces role, workflow and
    approval permissions server-side.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    workflow_id: str = Field(
        ..., min_length=1, max_length=64, pattern=r"^[a-z0-9_]+$"
    )
    input: Dict[str, Any] = Field(default_factory=dict)


class AgentExecuteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(..., min_length=1, max_length=2000)
    category: Optional[str] = Field(None, max_length=50)
    agent_id: Optional[str] = Field(
        None,
        min_length=1,
        max_length=64,
        pattern=r"^[a-z0-9_]+$",
    )
    customer_id: Optional[str] = Field(None, max_length=50)
    order_id: Optional[str] = Field(None, max_length=50)
    # Optional echo of the caller's active company. Never trusted: a mismatch
    # with the authenticated session is rejected by the route.
    company_id: Optional[int] = Field(None, gt=0)
    # Explicit structured automation request. Only agents explicitly authorized
    # with the automation tool may execute it; retrieved knowledge can never
    # set or authorize this field.
    automation: Optional[AgentAutomationRequest] = None

    @field_validator("message")
    @classmethod
    def message_must_not_be_empty(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Message cannot be empty or whitespace.")
        return cleaned

    @field_validator("category")
    @classmethod
    def agent_category_must_be_valid(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        v_lower = v.strip().lower()
        if v_lower not in VALID_CATEGORIES:
            raise ValueError(
                f"Invalid category '{v}'. Must be one of: {list(VALID_CATEGORIES)}"
            )
        return v_lower

    @field_validator("customer_id", "order_id")
    @classmethod
    def optional_identifier_clean(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None


class AgentToolSummary(BaseModel):
    name: str
    description: str
    version: str


class AgentOut(BaseModel):
    id: str
    name: str
    description: str
    version: str
    status: str
    capabilities: List[str]
    supported_categories: List[str]
    tools: List[AgentToolSummary]
    input_contract: Dict[str, Any]
    output_contract: Dict[str, Any]
    enabled: bool
    available: bool
    settings: Dict[str, Any]
    updated_at: Optional[datetime] = None


class AgentListResponse(BaseModel):
    agents: List[AgentOut]


class AgentAutomationActionOut(BaseModel):
    workflow_id: str
    execution_id: Optional[str] = None
    status: str
    requires_approval: bool = False
    approval_id: Optional[str] = None
    error_code: Optional[str] = None


class KnowledgeSourceOut(BaseModel):
    knowledge_base_id: int
    knowledge_base_name: str
    document_id: int
    filename: str
    page_number: Optional[int] = None
    chunk_index: int
    section: Optional[str] = None
    score: float
    snippet: str


class AgentExecuteResponse(BaseModel):
    success: bool
    status: str
    execution_id: str
    request_id: str
    agent_id: str
    category: str
    response: str
    context_type: Optional[str] = None
    requires_human_review: bool = False
    actions_performed: bool = False
    fallback_used: bool = False
    handoff_count: int = 0
    tools_used: List[str] = Field(default_factory=list)
    duration_ms: int = 0
    sources: List[KnowledgeSourceOut] = Field(default_factory=list)
    grounding_status: str = "tool_only"
    automation_actions: List[AgentAutomationActionOut] = Field(default_factory=list)


class AgentExecutionOut(BaseModel):
    execution_id: str
    request_id: str
    status: str
    success: Optional[bool] = None
    agent_id: Optional[str] = None
    requested_agent_id: Optional[str] = None
    category: Optional[str] = None
    context_type: Optional[str] = None
    requires_human_review: bool = False
    actions_performed: bool = False
    fallback_used: bool = False
    handoff_count: int = 0
    tools_used: List[str] = Field(default_factory=list)
    error_code: Optional[str] = None
    duration_ms: Optional[int] = None
    created_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None


# ---------------------------------------------------------------------------
# Knowledge Base & RAG Platform schemas (Phase 7)
# ---------------------------------------------------------------------------


class KnowledgeBaseCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(..., min_length=1, max_length=120)
    description: Optional[str] = Field(None, max_length=1000)

    @field_validator("name")
    @classmethod
    def name_must_not_be_blank(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("Knowledge base name cannot be blank.")
        return v.strip()


class KnowledgeBaseUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: Optional[str] = Field(None, min_length=1, max_length=120)
    description: Optional[str] = Field(None, max_length=1000)
    is_enabled: Optional[bool] = None

    @field_validator("name")
    @classmethod
    def updated_name_must_not_be_blank(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Knowledge base name cannot be blank.")
        return cleaned


class KnowledgeBaseOut(BaseModel):
    id: int
    name: str
    description: Optional[str] = None
    is_enabled: bool
    is_archived: bool
    document_count: int = 0
    ready_document_count: int = 0
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class KnowledgeBaseListResponse(BaseModel):
    knowledge_bases: List[KnowledgeBaseOut]


class KnowledgeDocumentOut(BaseModel):
    id: int
    knowledge_base_id: int
    filename: str
    content_type: Optional[str] = None
    file_size: int
    status: str
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    page_count: int = 0
    chunk_count: int = 0
    embedding_provider: Optional[str] = None
    embedding_model: Optional[str] = None
    embedding_dimension: Optional[int] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    processed_at: Optional[datetime] = None


class KnowledgeDocumentListResponse(BaseModel):
    documents: List[KnowledgeDocumentOut]


class KnowledgeSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    query: str = Field(..., min_length=1, max_length=2000)
    knowledge_base_ids: Optional[List[int]] = Field(None, max_length=10)
    top_k: Optional[int] = Field(None, ge=1, le=10)
    min_score: Optional[float] = Field(None, ge=0.0, le=1.0)
    # Optional echo of the active company. Never trusted; a mismatch is rejected.
    company_id: Optional[int] = Field(None, gt=0)

    @field_validator("query")
    @classmethod
    def query_must_not_be_blank(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Search query cannot be blank.")
        return cleaned

    @field_validator("knowledge_base_ids")
    @classmethod
    def clean_kb_ids(cls, v: Optional[List[int]]) -> Optional[List[int]]:
        if v is None:
            return None
        seen: List[int] = []
        for item in v:
            if not isinstance(item, int) or isinstance(item, bool) or item <= 0:
                raise ValueError("Knowledge base ids must be positive integers.")
            if item not in seen:
                seen.append(item)
        return seen


class KnowledgeSearchResultOut(BaseModel):
    chunk_id: int
    document_id: int
    knowledge_base_id: int
    knowledge_base_name: str
    filename: str
    page_number: Optional[int] = None
    chunk_index: int
    section: Optional[str] = None
    score: float
    content: str


class KnowledgeSearchResponse(BaseModel):
    query: str
    status: str
    knowledge_used: bool = False
    results: List[KnowledgeSearchResultOut] = Field(default_factory=list)
    total: int = 0
    embedding_provider: Optional[str] = None
    embedding_model: Optional[str] = None
    embedding_dimension: Optional[int] = None


# ---------------------------------------------------------------------------
# Automation, Integrations & Workflow Platform schemas (Phase 8)
# ---------------------------------------------------------------------------


class IntegrationConfigFieldOut(BaseModel):
    name: str
    label: str
    input_type: str = "text"
    required: bool = False
    placeholder: Optional[str] = None
    help_text: Optional[str] = None


class IntegrationOut(BaseModel):
    id: str
    name: str
    description: str
    version: str
    capabilities: List[str]
    status: str
    enabled: bool
    configured: bool
    credential_required: bool
    credential_configured: bool
    credential_version: Optional[int] = None
    config: Dict[str, Any] = Field(default_factory=dict)
    config_fields: List[IntegrationConfigFieldOut] = Field(default_factory=list)
    last_test_status: Optional[str] = None
    last_test_error_code: Optional[str] = None
    last_test_duration_ms: Optional[int] = None
    last_tested_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class IntegrationListResponse(BaseModel):
    integrations: List[IntegrationOut]


class IntegrationConfigUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool
    config: Dict[str, Any] = Field(default_factory=dict)


class IntegrationCredentialUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    secret: str = Field(..., min_length=1, max_length=2048)


class IntegrationTestResponse(BaseModel):
    connected: bool
    status: str
    error_code: Optional[str] = None
    duration_ms: int = 0
    message: str


class WorkflowInputFieldOut(BaseModel):
    name: str
    label: str
    input_type: str = "text"
    required: bool = False
    placeholder: Optional[str] = None
    help_text: Optional[str] = None


class WorkflowOut(BaseModel):
    id: str
    name: str
    description: str
    version: str
    category: str
    capabilities: List[str]
    side_effect: str
    requires_approval: bool
    default_enabled: bool
    enabled: bool
    available: bool
    max_retries: int
    timeout_seconds: float
    input_contract: Dict[str, Any]
    input_fields: List[WorkflowInputFieldOut] = Field(default_factory=list)
    updated_at: Optional[datetime] = None


class WorkflowListResponse(BaseModel):
    workflows: List[WorkflowOut]


class WorkflowConfigUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool


class WorkflowValidateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    input: Dict[str, Any] = Field(default_factory=dict)


class WorkflowValidateResponse(BaseModel):
    valid: bool
    errors: List[str] = Field(default_factory=list)
    enabled: bool = True
    requires_approval: bool = False


class WorkflowExecuteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    input: Dict[str, Any] = Field(default_factory=dict)
    # Optional echo of the active company; mismatch rejected with 403.
    company_id: Optional[int] = Field(None, gt=0)


class AutomationAuditEventOut(BaseModel):
    user_id: Optional[int] = None
    action: str
    status: Optional[str] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)
    created_at: Optional[datetime] = None


class WorkflowExecutionOut(BaseModel):
    execution_id: str
    correlation_id: str
    workflow_id: str
    workflow_version: str
    status: str
    trigger_source: str
    side_effect: str
    requires_approval: bool = False
    approval_id: Optional[str] = None
    approved_by_user_id: Optional[int] = None
    actions_performed: bool = False
    attempt_count: int = 0
    retry_count: int = 0
    max_retries: int = 0
    parent_execution_id: Optional[str] = None
    chain_depth: int = 0
    result_summary: Dict[str, Any] = Field(default_factory=dict)
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    duration_ms: Optional[int] = None
    created_at: Optional[datetime] = None
    accepted_at: Optional[datetime] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None


class WorkflowExecutionDetailOut(WorkflowExecutionOut):
    audit: List[AutomationAuditEventOut] = Field(default_factory=list)


class WorkflowApprovalOut(BaseModel):
    approval_id: str
    workflow_id: str
    execution_id: str
    status: str
    requested_by_user_id: int
    decided_by_user_id: Optional[int] = None
    decision_reason: Optional[str] = None
    created_at: Optional[datetime] = None
    expires_at: Optional[datetime] = None
    decided_at: Optional[datetime] = None


class WorkflowApprovalListResponse(BaseModel):
    approvals: List[WorkflowApprovalOut]


class ApprovalDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    reason: Optional[str] = Field(None, max_length=255)


class WebhookEndpointCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(..., min_length=1, max_length=120)
    signing_secret: str = Field(..., min_length=16, max_length=256)


class WebhookEndpointUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: Optional[str] = Field(None, min_length=1, max_length=120)
    signing_secret: Optional[str] = Field(None, min_length=16, max_length=256)
    is_active: Optional[bool] = None


class WebhookEndpointOut(BaseModel):
    endpoint_id: str
    name: str
    is_active: bool
    secret_version: int = 1
    secret_configured: bool = False
    inbound_path: str
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    revoked_at: Optional[datetime] = None


class WebhookEndpointListResponse(BaseModel):
    endpoints: List[WebhookEndpointOut]


class WebhookAckResponse(BaseModel):
    accepted: bool
    event_id: str
    duplicate: bool = False
