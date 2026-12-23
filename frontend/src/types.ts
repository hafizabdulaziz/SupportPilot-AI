export interface Message {
  id: string;
  sender: 'user' | 'assistant';
  text: string;
  timestamp: Date;
  status?: 'sending' | 'sent' | 'error';
  category?: string;
  contextType?: string;
  context?: Record<string, any>;
  requiresHumanReview?: boolean;
  agentId?: string;
  agentName?: string;
  toolsUsed?: string[];
  fallbackUsed?: boolean;
  handoffCount?: number;
  executionId?: string;
  sources?: KnowledgeSource[];
  groundingStatus?: string;
}

export interface Conversation {
  id: string;
  title: string;
  messages: Message[];
  updatedAt: Date;
  customerId?: string;
  orderId?: string;
}

export interface WebhookRequestPayload {
  category: string;
  customer_message: string;
  customer_id?: string;
  order_id?: string;
}

/** Response contract of the authenticated FastAPI support gateway. */
export interface ClientSupportResponse {
  success: boolean;
  category: string;
  response: string;
  context_type?: string | null;
  requires_human_review?: boolean;
}

export interface WebhookResponsePayload {
  success?: boolean;
  category?: string;
  context_type?: string;
  context?: Record<string, any>;
  assistant_instructions?: string;
  requires_human_review?: boolean;
  response?: string; // Fallback text property if webhook returns direct text
  message?: string;
}

/** Phase 6 AI Agent Platform contracts (backend/app/schemas.py). */
export interface AgentToolSummary {
  name: string;
  description: string;
  version: string;
}

export interface AgentOut {
  id: string;
  name: string;
  description: string;
  version: string;
  status: string;
  capabilities: string[];
  supported_categories: string[];
  tools: AgentToolSummary[];
  input_contract: Record<string, any>;
  output_contract: Record<string, any>;
  enabled: boolean;
  available: boolean;
  settings: {
    handoff_enabled?: boolean;
    knowledge_enabled?: boolean;
    [key: string]: unknown;
  };
  updated_at?: string | null;
}

export interface AgentListResponse {
  agents: AgentOut[];
}

export interface AgentAutomationRequest {
  workflow_id: string;
  input: Record<string, unknown>;
}

export interface AgentAutomationActionOut {
  workflow_id: string;
  execution_id?: string | null;
  status: string;
  requires_approval: boolean;
  approval_id?: string | null;
  error_code?: string | null;
}

export interface AgentExecutionOut {
  execution_id: string;
  request_id: string;
  status: string;
  success?: boolean | null;
  agent_id?: string | null;
  requested_agent_id?: string | null;
  category?: string | null;
  context_type?: string | null;
  requires_human_review: boolean;
  actions_performed: boolean;
  fallback_used: boolean;
  handoff_count: number;
  tools_used: string[];
  error_code?: string | null;
  duration_ms?: number | null;
  created_at?: string | null;
  completed_at?: string | null;
}

export interface AgentExecuteRequest {
  message: string;
  category?: string;
  agent_id?: string;
  customer_id?: string;
  order_id?: string;
  automation?: AgentAutomationRequest;
  conversation_id?: string;
}

/** Phase 7 source citation returned with grounded agent responses. */
export interface KnowledgeSource {
  knowledge_base_id: number;
  knowledge_base_name: string;
  document_id: number;
  filename: string;
  page_number?: number | null;
  chunk_index: number;
  section?: string | null;
  score: number;
  snippet: string;
}

export interface AgentExecuteResponse {  success: boolean;
  status: string;
  execution_id: string;
  request_id: string;
  agent_id: string;
  category: string;
  response: string;
  context_type?: string | null;
  requires_human_review: boolean;
  actions_performed: boolean;
  fallback_used: boolean;
  handoff_count: number;
  tools_used: string[];
  duration_ms: number;
  sources?: KnowledgeSource[];
  grounding_status?: string;
  automation_actions?: AgentAutomationActionOut[];
  conversation_id?: string | null;
}

export interface AgentConfigUpdateRequest {
  enabled: boolean;
  settings?: {
    handoff_enabled?: boolean;
    knowledge_enabled?: boolean;
  };
}

/** Phase 7 Knowledge Base & RAG contracts (backend/app/schemas.py). */
export interface KnowledgeBaseOut {
  id: number;
  name: string;
  description?: string | null;
  is_enabled: boolean;
  is_archived: boolean;
  document_count: number;
  ready_document_count: number;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface KnowledgeBaseListResponse {
  knowledge_bases: KnowledgeBaseOut[];
}

export interface KnowledgeBaseCreateRequest {
  name: string;
  description?: string;
}

export interface KnowledgeBaseUpdateRequest {
  name?: string;
  description?: string | null;
  is_enabled?: boolean;
}

export interface KnowledgeDocumentOut {
  id: number;
  knowledge_base_id: number;
  filename: string;
  content_type?: string | null;
  file_size: number;
  status: string;
  error_code?: string | null;
  error_message?: string | null;
  page_count: number;
  chunk_count: number;
  embedding_provider?: string | null;
  embedding_model?: string | null;
  embedding_dimension?: number | null;
  created_at?: string | null;
  updated_at?: string | null;
  processed_at?: string | null;
}

export interface KnowledgeDocumentListResponse {
  documents: KnowledgeDocumentOut[];
}

export interface KnowledgeSearchRequest {
  query: string;
  knowledge_base_ids?: number[];
  top_k?: number;
  min_score?: number;
}

export interface KnowledgeSearchResult {
  chunk_id: number;
  document_id: number;
  knowledge_base_id: number;
  knowledge_base_name: string;
  filename: string;
  page_number?: number | null;
  chunk_index: number;
  section?: string | null;
  score: number;
  content: string;
}

export interface KnowledgeSearchResponse {
  query: string;
  status: string;
  knowledge_used: boolean;
  results: KnowledgeSearchResult[];
  total: number;
  embedding_provider?: string | null;
  embedding_model?: string | null;
  embedding_dimension?: number | null;
}

/** Phase 8 Automation, Integrations & Workflow Platform contracts. */
export interface IntegrationConfigFieldOut {
  name: string;
  label: string;
  input_type: string;
  required: boolean;
  placeholder?: string | null;
  help_text?: string | null;
}

export interface IntegrationOut {
  id: string;
  name: string;
  description: string;
  version: string;
  capabilities: string[];
  status: string;
  enabled: boolean;
  configured: boolean;
  credential_required: boolean;
  credential_configured: boolean;
  credential_version?: number | null;
  config: Record<string, unknown>;
  config_fields: IntegrationConfigFieldOut[];
  last_test_status?: string | null;
  last_test_error_code?: string | null;
  last_test_duration_ms?: number | null;
  last_tested_at?: string | null;
  updated_at?: string | null;
}

export interface IntegrationListResponse {
  integrations: IntegrationOut[];
}

export interface IntegrationTestResponse {
  connected: boolean;
  status: string;
  error_code?: string | null;
  duration_ms: number;
  message: string;
}

export interface WorkflowInputFieldOut {
  name: string;
  label: string;
  input_type: string;
  required: boolean;
  placeholder?: string | null;
  help_text?: string | null;
}

export interface WorkflowOut {
  id: string;
  name: string;
  description: string;
  version: string;
  category: string;
  capabilities: string[];
  side_effect: string;
  requires_approval: boolean;
  default_enabled: boolean;
  enabled: boolean;
  available: boolean;
  max_retries: number;
  timeout_seconds: number;
  input_contract: Record<string, any>;
  input_fields: WorkflowInputFieldOut[];
  updated_at?: string | null;
}

export interface WorkflowListResponse {
  workflows: WorkflowOut[];
}

export interface WorkflowValidateResponse {
  valid: boolean;
  errors: string[];
  enabled: boolean;
  requires_approval: boolean;
}

export interface AutomationAuditEventOut {
  user_id?: number | null;
  action: string;
  status?: string | null;
  metadata: Record<string, any>;
  created_at?: string | null;
}

export interface WorkflowExecutionOut {
  execution_id: string;
  correlation_id: string;
  workflow_id: string;
  workflow_version: string;
  status: string;
  trigger_source: string;
  side_effect: string;
  requires_approval: boolean;
  approval_id?: string | null;
  approved_by_user_id?: number | null;
  actions_performed: boolean;
  attempt_count: number;
  retry_count: number;
  max_retries: number;
  parent_execution_id?: string | null;
  chain_depth: number;
  result_summary: Record<string, any>;
  error_code?: string | null;
  error_message?: string | null;
  duration_ms?: number | null;
  created_at?: string | null;
  accepted_at?: string | null;
  started_at?: string | null;
  completed_at?: string | null;
}

export interface WorkflowExecutionDetailOut extends WorkflowExecutionOut {
  audit: AutomationAuditEventOut[];
}

export interface WorkflowApprovalOut {
  approval_id: string;
  workflow_id: string;
  execution_id: string;
  status: string;
  requested_by_user_id: number;
  decided_by_user_id?: number | null;
  decision_reason?: string | null;
  created_at?: string | null;
  expires_at?: string | null;
  decided_at?: string | null;
}

export interface WorkflowApprovalListResponse {
  approvals: WorkflowApprovalOut[];
}

export interface WebhookEndpointOut {
  endpoint_id: string;
  name: string;
  is_active: boolean;
  secret_version: number;
  secret_configured: boolean;
  inbound_path: string;
  created_at?: string | null;
  updated_at?: string | null;
  revoked_at?: string | null;
}

export interface WebhookEndpointListResponse {
  endpoints: WebhookEndpointOut[];
}

/** Phase 9 Company Administration & Operations Dashboard contracts. */
export interface CompanyProfile {
  id: number;
  name: string;
  slug: string;
  status: string;
  created_at?: string | null;
  updated_at?: string | null;
  my_membership_id: number;
  my_role: string;
  my_membership_status: string;
  member_count: number;
  /** Whether the company has an employee access code (the code is never returned). */
  access_code_configured?: boolean;
}

export interface CompanyProfileUpdateRequest {
  name?: string;
  slug?: string;
}

export interface CompanyMember {
  membership_id: number;
  user_id: number;
  email: string;
  role: string;
  status: string;
  is_self: boolean;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface CompanyMemberListResponse {
  members: CompanyMember[];
}

export interface CompanyMemberInviteRequest {
  email: string;
  role: 'admin' | 'agent' | 'analyst';
}

export interface CompanyMemberUpdateRequest {
  role?: 'owner' | 'admin' | 'agent' | 'analyst';
  status?: 'active' | 'suspended' | 'revoked';
}

export interface CompanyInvitation {
  membership_id: number;
  company_id: number;
  company_name: string;
  role: string;
  status: string;
  invited_at?: string | null;
}

export interface CompanyInvitationListResponse {
  invitations: CompanyInvitation[];
}

export interface ActivityEvent {
  id: string;
  source: string;
  type: string;
  action: string;
  status?: string | null;
  resource_type?: string | null;
  resource_id?: string | null;
  actor_user_id?: number | null;
  actor_email?: string | null;
  summary: string;
  created_at: string;
}

export interface ActivityListResponse {
  events: ActivityEvent[];
  limit: number;
  offset: number;
  has_more: boolean;
}

export interface DashboardTeamMetrics {
  total_members: number;
  active_members: number;
  pending_invites: number;
  active_owners: number;
}

export interface DashboardAgentMetrics {
  total_executions: number;
  completed: number;
  failed: number;
  timed_out: number;
  running: number;
  requires_human_review: number;
  /** Mean duration of completed executions in the window, when recorded. */
  average_duration_ms?: number | null;
  last_execution_at?: string | null;
}

export interface DashboardWorkflowMetrics {
  total_executions: number;
  completed: number;
  failed: number;
  timed_out: number;
  rejected: number;
  requires_approval: number;
  pending_approvals: number;
}

export interface DashboardKnowledgeMetrics {
  knowledge_bases: number;
  documents: number;
  documents_completed: number;
  documents_processing: number;
  documents_failed: number;
  chunks: number;
  retrievals: number;
}

export interface DashboardWebhookMetrics {
  active_endpoints: number;
  deliveries_received: number;
}

export interface DashboardIntegrationHealth {
  id: string;
  name: string;
  status: string;
  enabled: boolean;
  credential_configured: boolean;
  last_test_status?: string | null;
  last_test_error_code?: string | null;
  last_tested_at?: string | null;
}

export interface DashboardUnavailableMetric {
  key: string;
  reason: string;
}

export interface DashboardSummary {
  generated_at: string;
  window_days: number;
  team: DashboardTeamMetrics;
  agents: DashboardAgentMetrics;
  workflows: DashboardWorkflowMetrics;
  knowledge: DashboardKnowledgeMetrics;
  integrations: DashboardIntegrationHealth[];
  webhooks: DashboardWebhookMetrics;
  recent_activity: ActivityEvent[];
  unavailable_metrics: DashboardUnavailableMetric[];
}

export interface AnalyticsPoint {
  date: string;
  agent_executions: number;
  agent_failures: number;
  workflow_executions: number;
  workflow_failures: number;
  knowledge_retrievals: number;
  approvals_requested: number;
}

export interface DashboardAnalytics {
  window_days: number;
  points: AnalyticsPoint[];
}

/** Real LLM provider status (safe metadata only; never the provider URL). */
export interface AIProviderStatus {
  provider: string;
  available: boolean;
  model: string | null;
  installed_models: string[];
  error_code?: string | null;
  detail?: string;
}

/** Server-persisted conversation memory. */
export interface ConversationOut {
  id: string;
  title: string;
  created_at?: string | null;
  updated_at?: string | null;
  message_count: number;
  last_message_preview?: string | null;
}

export interface ConversationListResponse {
  conversations: ConversationOut[];
  has_more: boolean;
}

export interface ConversationMessageOut {
  id: number;
  role: 'user' | 'assistant';
  content: string;
  agent_id?: string | null;
  execution_id?: string | null;
  created_at?: string | null;
}

export interface ConversationDetailOut extends ConversationOut {
  messages: ConversationMessageOut[];
}

export interface UserMemoryOut {
  id: number;
  key: string;
  value: string;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface UserMemoryListResponse {
  memories: UserMemoryOut[];
}

export interface ProfileMembership {
  id: number;
  user_id: number;
  company_id: number;
  company_name?: string | null;
  role: string;
  status: string;
}

export interface ProfileOut {
  user_id: number;
  email: string;
  display_name?: string | null;
  has_avatar: boolean;
  avatar_updated_at?: string | null;
  is_active: boolean;
  created_at?: string | null;
  company_id: number;
  company_name: string;
  role: string;
  memberships: ProfileMembership[];
}

export interface PasswordChangeResponse {
  success: boolean;
  sessions_revoked: boolean;
}

/** Secure, single-use company access invitation. */
export interface AccessInvitationOut {
  id: number;
  company_id: number;
  company_name: string;
  email: string;
  role: string;
  status: string;
  created_at?: string | null;
  expires_at?: string | null;
  accepted_at?: string | null;
  invite_token?: string;
}

export interface AccessInvitationListResponse {
  invitations: AccessInvitationOut[];
}

export interface AccessInvitationPublicOut {
  company_name: string;
  role: string;
  email_hint: string;
  expires_at?: string | null;
  requires_registration: boolean;
}

export interface InvitationRegistrationResponse {
  success: boolean;
  email: string;
  company_id: number;
  company_name: string;
}

export interface InvitationAcceptanceResponse {
  membership_id: number;
  company_id: number;
  company_name: string;
  role: string;
  status: string;
}
