import re
from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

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
    email: str = Field(..., max_length=254)
    password: str = Field(..., max_length=1024)
    company_access_code: Optional[str] = Field(None, max_length=128)

    @field_validator("email")
    @classmethod
    def validate_login_email(cls, value: str) -> str:
        email = (value or "").strip().lower()
        if not email:
            raise ValueError("Email is required.")
        if not _EMAIL_PATTERN.fullmatch(email):
            raise ValueError("Enter a valid email address.")
        return email

    @field_validator("password")
    @classmethod
    def validate_login_password(cls, value: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Password is required.")
        return value

    @field_validator("company_access_code")
    @classmethod
    def normalize_company_access_code(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


class LoginResponse(BaseModel):
    access_token: str
    company_id: int


class SwitchCompanyRequest(BaseModel):
    company_id: int = Field(..., gt=0)
    company_access_code: Optional[str] = Field(None, max_length=128)


class CompanyMembershipOut(BaseModel):
    id: int
    user_id: int
    company_id: int
    company_name: Optional[str] = None
    role: str
    status: str


class AuthMeResponse(BaseModel):
    user_id: int
    email: str
    company_id: int
    company_name: str
    role: str
    memberships: List[CompanyMembershipOut]
    display_name: Optional[str] = None
    has_avatar: bool = False
    avatar_updated_at: Optional[datetime] = None


class ProfileOut(BaseModel):
    user_id: int
    email: str
    display_name: Optional[str] = None
    has_avatar: bool = False
    avatar_updated_at: Optional[datetime] = None
    is_active: bool
    created_at: Optional[datetime] = None
    company_id: int
    company_name: str
    role: str
    memberships: List[CompanyMembershipOut]


class ProfileUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    display_name: str = Field(..., min_length=1, max_length=120)

    @field_validator("display_name")
    @classmethod
    def display_name_is_safe(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("Display name cannot be blank.")
        if any(ord(character) < 32 for character in cleaned):
            raise ValueError("Display name contains unsupported characters.")
        return cleaned


class PasswordChangeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: str = Field(..., min_length=1, max_length=1024)
    new_password: str = Field(..., min_length=12, max_length=128)

    @field_validator("new_password")
    @classmethod
    def new_password_must_be_strong(cls, value: str) -> str:
        if not any(character.isalpha() for character in value):
            raise ValueError("New password must contain a letter.")
        if not any(character.isdigit() for character in value):
            raise ValueError("New password must contain a digit.")
        return value

    @model_validator(mode="after")
    def new_password_must_differ(self):
        if self.current_password == self.new_password:
            raise ValueError("New password must differ from the current password.")
        return self


class PasswordChangeResponse(BaseModel):
    success: bool
    sessions_revoked: bool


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
    # Server-persisted conversation this turn belongs to. Ownership and
    # company scope are validated by the backend; the browser cannot select
    # another user's conversation.
    conversation_id: Optional[str] = Field(
        None, max_length=36, pattern=r"^[0-9a-fA-F-]{32,36}$"
    )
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
    conversation_id: Optional[str] = None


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


# ---------------------------------------------------------------------------
# Company Administration & Operations Dashboard (Phase 9)
# ---------------------------------------------------------------------------

COMPANY_ROLE = Literal["owner", "admin", "agent", "analyst"]
MEMBERSHIP_STATUS = Literal["active", "suspended", "revoked"]


class CompanyProfileOut(BaseModel):
    id: int
    name: str
    slug: str
    status: str
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    my_membership_id: int
    my_role: str
    my_membership_status: str
    member_count: int
    access_code_configured: bool = False


class CompanyAccessCodeUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    access_code: str = Field(..., min_length=12, max_length=128)


class CompanyAccessCodeResponse(BaseModel):
    success: bool


class CompanyProfileUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: Optional[str] = Field(None, min_length=1, max_length=120)
    slug: Optional[str] = Field(
        None, min_length=2, max_length=60, pattern=r"^[a-z0-9][a-z0-9-]*$"
    )

    @model_validator(mode="after")
    def at_least_one_field(self):
        if self.name is None and self.slug is None:
            raise ValueError("Provide at least one field to update.")
        return self


class CompanyMemberOut(BaseModel):
    membership_id: int
    user_id: int
    email: str
    role: str
    status: str
    is_self: bool
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class CompanyMemberListResponse(BaseModel):
    members: List[CompanyMemberOut]


class CompanyMemberInviteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    email: str = Field(..., min_length=3, max_length=254)
    role: Literal["admin", "agent", "analyst"] = "agent"


class CompanyMemberUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Optional[COMPANY_ROLE] = None
    status: Optional[MEMBERSHIP_STATUS] = None

    @model_validator(mode="after")
    def at_least_one_field(self):
        if self.role is None and self.status is None:
            raise ValueError("Provide a role or status to update.")
        return self


class CompanyInvitationOut(BaseModel):
    membership_id: int
    company_id: int
    company_name: str
    role: str
    status: str
    invited_at: Optional[datetime] = None


class CompanyInvitationListResponse(BaseModel):
    invitations: List[CompanyInvitationOut]


# ---------------------------------------------------------------------------
# Secure access invitations (invite by link, registration, existing-user accept)
# ---------------------------------------------------------------------------

INVITABLE_ROLES = Literal["admin", "agent", "analyst"]


class AccessInvitationCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    email: str = Field(
        ...,
        min_length=3,
        max_length=254,
        pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
    )
    role: INVITABLE_ROLES = "agent"

    @field_validator("email")
    @classmethod
    def normalize_invitation_email(cls, value: str) -> str:
        return value.strip().lower()


class AccessInvitationOut(BaseModel):
    id: int
    company_id: int
    company_name: str
    email: str
    role: str
    status: str
    created_at: Optional[datetime] = None
    expires_at: Optional[datetime] = None
    accepted_at: Optional[datetime] = None


class AccessInvitationCreatedOut(AccessInvitationOut):
    # Returned exactly once. Only its digest is stored server-side.
    invite_token: str


class AccessInvitationListResponse(BaseModel):
    invitations: List[AccessInvitationOut]


class InvitationTokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(..., min_length=32, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")


class AccessInvitationPublicOut(BaseModel):
    company_name: str
    role: str
    email_hint: str
    expires_at: Optional[datetime] = None
    requires_registration: bool


class AccessInvitationRegisterRequest(InvitationTokenRequest):
    display_name: str = Field(..., min_length=1, max_length=120)
    password: str = Field(..., min_length=12, max_length=128)

    @field_validator("display_name")
    @classmethod
    def display_name_is_safe(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("Display name cannot be blank.")
        return cleaned

    @field_validator("password")
    @classmethod
    def registration_password_must_be_strong(cls, value: str) -> str:
        if not any(character.isalpha() for character in value):
            raise ValueError("Password must contain a letter.")
        if not any(character.isdigit() for character in value):
            raise ValueError("Password must contain a digit.")
        return value


class InvitationRegistrationResponse(BaseModel):
    success: bool
    email: str
    company_id: int
    company_name: str


class InvitationAcceptanceResponse(BaseModel):
    membership_id: int
    company_id: int
    company_name: str
    role: str
    status: str


# ---------------------------------------------------------------------------
# Server-side conversation memory
# ---------------------------------------------------------------------------


class ConversationCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: Optional[str] = Field(None, min_length=1, max_length=200)


class ConversationUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(..., min_length=1, max_length=200)


class ConversationOut(BaseModel):
    id: str
    title: str
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    message_count: int = 0
    last_message_preview: Optional[str] = None


class ConversationListResponse(BaseModel):
    conversations: List[ConversationOut]
    has_more: bool = False


class ConversationMessageOut(BaseModel):
    id: int
    role: str
    content: str
    agent_id: Optional[str] = None
    execution_id: Optional[str] = None
    created_at: Optional[datetime] = None


class ConversationDetailOut(ConversationOut):
    messages: List[ConversationMessageOut]


class UserMemoryCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    key: str = Field(..., min_length=1, max_length=80, pattern=r"^[a-z0-9][a-z0-9_.-]*$")
    value: str = Field(..., min_length=1, max_length=2000)


class UserMemoryOut(BaseModel):
    id: int
    key: str
    value: str
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class UserMemoryListResponse(BaseModel):
    memories: List[UserMemoryOut]


class ActivityEventOut(BaseModel):
    id: str
    source: str
    type: str
    action: str
    status: Optional[str] = None
    resource_type: Optional[str] = None
    resource_id: Optional[str] = None
    actor_user_id: Optional[int] = None
    actor_email: Optional[str] = None
    summary: str
    created_at: datetime


class ActivityListResponse(BaseModel):
    events: List[ActivityEventOut]
    limit: int
    offset: int
    has_more: bool


class DashboardTeamMetrics(BaseModel):
    total_members: int
    active_members: int
    pending_invites: int
    active_owners: int


class DashboardAgentMetrics(BaseModel):
    total_executions: int
    completed: int
    failed: int
    timed_out: int
    running: int
    requires_human_review: int
    average_duration_ms: Optional[float] = None
    last_execution_at: Optional[datetime] = None


class DashboardWorkflowMetrics(BaseModel):
    total_executions: int
    completed: int
    failed: int
    timed_out: int
    rejected: int
    requires_approval: int
    pending_approvals: int


class DashboardKnowledgeMetrics(BaseModel):
    knowledge_bases: int
    documents: int
    documents_completed: int
    documents_processing: int
    documents_failed: int
    chunks: int
    retrievals: int


class DashboardWebhookMetrics(BaseModel):
    active_endpoints: int
    deliveries_received: int


class DashboardIntegrationHealthOut(BaseModel):
    id: str
    name: str
    status: str
    enabled: bool
    credential_configured: bool
    last_test_status: Optional[str] = None
    last_test_error_code: Optional[str] = None
    last_tested_at: Optional[datetime] = None


class DashboardUnavailableMetricOut(BaseModel):
    key: str
    reason: str


class DashboardSummaryOut(BaseModel):
    generated_at: datetime
    window_days: int
    team: DashboardTeamMetrics
    agents: DashboardAgentMetrics
    workflows: DashboardWorkflowMetrics
    knowledge: DashboardKnowledgeMetrics
    integrations: List[DashboardIntegrationHealthOut]
    webhooks: DashboardWebhookMetrics
    recent_activity: List[ActivityEventOut]
    unavailable_metrics: List[DashboardUnavailableMetricOut]


class AnalyticsPointOut(BaseModel):
    date: str
    agent_executions: int
    agent_failures: int
    workflow_executions: int
    workflow_failures: int
    knowledge_retrievals: int
    approvals_requested: int


class DashboardAnalyticsOut(BaseModel):
    window_days: int
    points: List[AnalyticsPointOut]


# ---------------------------------------------------------------------------
# Customer platform (separate identity from company staff)
# ---------------------------------------------------------------------------


class CustomerRegisterRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=8, max_length=1024)


class CustomerVerifyEmailRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)
    code: str = Field(..., min_length=6, max_length=6, pattern=r"^\d{6}$")


class CustomerResendCodeRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)


class CustomerLoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=1, max_length=1024)


class CustomerAuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class CustomerMeOut(BaseModel):
    customer_id: int
    email: str
    full_name: str
    email_verified: bool
    email_verified_at: Optional[datetime] = None
    returning_customer: bool = False
    theme_preference: Literal["dark", "light"] = "dark"
    has_avatar: bool = False
    avatar_updated_at: Optional[datetime] = None
    is_active: bool = True
    account_status: str = "active"
    identity: str = "customer"
    created_at: Optional[datetime] = None


class CustomerSessionOut(BaseModel):
    id: int
    created_at: Optional[datetime] = None
    current: bool = False


class CustomerActivityEventOut(BaseModel):
    id: str
    kind: str
    label: str
    detail: Optional[str] = None
    created_at: datetime


class CustomerProfileUpdateRequest(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    theme_preference: Optional[Literal["dark", "light"]] = None


class CustomerPasswordChangeRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=1024)
    new_password: str = Field(..., min_length=8, max_length=1024)


class CustomerMessageResponse(BaseModel):
    message: str
    resend_cooldown_seconds: Optional[int] = None
    revoked_sessions: int = 0


class CustomerRegisterResponse(CustomerMessageResponse):
    email: str
    verification_required: bool = True


class CompanySummaryOut(BaseModel):
    id: int
    name: str
    slug: str
    tagline: Optional[str] = None
    description: Optional[str] = None
    industry: Optional[str] = None
    founded_year: Optional[int] = None
    # Verified-only public contact channels with explicit metadata. A channel
    # value is only populated when its status confirms it is real.
    website_url: Optional[str] = None
    website_status: Literal["verified", "not_provided"] = "not_provided"
    contact_email: Optional[str] = None
    email_status: Literal["verified", "not_provided"] = "not_provided"
    phone: Optional[str] = None
    phone_status: Literal["verified", "not_provided"] = "not_provided"
    location: Optional[str] = None
    location_status: Literal["verified", "city_only", "not_provided"] = "not_provided"
    # Legacy aliases retained for existing clients; mirror the safe values.
    website: Optional[str] = None
    support_email: Optional[str] = None
    support_phone: Optional[str] = None
    owner_name: Optional[str] = None
    owner_role: Optional[str] = None
    owner_bio: Optional[str] = None


class CompanyDirectoryOut(BaseModel):
    companies: List[CompanySummaryOut]


class CompanyPackageOut(BaseModel):
    id: int
    code: str
    name: str
    description: Optional[str] = None
    price_cents: Optional[int] = None
    currency: str
    service_id: int
    service_name: str
    features: List[str] = []
    deliverables: List[str] = []
    duration: Optional[str] = None
    revisions: Optional[str] = None
    requirements: List[str] = []
    terms: Optional[str] = None
    pricing_note: Optional[str] = None
    is_quote_based: bool = False

    @model_validator(mode="after")
    def validate_quote_price_consistency(self) -> "CompanyPackageOut":
        if self.is_quote_based:
            if self.price_cents is not None:
                raise ValueError(
                    "Quote-based packages must not define a numeric price."
                )
        elif self.price_cents is None or self.price_cents <= 0:
            raise ValueError(
                "Fixed-price packages must define a positive price."
            )
        return self


class CompanyServiceOut(BaseModel):
    id: int
    code: str
    name: str
    description: Optional[str] = None
    full_description: Optional[str] = None
    category: Optional[str] = None
    features: List[str] = []
    deliverables: List[str] = []
    duration: Optional[str] = None
    requirements: List[str] = []
    terms: Optional[str] = None
    price_note: Optional[str] = None
    is_quote_based: bool = False
    packages: List[CompanyPackageOut] = []


class CompanyPolicyOut(BaseModel):
    id: int
    kind: str
    title: str
    content: str


class CompanyTestimonialOut(BaseModel):
    id: int
    author_name: str
    author_role: Optional[str] = None
    title: str
    content: str
    rating: Optional[int] = None


class CompanyDetailOut(CompanySummaryOut):
    about: Optional[str] = None
    mission: Optional[str] = None
    vision: Optional[str] = None
    packages: List[CompanyPackageOut] = []
    services: List[CompanyServiceOut] = []
    policies: List[CompanyPolicyOut] = []
    testimonials: List[CompanyTestimonialOut] = []
    requirement_questions: List[dict] = []


class CustomerRelationshipOut(BaseModel):
    id: int
    company_id: int
    company_name: str
    status: str
    code_verified: bool = False
    code_verified_at: Optional[datetime] = None
    created_at: Optional[datetime] = None


class CustomerPurchaseOut(BaseModel):
    id: int
    purchase_ref: str
    service_name: str
    amount_cents: int
    currency: str
    status: str
    details: Optional[str] = None
    purchased_at: datetime


class CustomerRelationshipDetailOut(CustomerRelationshipOut):
    purchases: List[CustomerPurchaseOut] = []


class CustomerCodeVerifyRequest(BaseModel):
    customer_code: str = Field(..., min_length=3, max_length=20)


class CustomerCodeVerifyResponse(BaseModel):
    verified: bool
    company_id: int


class DiscoveryHistoryMessage(BaseModel):
    role: str = Field(..., pattern="^(user|assistant)$")
    content: str = Field(..., min_length=1, max_length=4000)


class CustomerDiscoveryRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    history: List[DiscoveryHistoryMessage] = []
    conversation_id: Optional[str] = Field(default=None, max_length=36)


class CustomerDiscoveryRecommendation(BaseModel):
    company_id: int
    company_name: str
    score: int
    matched_services: List[str] = []
    matched_packages: List[str] = []


class CustomerDiscoveryResponse(BaseModel):
    answer: str
    recommendations: List[CustomerDiscoveryRecommendation] = []
    model: Optional[str] = None
    latency_ms: Optional[int] = None
    conversation_id: Optional[str] = None
    title: Optional[str] = None


class CustomerSupportRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)
    customer_code: Optional[str] = Field(default=None, max_length=20)
    conversation_id: Optional[str] = Field(default=None, max_length=36)


class CustomerOrderItemOut(BaseModel):
    id: int
    service_id: Optional[int] = None
    package_id: Optional[int] = None
    service_name: str
    package_name: Optional[str] = None
    quantity: int = 1
    unit_price_cents: int = 0
    line_total_cents: int = 0
    currency: str = "USD"
    duration: Optional[str] = None
    features: List[str] = []
    deliverables: List[str] = []
    is_quote_based: bool = False


class CustomerOrderEventOut(BaseModel):
    id: int
    actor_type: str
    event_type: str
    from_status: Optional[str] = None
    to_status: Optional[str] = None
    note: Optional[str] = None
    created_at: Optional[datetime] = None


class CustomerOrderOut(BaseModel):
    id: int
    order_ref: str
    company_id: int
    company_name: str = ""
    status: str
    currency: str = "USD"
    subtotal_cents: int = 0
    total_cents: int = 0
    requirements: dict = {}
    customer_notes: Optional[str] = None
    quotation_ref: Optional[str] = None
    quotation_amount_cents: Optional[int] = None
    quotation_notes: Optional[str] = None
    quotation_sent_at: Optional[datetime] = None
    payment_status: str = "not_applicable"
    submitted_at: Optional[datetime] = None
    confirmed_at: Optional[datetime] = None
    cancelled_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    items: List[CustomerOrderItemOut] = []
    events: List[CustomerOrderEventOut] = []


class CustomerOrderSummaryOut(BaseModel):
    id: int
    order_ref: str
    company_id: int
    company_name: str = ""
    status: str
    currency: str = "USD"
    total_cents: int = 0
    quotation_amount_cents: Optional[int] = None
    payment_status: str = "not_applicable"
    item_summary: str = ""
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class CustomerOrderCreateRequest(BaseModel):
    company_id: int
    package_id: Optional[int] = None
    service_id: Optional[int] = None
    requirements: dict = {}
    customer_notes: Optional[str] = Field(default=None, max_length=4000)
    request_quotation: bool = False


class CustomerOrderRequirementsRequest(BaseModel):
    requirements: dict = {}
    customer_notes: Optional[str] = Field(default=None, max_length=4000)


class CustomerOrderCancelRequest(BaseModel):
    reason: Optional[str] = Field(default=None, max_length=1000)


class StaffOrderStatusUpdateRequest(BaseModel):
    status: str = Field(..., min_length=3, max_length=40)
    note: Optional[str] = Field(default=None, max_length=2000)


class StaffOrderQuotationRequest(BaseModel):
    quotation_amount_cents: int = Field(..., ge=0)
    quotation_notes: Optional[str] = Field(default=None, max_length=4000)
    send: bool = True


class StaffOrderNotesRequest(BaseModel):
    internal_notes: str = Field(..., min_length=1, max_length=4000)


class StaffOrderOut(CustomerOrderOut):
    internal_notes: Optional[str] = None
    customer_email: str = ""
    customer_name: str = ""


class StaffOrderListOut(BaseModel):
    orders: List[StaffOrderOut] = []


class CustomerSupportResponse(BaseModel):
    response: str
    verified: bool
    conversation_id: str
    title: Optional[str] = None
    company_id: int
    company_name: str
    intent: Optional[str] = None
    order: Optional[CustomerOrderOut] = None
    model: Optional[str] = None
    latency_ms: Optional[int] = None
    actions: List[str] = []


class CustomerSupportMessageOut(BaseModel):
    role: str
    content: str
    created_at: Optional[datetime] = None
    intent: Optional[str] = None
    order_ref: Optional[str] = None


class CustomerSupportHistoryOut(BaseModel):
    messages: List[CustomerSupportMessageOut] = []

class CustomerConversationOut(BaseModel):
    id: str
    title: str
    assistant_type: str
    company_id: Optional[int] = None
    company_name: Optional[str] = None
    status: str = "active"
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    last_message_at: Optional[datetime] = None


class CustomerConversationListOut(BaseModel):
    conversations: List[CustomerConversationOut] = []
    total: int = 0
    has_more: bool = False


class CustomerConversationCreateRequest(BaseModel):
    assistant_type: str = Field(default="general", pattern="^(general|company_support)$")
    company_id: Optional[int] = None


class CustomerConversationRenameRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=120)


class CustomerConversationMessageOut(BaseModel):
    id: int
    role: str
    content: str
    created_at: Optional[datetime] = None
    intent: Optional[str] = None
    order_ref: Optional[str] = None


class CustomerConversationDetailOut(BaseModel):
    conversation: CustomerConversationOut
    messages: List[CustomerConversationMessageOut] = []
    has_more: bool = False
    next_before_id: Optional[int] = None
    total_messages: int = 0


class CustomerConversationDeleteResponse(BaseModel):
    deleted: bool
    conversation_id: str

