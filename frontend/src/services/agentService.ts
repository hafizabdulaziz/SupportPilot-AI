import type {
  AgentConfigUpdateRequest,
  AgentExecuteRequest,
  AgentExecuteResponse,
  AgentExecutionOut,
  AgentListResponse,
  AgentOut,
} from '../types.ts';
import type { AuthorizedRequest } from './n8nService.ts';

export class AgentServiceError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'AgentServiceError';
  }
}

/** Roles allowed to change per-company agent configuration (backend enforced too). */
export function canConfigureAgents(role: string | undefined | null): boolean {
  return role === 'owner' || role === 'admin';
}

/** Roles allowed to execute agents; analysts keep read-only visibility. */
export function canExecuteAgents(role: string | undefined | null): boolean {
  return role === 'owner' || role === 'admin' || role === 'agent';
}

function toServiceError(error: unknown, fallback: string): AgentServiceError {
  if (error instanceof AgentServiceError) return error;
  if (error instanceof Error && error.message) return new AgentServiceError(error.message);
  return new AgentServiceError(fallback);
}

/** Lists agents with the authenticated company's availability configuration. */
export async function listAgents(
  request: AuthorizedRequest,
  options: { availableOnly?: boolean } = {},
): Promise<AgentOut[]> {
  try {
    const query = options.availableOnly ? '?available_only=true' : '';
    const data = await request<AgentListResponse>(`/api/agents${query}`, {
      method: 'GET',
    });
    return Array.isArray(data.agents) ? data.agents : [];
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not load support agents.');
  }
}

/**
 * Executes an agent request through the authenticated FastAPI platform.
 * Company context always comes from the backend session; the browser never
 * sends a company_id.
 */
export async function executeAgent(
  payload: AgentExecuteRequest,
  request: AuthorizedRequest,
): Promise<AgentExecuteResponse> {
  const body: AgentExecuteRequest = { message: payload.message };
  if (payload.category) body.category = payload.category;
  if (payload.agent_id) body.agent_id = payload.agent_id;
  if (payload.order_id) body.order_id = payload.order_id;
  if (payload.customer_id) body.customer_id = payload.customer_id;
  if (payload.conversation_id) body.conversation_id = payload.conversation_id;
  if (payload.automation && payload.automation.workflow_id) {
    body.automation = {
      workflow_id: payload.automation.workflow_id,
      input: payload.automation.input || {},
    };
  }

  try {
    const data = await request<AgentExecuteResponse>('/api/agents/execute', {
      method: 'POST',
      body: JSON.stringify(body),
    });
    const reply = typeof data?.response === 'string' ? data.response.trim() : '';
    if (!reply) {
      throw new AgentServiceError(
        'The support agent returned an empty response. Please try again.',
      );
    }
    return {
      ...data,
      response: data.response,
      tools_used: Array.isArray(data.tools_used) ? data.tools_used : [],
      fallback_used: Boolean(data.fallback_used),
      requires_human_review: Boolean(data.requires_human_review),
      actions_performed: Boolean(data.actions_performed),
      handoff_count: Number(data.handoff_count || 0),
      sources: Array.isArray(data.sources) ? data.sources : [],
      grounding_status:
        typeof data.grounding_status === 'string' && data.grounding_status
          ? data.grounding_status
          : 'tool_only',
      automation_actions: Array.isArray(data.automation_actions)
        ? data.automation_actions
        : [],
    };
  } catch (error: unknown) {
    throw toServiceError(
      error,
      'Failed to communicate with the support agent platform. Please try again.',
    );
  }
}

/** Updates one agent's enabled state and safe settings for the current company. */
export async function updateAgentConfig(
  agentId: string,
  payload: AgentConfigUpdateRequest,
  request: AuthorizedRequest,
): Promise<AgentOut> {
  const settings: { handoff_enabled?: boolean; knowledge_enabled?: boolean } = {
    handoff_enabled: payload.settings?.handoff_enabled ?? true,
  };
  if (payload.settings?.knowledge_enabled !== undefined) {
    settings.knowledge_enabled = payload.settings.knowledge_enabled;
  }
  const body: AgentConfigUpdateRequest = {
    enabled: payload.enabled,
    settings,
  };
  try {
    return await request<AgentOut>(
      `/api/agents/${encodeURIComponent(agentId)}/config`,
      {
        method: 'PUT',
        body: JSON.stringify(body),
      },
    );
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not update agent configuration.');
  }
}

/**
 * Recent agent executions for the authenticated company. The backend scopes
 * rows to the session company; the browser never sends a company id.
 */
export async function listAgentExecutions(
  request: AuthorizedRequest,
  limit = 20,
): Promise<AgentExecutionOut[]> {
  const bounded = Math.min(100, Math.max(1, Math.trunc(limit)));
  try {
    const data = await request<AgentExecutionOut[]>(
      `/api/agents/executions?limit=${bounded}`,
      { method: 'GET' },
    );
    return Array.isArray(data) ? data : [];
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not load agent execution history.');
  }
}
