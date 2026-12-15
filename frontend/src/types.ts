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

export interface AgentExecuteRequest {
  message: string;
  category?: string;
  agent_id?: string;
  customer_id?: string;
  order_id?: string;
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

export interface AgentExecuteResponse {
  success: boolean;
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
