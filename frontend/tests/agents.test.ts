import test from 'node:test';
import assert from 'node:assert/strict';
import {
  AgentServiceError,
  canConfigureAgents,
  canExecuteAgents,
  executeAgent,
  listAgents,
  updateAgentConfig,
} from '../src/services/agentService.ts';
import type { AuthorizedRequest } from '../src/services/n8nService.ts';
import type { AgentExecuteResponse, AgentListResponse, AgentOut } from '../src/types.ts';

function makeRequest<T>(
  responder: (path: string, init?: RequestInit) => Promise<T>,
): { request: AuthorizedRequest; calls: { path: string; init?: RequestInit }[] } {
  const calls: { path: string; init?: RequestInit }[] = [];
  const request = (async (path: string, init?: RequestInit) => {
    calls.push({ path, init });
    return await responder(path, init);
  }) as AuthorizedRequest;
  return { request, calls };
}

const ORDER_AGENT: AgentOut = {
  id: 'order_support',
  name: 'Order Support Agent',
  description: 'Verifies and explains order status.',
  version: '1.0.0',
  status: 'active',
  capabilities: ['order_lookup'],
  supported_categories: ['order_issue'],
  tools: [{ name: 'lookup_order', description: 'Looks up orders.', version: '1.0.0' }],
  input_contract: { fields: { message: { type: 'string' } } },
  output_contract: { fields: { actions_performed: 'boolean' } },
  enabled: true,
  available: true,
  settings: { handoff_enabled: true },
};

const EXECUTION_RESPONSE: AgentExecuteResponse = {
  success: true,
  status: 'completed',
  execution_id: 'exec-1',
  request_id: 'req-1',
  agent_id: 'order_support',
  category: 'order_issue',
  response: 'Order ORD-1042 is processing.',
  context_type: 'order_details',
  requires_human_review: false,
  actions_performed: false,
  fallback_used: false,
  handoff_count: 0,
  tools_used: ['lookup_order'],
  duration_ms: 12,
};

test('agent list uses the authenticated FastAPI agent platform endpoint', async () => {
  const { request, calls } = makeRequest<AgentListResponse>(async () => ({
    agents: [ORDER_AGENT],
  }));

  const all = await listAgents(request);
  const available = await listAgents(request, { availableOnly: true });

  assert.equal(calls.length, 2);
  assert.equal(calls[0].path, '/api/agents');
  assert.equal(calls[0].init?.method, 'GET');
  assert.equal(calls[1].path, '/api/agents?available_only=true');
  assert.equal(all.length, 1);
  assert.equal(all[0].id, 'order_support');
  assert.equal(available[0].available, true);
});

test('agent execution posts safe payloads and never supplies a company id', async () => {
  const { request, calls } = makeRequest<AgentExecuteResponse>(async () => ({
    ...EXECUTION_RESPONSE,
  }));

  const result = await executeAgent(
    {
      message: 'Where is my order?',
      order_id: 'ORD-1042',
      agent_id: 'order_support',
    },
    request,
  );

  assert.equal(calls.length, 1);
  const call = calls[0];
  assert.equal(call.path, '/api/agents/execute');
  assert.equal(call.init?.method, 'POST');
  const body = JSON.parse(String(call.init?.body));
  assert.equal(body.message, 'Where is my order?');
  assert.equal(body.order_id, 'ORD-1042');
  assert.equal(body.agent_id, 'order_support');
  // Company identity is always derived from the backend session.
  assert.equal('company_id' in body, false);
  assert.equal('customer_id' in body, false);
  assert.equal('category' in body, false);
  assert.equal(result.agent_id, 'order_support');
  assert.equal(result.response, 'Order ORD-1042 is processing.');
  assert.deepEqual(result.tools_used, ['lookup_order']);
  assert.equal(result.actions_performed, false);
});

test('auto-routed agent execution omits agent_id and keeps safe defaults', async () => {
  const { request, calls } = makeRequest<AgentExecuteResponse>(async () => ({
    ...EXECUTION_RESPONSE,
    tools_used: undefined as unknown as string[],
  }));

  const result = await executeAgent({ message: 'Hello there' }, request);

  const body = JSON.parse(String(calls[0].init?.body));
  assert.equal(body.message, 'Hello there');
  assert.equal('agent_id' in body, false);
  assert.equal('order_id' in body, false);
  assert.equal(result.response, 'Order ORD-1042 is processing.');
  assert.deepEqual(result.tools_used, []);
  assert.equal(result.fallback_used, false);
});

test('agent execution never fabricates a reply when the response is missing or blank', async () => {
  for (const response of ['', '   ', undefined as unknown as string]) {
    const { request } = makeRequest<AgentExecuteResponse>(async () => ({
      ...EXECUTION_RESPONSE,
      response,
    }));

    await assert.rejects(
      () => executeAgent({ message: 'Hello there' }, request),
      (error: unknown) =>
        error instanceof AgentServiceError &&
        error.message ===
          'The support agent returned an empty response. Please try again.',
    );
  }
});

test('agent service wraps backend errors in safe service errors', async () => {
  const { request } = makeRequest(async () => {
    throw new Error('Agent request timed out. Please try again later.');
  });

  await assert.rejects(
    () => executeAgent({ message: 'Hello' }, request),
    (error: unknown) =>
      error instanceof AgentServiceError &&
      error.message === 'Agent request timed out. Please try again later.',
  );

  await assert.rejects(
    () => listAgents(request),
    (error: unknown) => error instanceof AgentServiceError,
  );
});

test('agent execution surfaces knowledge sources and grounding status', async () => {
  const source = {
    knowledge_base_id: 7,
    knowledge_base_name: 'Policies',
    document_id: 21,
    filename: 'policy.txt',
    page_number: 2,
    chunk_index: 1,
    section: 'Returns',
    score: 0.81,
    snippet: 'Refunds are processed within 30 days.',
  };
  const { request } = makeRequest<AgentExecuteResponse>(async () => ({
    ...EXECUTION_RESPONSE,
    sources: [source],
    grounding_status: 'knowledge_grounded',
  }));

  const result = await executeAgent({ message: 'What is the refund policy?' }, request);
  assert.equal(result.grounding_status, 'knowledge_grounded');
  assert.equal(result.sources?.length, 1);
  assert.equal(result.sources?.[0].filename, 'policy.txt');
  assert.equal(result.sources?.[0].knowledge_base_name, 'Policies');

  const { request: emptyRequest } = makeRequest<AgentExecuteResponse>(async () => ({
    ...EXECUTION_RESPONSE,
    sources: undefined,
    grounding_status: undefined,
  }));
  const fallback = await executeAgent({ message: 'Hello' }, emptyRequest);
  assert.deepEqual(fallback.sources, []);
  assert.equal(fallback.grounding_status, 'tool_only');
});

test('agent configuration can include the knowledge retrieval toggle', async () => {
  const { request, calls } = makeRequest<AgentOut>(async () => ({
    ...ORDER_AGENT,
    settings: { handoff_enabled: true, knowledge_enabled: false },
  }));

  const updated = await updateAgentConfig(
    'order_support',
    { enabled: true, settings: { handoff_enabled: true, knowledge_enabled: false } },
    request,
  );

  const body = JSON.parse(String(calls[0].init?.body));
  assert.deepEqual(body, {
    enabled: true,
    settings: { handoff_enabled: true, knowledge_enabled: false },
  });
  assert.equal('company_id' in body, false);
  assert.equal(updated.settings.knowledge_enabled, false);
});

test('agent configuration updates use PUT and path-scoped agent id', async () => {
  const { request, calls } = makeRequest<AgentOut>(async () => ({
    ...ORDER_AGENT,
    enabled: false,
    available: false,
    settings: { handoff_enabled: false },
  }));

  const updated = await updateAgentConfig(
    'order_support',
    { enabled: false, settings: { handoff_enabled: false } },
    request,
  );

  assert.equal(calls.length, 1);
  assert.equal(calls[0].path, '/api/agents/order_support/config');
  assert.equal(calls[0].init?.method, 'PUT');
  const body = JSON.parse(String(calls[0].init?.body));
  assert.deepEqual(body, {
    enabled: false,
    settings: { handoff_enabled: false },
  });
  assert.equal('company_id' in body, false);
  assert.equal(updated.enabled, false);
  assert.equal(updated.settings.handoff_enabled, false);
});

test('role capabilities match backend authorization boundaries', () => {
  assert.equal(canConfigureAgents('owner'), true);
  assert.equal(canConfigureAgents('admin'), true);
  assert.equal(canConfigureAgents('agent'), false);
  assert.equal(canConfigureAgents('analyst'), false);
  assert.equal(canConfigureAgents(undefined), false);

  assert.equal(canExecuteAgents('owner'), true);
  assert.equal(canExecuteAgents('admin'), true);
  assert.equal(canExecuteAgents('agent'), true);
  assert.equal(canExecuteAgents('analyst'), false);
  assert.equal(canExecuteAgents(undefined), false);
});
