from datetime import datetime, timezone
from sqlalchemy import Column, CheckConstraint, DateTime, Float, ForeignKey, Index, Integer, LargeBinary, String, Text, Boolean, UniqueConstraint, ForeignKeyConstraint
from sqlalchemy.orm import relationship, validates
from app.database import Base

class Company(Base):
    __tablename__ = "companies"
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    name = Column(String, nullable=False)
    slug = Column(String, unique=True, index=True, nullable=False)
    status = Column(String, default="active", nullable=False) # active, suspended, deleted
    # Argon2id hash of the company-specific employee access code. Nullable for
    # legacy companies until an owner configures one; plaintext is never stored.
    access_code_hash = Column(String, nullable=True)
    # Public customer-facing business profile. Contact values are only
    # presented when their explicit status confirms they are real channel data.
    tagline = Column(String(160), nullable=True)
    description = Column(Text, nullable=True)
    industry = Column(String(120), nullable=True)
    founded_year = Column(Integer, nullable=True)
    is_demo = Column(Boolean, default=False, nullable=False)
    # Detailed public company profile.
    about = Column(Text, nullable=True)
    mission = Column(Text, nullable=True)
    vision = Column(Text, nullable=True)
    support_email = Column(String(160), nullable=True)
    support_phone = Column(String(40), nullable=True)
    website = Column(String(200), nullable=True)
    location = Column(String(120), nullable=True)
    # Explicit contact metadata: verified | not_provided (location also
    # supports city_only). Unverified channels are never rendered as links.
    website_status = Column(
        String(20), nullable=False, default="not_provided", server_default="not_provided"
    )
    email_status = Column(
        String(20), nullable=False, default="not_provided", server_default="not_provided"
    )
    phone_status = Column(
        String(20), nullable=False, default="not_provided", server_default="not_provided"
    )
    location_status = Column(
        String(20), nullable=False, default="not_provided", server_default="not_provided"
    )
    # Public company owner/founder profile. Nullable so existing companies are
    # untouched and the AI can answer honestly when no owner is recorded.
    owner_name = Column(String(120), nullable=True)
    owner_role = Column(String(120), nullable=True)
    owner_bio = Column(Text, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None), onupdate=lambda: datetime.now(timezone.utc).replace(tzinfo=None))

    customers = relationship("Customer", back_populates="company", cascade="all, delete-orphan")
    products = relationship("Product", back_populates="company", cascade="all, delete-orphan")
    orders = relationship("Order", back_populates="company", cascade="all, delete-orphan")
    support_faqs = relationship("SupportFAQ", back_populates="company", cascade="all, delete-orphan")
    memberships = relationship("CompanyMembership", back_populates="company", cascade="all, delete-orphan")


class User(Base):
    __tablename__ = "users"
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    email = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    display_name = Column(String(120), nullable=True)
    avatar_data = Column(LargeBinary, nullable=True)
    avatar_content_type = Column(String(64), nullable=True)
    avatar_updated_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None), onupdate=lambda: datetime.now(timezone.utc).replace(tzinfo=None))

    memberships = relationship("CompanyMembership", back_populates="user", cascade="all, delete-orphan")

    @validates('email')
    def normalize_email(self, key, address):
        if address:
            return address.strip().lower()
        return address


class CompanyMembership(Base):
    __tablename__ = "company_memberships"
    __table_args__ = (
        UniqueConstraint('user_id', 'company_id', name='_user_company_membership_uc'),
        {'extend_existing': True}
    )

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    role = Column(String, nullable=False)  # owner, admin, agent, analyst
    status = Column(String, default="active", nullable=False)  # active, suspended, pending_invite
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None), onupdate=lambda: datetime.now(timezone.utc).replace(tzinfo=None))

    user = relationship("User", back_populates="memberships")
    company = relationship("Company", back_populates="memberships")


class Customer(Base):
    __tablename__ = "customers"
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    customer_id = Column(String, unique=True, index=True, nullable=False)
    name = Column(String, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))

    company = relationship("Company", back_populates="customers")
    orders = relationship("Order", back_populates="customer")


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint('company_id', 'product_id', name='_company_product_uc'),
        {'extend_existing': True}
    )

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    product_id = Column(String, index=True, nullable=False)
    name = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    price = Column(Float, nullable=False)
    currency = Column(String, default="USD")
    stock_quantity = Column(Integer, default=0)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))

    company = relationship("Company", back_populates="products")
    order_items = relationship("OrderItem", back_populates="product")


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint('company_id', 'order_id', name='_company_order_uc'),
        {'extend_existing': True}
    )

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    order_id = Column(String, index=True, nullable=False)
    customer_id = Column(String, ForeignKey("customers.customer_id"), nullable=False, index=True)
    status = Column(String, nullable=False)  # processing, shipped, delivered, cancelled
    delivery_status = Column(String, nullable=False)  # in_transit, delivered, pending
    tracking_number = Column(String, nullable=True)
    total_amount = Column(Float, nullable=False)
    currency = Column(String, default="USD")
    estimated_delivery = Column(DateTime, nullable=True)
    delivered_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))

    company = relationship("Company", back_populates="orders")
    customer = relationship("Customer", back_populates="orders")
    items = relationship("OrderItem", back_populates="order", cascade="all, delete-orphan", overlaps="order_items,product")


class OrderItem(Base):
    __tablename__ = "order_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ['company_id', 'order_id'],
            ['orders.company_id', 'orders.order_id'],
            name='fk_order_item_order'
        ),
        ForeignKeyConstraint(
            ['company_id', 'product_id'],
            ['products.company_id', 'products.product_id'],
            name='fk_order_item_product'
        ),
        {'extend_existing': True}
    )

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    order_id = Column(String, nullable=False)
    product_id = Column(String, nullable=False)
    quantity = Column(Integer, nullable=False)
    unit_price = Column(Float, nullable=False)

    order = relationship("Order", back_populates="items", overlaps="order_items,product")
    product = relationship("Product", back_populates="order_items", overlaps="items,order")


class SupportFAQ(Base):
    __tablename__ = "support_faqs"
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    category = Column(String, index=True, nullable=False)
    question = Column(String, nullable=False)
    answer = Column(Text, nullable=False)
    keywords = Column(String, nullable=False)  # comma-separated keywords for search

    company = relationship("Company", back_populates="support_faqs")


class RefreshTokenFamily(Base):
    """An authentication session: a refresh-token chain bound to one user and one company."""
    __tablename__ = "refresh_token_families"
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    # Session identifier embedded in access tokens (`sid`). One session has
    # exactly one active company context at a time.
    sid = Column(String, unique=True, index=True, nullable=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=True, index=True)
    revoked_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))


class RefreshToken(Base):
    """A refresh token. Only its SHA-256 digest is stored; the raw token is returned once."""
    __tablename__ = "refresh_tokens"
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    token_hash = Column(String, unique=True, index=True, nullable=False)
    family_id = Column(Integer, ForeignKey("refresh_token_families.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    token_type = Column(String, default="refresh", nullable=False)
    revoked = Column(Boolean, default=False, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))


class AccessTokenRecord(Base):
    """Registry of issued access tokens (keyed by JWT ID / jti) so they can be revoked at logout."""
    __tablename__ = "access_token_records"
    __table_args__ = {'extend_existing': True}

    token_id = Column(String, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    session_id = Column(String, nullable=True, index=True)
    revoked = Column(Boolean, default=False, nullable=False)
    expires_at = Column(DateTime, nullable=True)


class CompanyAgentConfig(Base):
    """Per-company availability and settings for one registered agent."""
    __tablename__ = "company_agent_configs"
    __table_args__ = (
        UniqueConstraint('company_id', 'agent_id', name='_company_agent_config_uc'),
        {'extend_existing': True}
    )

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    agent_id = Column(String, nullable=False, index=True)
    enabled = Column(Boolean, default=True, nullable=False)
    # JSON object with allow-listed keys; validated at the API boundary.
    settings = Column(Text, default="{}", nullable=False)
    updated_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    updated_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
        onupdate=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
    )


class AgentExecution(Base):
    """Tenant-scoped audit record for one orchestrated agent request.

    No customer message or response body is stored here; only execution
    metadata, correlation identifiers and safe status fields.
    """
    __tablename__ = "agent_executions"
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    execution_id = Column(String, unique=True, index=True, nullable=False)
    request_id = Column(String, index=True, nullable=False)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    session_id = Column(String, nullable=True, index=True)
    requested_agent_id = Column(String, nullable=True)
    agent_id = Column(String, nullable=True)
    category = Column(String, nullable=True)
    status = Column(String, nullable=False)  # running, completed, failed, timed_out
    success = Column(Boolean, nullable=True)
    context_type = Column(String, nullable=True)
    requires_human_review = Column(Boolean, default=False, nullable=False)
    actions_performed = Column(Boolean, default=False, nullable=False)
    fallback_used = Column(Boolean, default=False, nullable=False)
    handoff_count = Column(Integer, default=0, nullable=False)
    tools_used = Column(Text, nullable=True)  # JSON list of tool names
    error_code = Column(String, nullable=True)
    duration_ms = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    completed_at = Column(DateTime, nullable=True)


class AgentToolExecution(Base):
    """Tenant-scoped audit trail of tool invocations made by agents."""
    __tablename__ = "agent_tool_executions"
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    execution_id = Column(String, index=True, nullable=False)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    agent_id = Column(String, nullable=False)
    tool_name = Column(String, nullable=False, index=True)
    status = Column(String, nullable=False)  # completed, failed, timed_out, denied, invalid_input
    error_code = Column(String, nullable=True)
    duration_ms = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))


# ---------------------------------------------------------------------------
# Knowledge Base & RAG Platform (Phase 7)
# All tables are additive. Existing Phase 6 tables are unchanged.
# ---------------------------------------------------------------------------


class KnowledgeBase(Base):
    """A company-owned collection of knowledge documents."""

    __tablename__ = "knowledge_bases"
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    description = Column(Text, nullable=True)
    is_enabled = Column(Boolean, default=True, nullable=False)
    is_archived = Column(Boolean, default=False, nullable=False)
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    updated_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
        onupdate=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
    )


class KnowledgeDocument(Base):
    """Metadata and processing status for one uploaded knowledge document.

    Raw bytes are stored outside the database under an opaque generated key;
    the original filename is metadata only and is never used as a filesystem
    path.
    """

    __tablename__ = "knowledge_documents"
    __table_args__ = (
        UniqueConstraint(
            'company_id', 'knowledge_base_id', 'sha256',
            name='_company_kb_document_sha_uc',
        ),
        {'extend_existing': True},
    )

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    knowledge_base_id = Column(
        Integer, ForeignKey("knowledge_bases.id"), nullable=False, index=True
    )
    filename = Column(String(255), nullable=False)  # sanitized display filename
    storage_key = Column(String(128), nullable=False)  # opaque server-generated key
    content_type = Column(String(120), nullable=True)
    file_size = Column(Integer, nullable=False)
    sha256 = Column(String(64), nullable=False, index=True)
    status = Column(String(32), nullable=False)  # processing, completed, failed
    error_code = Column(String(64), nullable=True)
    error_message = Column(String(500), nullable=True)
    page_count = Column(Integer, default=0, nullable=False)
    chunk_count = Column(Integer, default=0, nullable=False)
    embedding_provider = Column(String(64), nullable=True)
    embedding_model = Column(String(120), nullable=True)
    embedding_dimension = Column(Integer, nullable=True)
    uploaded_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    updated_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
        onupdate=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
    )
    processed_at = Column(DateTime, nullable=True)


class KnowledgeChunk(Base):
    """A searchable document chunk and its persisted embedding vector (JSON).

    Embedding vectors are stored as JSON lists to stay portable on SQLite.
    Retrieval always filters by company, knowledge base and exact embedding
    provider/model/dimension before computing similarity.
    """

    __tablename__ = "knowledge_chunks"
    __table_args__ = (
        UniqueConstraint('document_id', 'chunk_index', name='_document_chunk_index_uc'),
        {'extend_existing': True},
    )

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    knowledge_base_id = Column(
        Integer, ForeignKey("knowledge_bases.id"), nullable=False, index=True
    )
    document_id = Column(
        Integer, ForeignKey("knowledge_documents.id"), nullable=False, index=True
    )
    chunk_index = Column(Integer, nullable=False)
    page_number = Column(Integer, nullable=True)
    section = Column(String(255), nullable=True)
    content = Column(Text, nullable=False)
    char_count = Column(Integer, nullable=False)
    embedding_provider = Column(String(64), nullable=False)
    embedding_model = Column(String(120), nullable=False)
    embedding_dimension = Column(Integer, nullable=False)
    embedding_json = Column(Text, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))


class KnowledgeRetrievalLog(Base):
    """Tenant-scoped retrieval audit metadata (never stores query text/content)."""

    __tablename__ = "knowledge_retrieval_logs"
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    execution_id = Column(String(64), nullable=True, index=True)
    source = Column(String(32), nullable=False)  # search_api, agent_orchestrator
    knowledge_base_ids = Column(Text, nullable=True)  # JSON list of requested ids
    top_k = Column(Integer, nullable=False)
    result_count = Column(Integer, default=0, nullable=False)
    status = Column(String(64), nullable=False)
    duration_ms = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))


# ---------------------------------------------------------------------------
# Automation, Integrations & Workflow Platform (Phase 8)
# All tables are additive. Existing Phase 6/7/auth tables are unchanged.
# ---------------------------------------------------------------------------


class IntegrationConfig(Base):
    """Per-company configuration and last connectivity result for an integration."""

    __tablename__ = "integration_configs"
    __table_args__ = (
        UniqueConstraint('company_id', 'integration_id', name='_company_integration_config_uc'),
        {'extend_existing': True},
    )

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    integration_id = Column(String(64), nullable=False, index=True)
    enabled = Column(Boolean, default=False, nullable=False)
    config_json = Column(Text, default="{}", nullable=False)
    last_test_status = Column(String(32), nullable=True)  # connected, failed
    last_test_error_code = Column(String(64), nullable=True)
    last_test_duration_ms = Column(Integer, nullable=True)
    last_tested_at = Column(DateTime, nullable=True)
    updated_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    updated_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
        onupdate=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
    )


class IntegrationCredential(Base):
    """Encrypted company credential. Ciphertext is wiped on disconnect/revoke."""

    __tablename__ = "integration_credentials"
    __table_args__ = (
        UniqueConstraint('company_id', 'integration_id', name='_company_integration_credential_uc'),
        {'extend_existing': True},
    )

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    integration_id = Column(String(64), nullable=False, index=True)
    encrypted_value = Column(Text, nullable=True)
    status = Column(String(16), default="active", nullable=False)  # active, revoked
    credential_version = Column(Integer, default=1, nullable=False)
    encryption_key_version = Column(Integer, default=1, nullable=False)
    updated_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    updated_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
        onupdate=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
    )
    revoked_at = Column(DateTime, nullable=True)


class WebhookEndpoint(Base):
    """Company-scoped inbound webhook subscription with an opaque endpoint token."""

    __tablename__ = "webhook_endpoints"
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    endpoint_id = Column(String(64), unique=True, index=True, nullable=False)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    encrypted_secret = Column(Text, nullable=True)
    secret_version = Column(Integer, default=1, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    updated_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
        onupdate=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
    )
    revoked_at = Column(DateTime, nullable=True)


class WebhookDelivery(Base):
    """Idempotency and safe delivery metadata for verified inbound webhooks.

    Raw webhook payloads are never stored; only a SHA-256 digest and event
    metadata are persisted.
    """

    __tablename__ = "webhook_deliveries"
    __table_args__ = (
        UniqueConstraint('endpoint_id', 'event_id', name='_endpoint_event_id_uc'),
        {'extend_existing': True},
    )

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    endpoint_id = Column(String(64), nullable=False, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    event_id = Column(String(128), nullable=False)
    event_type = Column(String(64), nullable=False)
    payload_sha256 = Column(String(64), nullable=False)
    status = Column(String(32), nullable=False)  # accepted, duplicate, rejected
    error_code = Column(String(64), nullable=True)
    received_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    processed_at = Column(DateTime, nullable=True)


class WorkflowConfig(Base):
    """Company-scoped enable/disable state for a registered workflow."""

    __tablename__ = "workflow_configs"
    __table_args__ = (
        UniqueConstraint('company_id', 'workflow_id', name='_company_workflow_config_uc'),
        {'extend_existing': True},
    )

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    workflow_id = Column(String(64), nullable=False, index=True)
    enabled = Column(Boolean, default=True, nullable=False)
    updated_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    updated_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
        onupdate=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
    )


class WorkflowExecution(Base):
    """Tenant-scoped automation execution metadata (never raw payloads)."""

    __tablename__ = "workflow_executions"
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    execution_id = Column(String(64), unique=True, index=True, nullable=False)
    correlation_id = Column(String(64), index=True, nullable=False)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    workflow_id = Column(String(64), nullable=False, index=True)
    workflow_version = Column(String(32), nullable=False)
    status = Column(String(32), nullable=False)
    trigger_source = Column(String(32), nullable=False)
    side_effect = Column(String(32), nullable=False)
    requested_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    approved_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    approval_id = Column(String(64), nullable=True, index=True)
    requires_approval = Column(Boolean, default=False, nullable=False)
    actions_performed = Column(Boolean, default=False, nullable=False)
    attempt_count = Column(Integer, default=0, nullable=False)
    retry_count = Column(Integer, default=0, nullable=False)
    max_retries = Column(Integer, default=0, nullable=False)
    parent_execution_id = Column(String(64), nullable=True, index=True)
    chain_depth = Column(Integer, default=0, nullable=False)
    chain_json = Column(Text, nullable=True)  # safe workflow-id list for recursion checks
    input_encrypted = Column(Text, nullable=True)  # cleared after completion/rejection
    result_summary = Column(Text, nullable=True)  # safe JSON summary only
    error_code = Column(String(64), nullable=True)
    error_message = Column(String(255), nullable=True)
    duration_ms = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    accepted_at = Column(DateTime, nullable=True)
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)


class WorkflowApproval(Base):
    """Approval gate for sensitive or irreversible automation actions."""

    __tablename__ = "workflow_approvals"
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    approval_id = Column(String(64), unique=True, index=True, nullable=False)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    workflow_id = Column(String(64), nullable=False, index=True)
    execution_id = Column(String(64), nullable=False, index=True)
    status = Column(String(32), default="pending", nullable=False)
    requested_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    decided_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    decision_reason = Column(String(255), nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    expires_at = Column(DateTime, nullable=True)
    decided_at = Column(DateTime, nullable=True)


class AutomationAuditEvent(Base):
    """Safe audit trail for integration and automation state transitions."""

    __tablename__ = "automation_audit_events"
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    resource_type = Column(String(32), nullable=False)  # integration, workflow, approval, webhook
    resource_id = Column(String(128), nullable=False, index=True)
    action = Column(String(64), nullable=False)
    status = Column(String(32), nullable=True)
    metadata_json = Column(Text, nullable=True)  # allow-listed safe metadata only
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))


# ---------------------------------------------------------------------------
# Company Administration & Operations Dashboard (Phase 9)
# Additive table. Existing auth/company/membership tables are unchanged.
# ---------------------------------------------------------------------------


class CompanyAuditEvent(Base):
    """Safe audit trail for company profile and membership administration.

    Metadata is allow-listed and sanitized before storage; secrets, tokens and
    raw request payloads are never recorded.
    """

    __tablename__ = "company_audit_events"
    __table_args__ = (
        Index('ix_company_audit_company_created', 'company_id', 'created_at'),
        {'extend_existing': True},
    )

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    actor_user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    action = Column(String(64), nullable=False, index=True)
    resource_type = Column(String(32), nullable=False)  # company, membership, invitation
    resource_id = Column(String(128), nullable=True, index=True)
    status = Column(String(32), nullable=True)
    metadata_json = Column(Text, nullable=True)  # allow-listed safe metadata only
    created_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
        index=True,
    )


# ---------------------------------------------------------------------------
# Conversation memory (server-side, user + company scoped)
# ---------------------------------------------------------------------------


class Conversation(Base):
    """One private support conversation owned by a user inside a company."""

    __tablename__ = "conversations"
    __table_args__ = (
        Index('ix_conversations_company_user_updated', 'company_id', 'user_id', 'updated_at'),
        {'extend_existing': True},
    )

    id = Column(String(36), primary_key=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    title = Column(String(200), nullable=False, default="New conversation")
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    updated_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
        onupdate=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
    )
    archived_at = Column(DateTime, nullable=True)

    messages = relationship(
        "ConversationMessage",
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="ConversationMessage.id",
    )


class ConversationMessage(Base):
    """A bounded chat turn persisted for conversation memory.

    Content is the user's own conversation text. It is never copied into
    structured application logs, and queries always filter by company + owner.
    """

    __tablename__ = "conversation_messages"
    __table_args__ = (
        Index('ix_conversation_messages_conv_created', 'conversation_id', 'created_at'),
        {'extend_existing': True},
    )

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    conversation_id = Column(
        String(36),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    role = Column(String(16), nullable=False)  # user, assistant
    content = Column(Text, nullable=False)
    agent_id = Column(String(64), nullable=True)
    execution_id = Column(String(64), nullable=True, index=True)
    metadata_json = Column(Text, nullable=True)  # safe metadata only
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))

    conversation = relationship("Conversation", back_populates="messages")


class UserMemory(Base):
    """Explicit user-scoped memory entries included in bounded LLM context."""

    __tablename__ = "user_memories"
    __table_args__ = (
        UniqueConstraint('company_id', 'user_id', 'key', name='_company_user_memory_key_uc'),
        {'extend_existing': True},
    )

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    key = Column(String(80), nullable=False)
    value = Column(Text, nullable=False)
    source_conversation_id = Column(String(36), nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    updated_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
        onupdate=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
    )


class CompanyAccessInvitation(Base):
    """Single-use, expiring invitation that can create a user account.

    Only a SHA-256 digest of the bearer token is stored. The raw token is
    returned exactly once to the inviting owner/admin.
    """

    __tablename__ = "company_access_invitations"
    __table_args__ = (
        Index('ix_company_access_invitations_company_status', 'company_id', 'status'),
        {'extend_existing': True},
    )

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    email = Column(String(254), nullable=False, index=True)
    role = Column(String(16), nullable=False)
    token_hash = Column(String(64), unique=True, index=True, nullable=False)
    status = Column(String(16), default="pending", nullable=False)
    invited_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    accepted_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    expires_at = Column(DateTime, nullable=False)
    accepted_at = Column(DateTime, nullable=True)
    revoked_at = Column(DateTime, nullable=True)

    company = relationship("Company")


# ---------------------------------------------------------------------------
# Customer platform (separate identity from company staff)
# ---------------------------------------------------------------------------


class CustomerAccount(Base):
    """Global customer login identity, independent of company staff users."""

    __tablename__ = "customer_accounts"
    __table_args__ = (
        UniqueConstraint("email", name="_customer_account_email_uc"),
        {'extend_existing': True},
    )

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    email = Column(String(254), nullable=False, index=True)
    full_name = Column(String(120), nullable=False)
    hashed_password = Column(String, nullable=False)
    # Inactive until the emailed verification code is accepted.
    is_active = Column(Boolean, default=False, nullable=False)
    email_verified_at = Column(DateTime, nullable=True)
    # Backend-persisted greeting state: new accounts start as "new" and become
    # "returning" on their next successful sign-in. Existing accounts are
    # backfilled as returning by the migration.
    returning_customer = Column(Boolean, default=False, nullable=False)
    # Backend-persisted portal theme preference (only real account settings).
    theme_preference = Column(String(10), default="dark", server_default="dark", nullable=False)
    # Persistent profile avatar stored in the database (never container disk).
    avatar_data = Column(LargeBinary, nullable=True)
    avatar_content_type = Column(String(64), nullable=True)
    avatar_updated_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    updated_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
        onupdate=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
    )

    @validates('email')
    def normalize_email(self, key, address):
        if address:
            return address.strip().lower()
        return address


class CustomerEmailVerification(Base):
    """Single-use, expiring, hashed OTP for customer registration."""

    __tablename__ = "customer_email_verifications"
    __table_args__ = (
        Index('ix_customer_email_verifications_account_created', 'customer_account_id', 'created_at'),
        {'extend_existing': True},
    )

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    customer_account_id = Column(Integer, ForeignKey("customer_accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    email = Column(String(254), nullable=False, index=True)
    code_hash = Column(String(255), nullable=False)
    attempts = Column(Integer, default=0, nullable=False)
    max_attempts = Column(Integer, default=5, nullable=False)
    consumed_at = Column(DateTime, nullable=True)
    expires_at = Column(DateTime, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))


class CustomerSession(Base):
    """Server-side customer session; access tokens carry its ``sid``."""

    __tablename__ = "customer_sessions"
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    customer_account_id = Column(Integer, ForeignKey("customer_accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    sid = Column(String(64), unique=True, index=True, nullable=False)
    revoked_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))


class CustomerAccessToken(Base):
    """Revocation registry for customer access tokens (keyed by JWT id)."""

    __tablename__ = "customer_access_tokens"
    __table_args__ = {'extend_existing': True}

    token_id = Column(String(64), primary_key=True)
    customer_account_id = Column(Integer, ForeignKey("customer_accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    session_id = Column(String(64), nullable=False, index=True)
    revoked = Column(Boolean, default=False, nullable=False)
    expires_at = Column(DateTime, nullable=True)


class CustomerRefreshToken(Base):
    """Hashed refresh token for a customer session (raw value never stored)."""

    __tablename__ = "customer_refresh_tokens"
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    token_hash = Column(String(64), unique=True, index=True, nullable=False)
    session_id = Column(String(64), nullable=False, index=True)
    customer_account_id = Column(Integer, ForeignKey("customer_accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    revoked = Column(Boolean, default=False, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))


class CompanyService(Base):
    """A public service offered by a company (demo catalogue data)."""

    __tablename__ = "company_services"
    __table_args__ = (
        UniqueConstraint('company_id', 'code', name='_company_service_code_uc'),
        {'extend_existing': True},
    )

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    company_id = Column(Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    code = Column(String(40), nullable=False)
    name = Column(String(120), nullable=False)
    description = Column(Text, nullable=True)
    category = Column(String(60), nullable=True)
    # Detailed catalogue metadata. Lists are stored as JSON text for portable
    # SQLite/PostgreSQL behaviour and are validated when serialized.
    full_description = Column(Text, nullable=True)
    features = Column(Text, nullable=True)
    deliverables = Column(Text, nullable=True)
    duration = Column(String(80), nullable=True)
    requirements = Column(Text, nullable=True)
    terms = Column(Text, nullable=True)
    price_note = Column(String(200), nullable=True)
    is_quote_based = Column(Boolean, default=False, nullable=False)
    sort_order = Column(Integer, default=0, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))


class CompanyPackage(Base):
    """A published package for a company service."""

    __tablename__ = "company_packages"
    __table_args__ = (
        UniqueConstraint('company_id', 'code', name='_company_package_code_uc'),
        CheckConstraint(
            'price_cents IS NULL OR price_cents > 0',
            name='ck_company_packages_price_positive',
        ),
        CheckConstraint(
            '(is_quote_based = TRUE AND price_cents IS NULL) OR '
            '(is_quote_based = FALSE AND price_cents IS NOT NULL AND price_cents > 0)',
            name='ck_company_packages_quote_price_consistency',
        ),
        {'extend_existing': True},
    )

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    company_id = Column(Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    service_id = Column(Integer, ForeignKey("company_services.id", ondelete="CASCADE"), nullable=False, index=True)
    code = Column(String(40), nullable=False)
    name = Column(String(120), nullable=False)
    description = Column(Text, nullable=True)
    # Quote-based packages store NULL (no invented zero price); fixed packages
    # must carry a positive amount. Enforced in services/seed and by a DB check
    # constraint in the contact/quote migration.
    price_cents = Column(Integer, nullable=True)
    currency = Column(String(8), default="USD", nullable=False)
    features = Column(Text, nullable=True)
    deliverables = Column(Text, nullable=True)
    duration = Column(String(80), nullable=True)
    revisions = Column(String(80), nullable=True)
    requirements = Column(Text, nullable=True)
    terms = Column(Text, nullable=True)
    pricing_note = Column(String(200), nullable=True)
    is_quote_based = Column(Boolean, default=False, nullable=False)
    sort_order = Column(Integer, default=0, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    is_demo = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))


class CompanyPolicy(Base):
    """Public company policy or FAQ text (never internal knowledge documents)."""

    __tablename__ = "company_policies"
    __table_args__ = (
        UniqueConstraint('company_id', 'kind', 'title', name='_company_policy_title_uc'),
        {'extend_existing': True},
    )

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    company_id = Column(Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String(16), default="policy", nullable=False)  # policy, faq
    title = Column(String(160), nullable=False)
    content = Column(Text, nullable=False)
    is_public = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))


class CustomerCompanyRelationship(Base):
    """A customer's independently scoped relationship with one company."""

    __tablename__ = "customer_company_relationships"
    __table_args__ = (
        UniqueConstraint('customer_account_id', 'company_id', name='_customer_company_relationship_uc'),
        UniqueConstraint('company_id', 'customer_code', name='_company_customer_code_uc'),
        {'extend_existing': True},
    )

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    customer_account_id = Column(Integer, ForeignKey("customer_accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    company_id = Column(Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    # Company-scoped customer record (existing customers table).
    company_customer_id = Column(String, ForeignKey("customers.customer_id"), nullable=True, index=True)
    customer_code = Column(String(20), nullable=False, index=True)
    status = Column(String(16), default="active", nullable=False)
    # Set only after the signed-in owner explicitly verified the company code.
    # Having a relationship (and being shown its code) is a separate state.
    code_verified_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))


class CustomerPurchase(Base):
    """A purchased service/order for one company-customer relationship."""

    __tablename__ = "customer_purchases"
    __table_args__ = (
        UniqueConstraint('company_id', 'purchase_ref', name='_company_purchase_ref_uc'),
        {'extend_existing': True},
    )

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    company_id = Column(Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    customer_id = Column(String, ForeignKey("customers.customer_id"), nullable=False, index=True)
    package_id = Column(Integer, ForeignKey("company_packages.id", ondelete="SET NULL"), nullable=True, index=True)
    service_name = Column(String(160), nullable=False)
    purchase_ref = Column(String(40), nullable=False, index=True)
    amount_cents = Column(Integer, nullable=False)
    currency = Column(String(8), default="USD", nullable=False)
    status = Column(String(32), nullable=False)
    details = Column(Text, nullable=True)
    purchased_at = Column(DateTime, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))


class CustomerConversation(Base):
    """A private customer chat thread (general assistant or company support).

    A customer can own multiple independent conversations. The same table holds
    both general discovery chats (``company_id`` is NULL, ``assistant_type`` is
    ``general``) and company support chats (``company_id`` set,
    ``assistant_type`` is ``company_support``). Legacy rows created before
    multi-conversation support keep their company/relationship scope and are
    backfilled as ``company_support`` by migration a1b2c3d4e5f6.
    """

    __tablename__ = "customer_conversations"
    __table_args__ = (
        Index(
            'ix_customer_conversations_account_updated',
            'customer_account_id',
            'updated_at',
        ),
        Index(
            'ix_customer_conversations_account_type_updated',
            'customer_account_id',
            'assistant_type',
            'updated_at',
        ),
        Index(
            'ix_customer_conversations_account_company_updated',
            'customer_account_id',
            'company_id',
            'updated_at',
        ),
        {'extend_existing': True},
    )

    id = Column(String(36), primary_key=True)
    customer_account_id = Column(Integer, ForeignKey("customer_accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    company_id = Column(Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=True, index=True)
    relationship_id = Column(Integer, ForeignKey("customer_company_relationships.id", ondelete="CASCADE"), nullable=True, index=True)
    assistant_type = Column(String(32), nullable=False, default="company_support", server_default="company_support")
    title = Column(String(120), nullable=False, default="New Conversation", server_default="New Conversation")
    summary = Column(Text, nullable=True)
    status = Column(String(20), nullable=False, default="active", server_default="active")
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    updated_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
        onupdate=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
    )
    last_message_at = Column(DateTime, nullable=True)


class CustomerConversationMessage(Base):
    """A persisted chat message in a customer conversation."""

    __tablename__ = "customer_conversation_messages"
    __table_args__ = (
        Index('ix_customer_conversation_messages_conv_created', 'conversation_id', 'created_at'),
        Index('ix_customer_conversation_messages_conv_id', 'conversation_id', 'id'),
        {'extend_existing': True},
    )

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    conversation_id = Column(String(36), ForeignKey("customer_conversations.id", ondelete="CASCADE"), nullable=False, index=True)
    company_id = Column(Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=True, index=True)
    role = Column(String(16), nullable=False)  # user, assistant
    content = Column(Text, nullable=False)
    intent = Column(String(48), nullable=True)
    order_ref = Column(String(48), nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))


class CompanyTestimonial(Base):
    """Fictional demonstration testimonial for a public company profile."""

    __tablename__ = "company_testimonials"
    __table_args__ = (
        UniqueConstraint('company_id', 'title', name='_company_testimonial_title_uc'),
        {'extend_existing': True},
    )

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    company_id = Column(Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    author_name = Column(String(120), nullable=False)
    author_role = Column(String(120), nullable=True)
    title = Column(String(160), nullable=False)
    content = Column(Text, nullable=False)
    rating = Column(Integer, nullable=True)
    is_demo = Column(Boolean, default=True, nullable=False)
    is_public = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))


class CustomerOrder(Base):
    """A customer service order or quotation request scoped to one company.

    The legacy ``orders`` table serves the n8n product/order support context.
    Customer-portal service orders have their own lifecycle because they are
    owned by ``customer_accounts`` and reference the service catalogue.
    """

    __tablename__ = "customer_orders"
    __table_args__ = (
        UniqueConstraint('order_ref', name='_customer_order_ref_uc'),
        {'extend_existing': True},
    )

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    order_ref = Column(String(40), nullable=False, index=True)
    customer_account_id = Column(Integer, ForeignKey("customer_accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    company_id = Column(Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    relationship_id = Column(Integer, ForeignKey("customer_company_relationships.id", ondelete="SET NULL"), nullable=True, index=True)
    conversation_id = Column(String(36), ForeignKey("customer_conversations.id", ondelete="SET NULL"), nullable=True, index=True)
    status = Column(String(40), nullable=False, default="draft")
    currency = Column(String(8), nullable=False, default="USD")
    subtotal_cents = Column(Integer, nullable=False, default=0)
    total_cents = Column(Integer, nullable=False, default=0)
    requirements_json = Column(Text, nullable=True)
    customer_notes = Column(Text, nullable=True)
    internal_notes = Column(Text, nullable=True)
    quotation_ref = Column(String(40), nullable=True)
    quotation_amount_cents = Column(Integer, nullable=True)
    quotation_notes = Column(Text, nullable=True)
    quotation_sent_at = Column(DateTime, nullable=True)
    submitted_at = Column(DateTime, nullable=True)
    confirmed_at = Column(DateTime, nullable=True)
    cancelled_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None), onupdate=lambda: datetime.now(timezone.utc).replace(tzinfo=None))


class CustomerOrderItem(Base):
    __tablename__ = "customer_order_items"
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    order_id = Column(Integer, ForeignKey("customer_orders.id", ondelete="CASCADE"), nullable=False, index=True)
    company_id = Column(Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    service_id = Column(Integer, ForeignKey("company_services.id", ondelete="SET NULL"), nullable=True, index=True)
    package_id = Column(Integer, ForeignKey("company_packages.id", ondelete="SET NULL"), nullable=True, index=True)
    service_name = Column(String(160), nullable=False)
    package_name = Column(String(160), nullable=True)
    quantity = Column(Integer, nullable=False, default=1)
    unit_price_cents = Column(Integer, nullable=False, default=0)
    line_total_cents = Column(Integer, nullable=False, default=0)
    currency = Column(String(8), nullable=False, default="USD")
    duration = Column(String(80), nullable=True)
    features_json = Column(Text, nullable=True)
    deliverables_json = Column(Text, nullable=True)
    is_quote_based = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))


class CustomerOrderEvent(Base):
    __tablename__ = "customer_order_events"
    __table_args__ = (
        Index('ix_customer_order_events_order_created', 'order_id', 'created_at'),
        {'extend_existing': True},
    )

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    order_id = Column(Integer, ForeignKey("customer_orders.id", ondelete="CASCADE"), nullable=False, index=True)
    company_id = Column(Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    actor_type = Column(String(16), nullable=False)  # customer, staff, system
    actor_id = Column(Integer, nullable=True)
    event_type = Column(String(40), nullable=False)
    from_status = Column(String(40), nullable=True)
    to_status = Column(String(40), nullable=True)
    note = Column(Text, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
