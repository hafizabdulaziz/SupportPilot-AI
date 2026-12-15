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
}

export interface AgentConfigUpdateRequest {
  enabled: boolean;
  settings?: {
    handoff_enabled?: boolean;
  };
}
