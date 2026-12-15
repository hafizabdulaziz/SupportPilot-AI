import test from 'node:test';
import assert from 'node:assert/strict';
import {
  approveApproval,
  AutomationServiceError,
  canExecuteWorkflows,
  canManageAutomation,
  canReadAutomation,
  createWebhookEndpoint,
  deactivateWebhookEndpoint,
  disconnectIntegration,
  executeWorkflow,
  getExecution,
  listApprovals,
  listExecutions,
  listIntegrations,
  listWebhookEndpoints,
  listWorkflows,
  rejectApproval,
  retryExecution,
  revokeIntegrationCredential,
  setIntegrationCredential,
  testIntegration,
  updateIntegrationConfig,
  updateWebhookEndpoint,
  updateWorkflowConfig,
  validateWorkflow,
} from '../src/services/automationService.ts';
import { executeAgent } from '../src/services/agentService.ts';
import type { AuthorizedRequest } from '../src/services/n8nService.ts';
import type {
  AgentExecuteResponse,
  IntegrationListResponse,
  IntegrationOut,
  IntegrationTestResponse,
  WebhookEndpointListResponse,
  WebhookEndpointOut,
  WorkflowApprovalListResponse,
  WorkflowApprovalOut,
  WorkflowExecutionOut,
  WorkflowListResponse,
  WorkflowOut,
  WorkflowValidateResponse,
} from '../src/types.ts';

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

const INTEGRATION: IntegrationOut = {
  id: 'outbound_webhook',
  name: 'Outbound Webhook',
  description: 'Signed outbound webhook deliveries.',
  version: '1.0.0',
  capabilities: ['signed_delivery'],
  status: 'configured',
  enabled: true,
  configured: true,
  credential_required: true,
  credential_configured: true,
  credential_version: 1,
  config: { endpoint_url: 'https://hooks.internal.test/events' },
  config_fields: [
    {
      name: 'endpoint_url',
      label: 'Endpoint URL',
      input_type: 'url',
      required: true,
    },
  ],
};

const WORKFLOW: WorkflowOut = {
  id: 'send_webhook_notification',
  name: 'Send Webhook Notification',
  description: 'Sends a signed webhook after approval.',
  version: '1.0.0',
  category: 'notification',
  capabilities: ['webhook'],
  side_effect: 'external_notification',
  requires_approval: true,
  default_enabled: false,
  enabled: true,
  available: true,
  max_retries: 2,
  timeout_seconds: 5,
  input_contract: { type: 'object', additionalProperties: false },
  input_fields: [
    { name: 'event_type', label: 'Event type', input_type: 'text', required: true },
    { name: 'message', label: 'Message', input_type: 'textarea', required: true },
  ],
};

const EXECUTION: WorkflowExecutionOut = {
  execution_id: 'exec-1',
  correlation_id: 'corr-1',
  workflow_id: 'send_webhook_notification',
  workflow_version: '1.0.0',
  status: 'requires_approval',
  trigger_source: 'manual',
  side_effect: 'external_notification',
  requires_approval: true,
  approval_id: 'approval-1',
  actions_performed: false,
  attempt_count: 0,
  retry_count: 0,
  max_retries: 2,
  chain_depth: 0,
  result_summary: {},
};

const APPROVAL: WorkflowApprovalOut = {
  approval_id: 'approval-1',
  workflow_id: 'send_webhook_notification',
  execution_id: 'exec-1',
  status: 'pending',
  requested_by_user_id: 4,
};

const WEBHOOK: WebhookEndpointOut = {
  endpoint_id: 'ep-1',
  name: 'CRM events',
  is_active: true,
  secret_version: 1,
  secret_configured: true,
  inbound_path: '/api/webhooks/inbound/ep-1',
};

test('automation role capabilities match backend boundaries', () => {
  for (const role of ['owner', 'admin', 'agent', 'analyst']) {
    assert.equal(canReadAutomation(role), true);
  }
  assert.equal(canReadAutomation(undefined), false);
  assert.equal(canReadAutomation('guest'), false);

  assert.equal(canManageAutomation('owner'), true);
  assert.equal(canManageAutomation('admin'), true);
  assert.equal(canManageAutomation('agent'), false);
  assert.equal(canManageAutomation('analyst'), false);

  assert.equal(canExecuteWorkflows('owner'), true);
  assert.equal(canExecuteWorkflows('admin'), true);
  assert.equal(canExecuteWorkflows('agent'), true);
  assert.equal(canExecuteWorkflows('analyst'), false);
});

test('integration service lists, configures and tests without company ids or secrets', async () => {
  const testResult: IntegrationTestResponse = {
    connected: true,
    status: 'connected',
    duration_ms: 12,
    message: 'Connected.',
  };
  const { request, calls } = makeRequest<IntegrationListResponse | IntegrationOut | IntegrationTestResponse>(
    async (path, init) => {
      if (path === '/api/integrations') return { integrations: [INTEGRATION] };
      if (path.endsWith('/test')) return testResult;
      if (path.endsWith('/credential') && init?.method === 'DELETE') {
        return { ...INTEGRATION, credential_configured: false };
      }
      if (path.endsWith('/credential')) {
        return { ...INTEGRATION, credential_version: 2 };
      }
      if (path.endsWith('/disconnect')) {
        return { ...INTEGRATION, enabled: false, status: 'disabled' };
      }
      return { ...INTEGRATION, config: { endpoint_url: 'https://hooks.internal.test/v2' } };
    },
  );

  const integrations = await listIntegrations(request);
  assert.equal(integrations.length, 1);

  const updated = await updateIntegrationConfig(
    'outbound_webhook',
    { enabled: true, config: { endpoint_url: 'https://hooks.internal.test/v2' } },
    request,
  );
  assert.equal(updated.id, 'outbound_webhook');

  const rotated = await setIntegrationCredential(
    'outbound_webhook',
    '  rotated-signing-secret-123456  ',
    request,
  );
  assert.equal(rotated.credential_version, 2);
  const stored = JSON.parse(String(calls[2].init?.body));
  assert.equal(stored.secret, 'rotated-signing-secret-123456');

  await revokeIntegrationCredential('outbound_webhook', request);
  const tested = await testIntegration('outbound_webhook', request);
  assert.equal(tested.connected, true);
  const disconnected = await disconnectIntegration('outbound_webhook', request);
  assert.equal(disconnected.enabled, false);

  for (const call of calls) {
    assert.equal(call.path.includes('company_id'), false);
    if (call.init?.body) {
      const body = JSON.parse(String(call.init.body));
      assert.equal('company_id' in body, false);
    }
  }

  await assert.rejects(
    () => setIntegrationCredential('outbound_webhook', 'too-short', request),
    (error: unknown) =>
      error instanceof AutomationServiceError &&
      error.message.includes('at least 16 characters'),
  );
});

test('workflow service validates and executes with scoped endpoints and no raw secrets', async () => {
  const validateResult: WorkflowValidateResponse = {
    valid: true,
    errors: [],
    enabled: true,
    requires_approval: true,
  };
  const { request, calls } = makeRequest<
    WorkflowListResponse | WorkflowOut | WorkflowValidateResponse | WorkflowExecutionOut
  >(async (path, init) => {
    if (path === '/api/automation/workflows') return { workflows: [WORKFLOW] };
    if (path.endsWith('/validate')) return validateResult;
    if (path.endsWith('/execute')) return EXECUTION;
    if (path.endsWith('/retry')) return { ...EXECUTION, status: 'completed', actions_performed: true };
    if (init?.method === 'PUT') return { ...WORKFLOW, enabled: false };
    return EXECUTION;
  });

  const workflows = await listWorkflows(request);
  assert.equal(workflows.length, 1);
  assert.equal(workflows[0].requires_approval, true);

  const validated = await validateWorkflow(
    'send_webhook_notification',
    { event_type: 'support.escalation', message: 'VIP' },
    request,
  );
  assert.equal(validated.valid, true);

  const execution = await executeWorkflow(
    'send_webhook_notification',
    { event_type: 'support.escalation', message: 'VIP' },
    request,
  );
  assert.equal(execution.status, 'requires_approval');
  assert.equal(execution.actions_performed, false);
  assert.equal(execution.approval_id, 'approval-1');

  const toggled = await updateWorkflowConfig('send_webhook_notification', false, request);
  assert.equal(toggled.enabled, false);

  const retried = await retryExecution('exec-1', request);
  assert.equal(retried.status, 'completed');

  const body = JSON.parse(String(calls[1].init?.body));
  assert.deepEqual(body, {
    input: { event_type: 'support.escalation', message: 'VIP' },
  });
  for (const call of calls) {
    assert.equal(call.path.includes('company_id'), false);
  }
});

test('approval and execution history service keeps decisions explicit', async () => {
  const { request, calls } = makeRequest<
    | WorkflowApprovalListResponse
    | WorkflowExecutionOut[]
    | WorkflowExecutionOut
    | WorkflowExecutionOut
  >(async (path) => {
    if (path.startsWith('/api/automation/approvals?')) return { approvals: [APPROVAL] };
    if (path === '/api/automation/executions?limit=25') return [EXECUTION];
    if (path.includes('/approve')) return { ...EXECUTION, status: 'completed', actions_performed: true };
    if (path.includes('/reject')) return { ...EXECUTION, status: 'rejected', actions_performed: false };
    return { ...EXECUTION, audit: [] } as unknown as WorkflowExecutionOut;
  });

  const pending = await listApprovals(request, 'pending');
  assert.equal(pending.length, 1);
  assert.equal(pending[0].status, 'pending');

  const approved = await approveApproval('approval-1', '  looks good  ', request);
  assert.equal(approved.status, 'completed');
  assert.deepEqual(JSON.parse(String(calls[1].init?.body)), { reason: 'looks good' });

  const rejected = await rejectApproval('approval-1', undefined, request);
  assert.equal(rejected.status, 'rejected');
  assert.deepEqual(JSON.parse(String(calls[2].init?.body)), {});

  const executions = await listExecutions(request);
  assert.equal(calls[3].path, '/api/automation/executions?limit=25');
  assert.equal(executions[0].status, 'requires_approval');

  await getExecution('exec-1', request);
  assert.equal(calls[4].path, '/api/automation/executions/exec-1');
});

test('webhook management service stores no secret in list responses and validates locally', async () => {
  const { request, calls } = makeRequest<
    WebhookEndpointListResponse | WebhookEndpointOut
  >(async (path, init) => {
    if (path === '/api/webhooks/endpoints' && (!init || init.method === 'GET')) {
      return { endpoints: [WEBHOOK] };
    }
    if (init?.method === 'DELETE') {
      return { ...WEBHOOK, is_active: false, secret_configured: false };
    }
    if (init?.method === 'PUT') {
      return { ...WEBHOOK, secret_version: 2 };
    }
    return WEBHOOK;
  });

  const endpoints = await listWebhookEndpoints(request);
  assert.equal(endpoints.length, 1);
  assert.equal(endpoints[0].secret_configured, true);
  assert.equal('signing_secret' in endpoints[0], false);

  const created = await createWebhookEndpoint(' CRM events ', 'inbound-signing-secret-123456', request);
  assert.equal(created.inbound_path, '/api/webhooks/inbound/ep-1');
  assert.deepEqual(JSON.parse(String(calls[1].init?.body)), {
    name: 'CRM events',
    signing_secret: 'inbound-signing-secret-123456',
  });

  const rotated = await updateWebhookEndpoint(
    'ep-1',
    { signing_secret: 'rotated-inbound-secret-123456' },
    request,
  );
  assert.equal(rotated.secret_version, 2);

  const deactivated = await deactivateWebhookEndpoint('ep-1', request);
  assert.equal(deactivated.is_active, false);
  assert.equal(calls[3].path, '/api/webhooks/endpoints/ep-1');
  assert.equal(calls[3].init?.method, 'DELETE');

  await assert.rejects(
    () => createWebhookEndpoint('', 'inbound-signing-secret-123456', request),
    (error: unknown) =>
      error instanceof AutomationServiceError && error.message.includes('name is required'),
  );
  await assert.rejects(
    () => createWebhookEndpoint('name', 'short', request),
    (error: unknown) =>
      error instanceof AutomationServiceError &&
      error.message.includes('at least 16 characters'),
  );
});

test('agent execution forwards explicit automation request and maps actions honestly', async () => {
  const response: AgentExecuteResponse = {
    success: true,
    status: 'completed',
    execution_id: 'agent-exec-1',
    request_id: 'req-1',
    agent_id: 'customer_support',
    category: 'general_support',
    response: 'Automation requires approval.',
    context_type: 'faq',
    requires_human_review: true,
    actions_performed: false,
    fallback_used: false,
    handoff_count: 0,
    tools_used: ['search_faqs', 'run_automation_workflow'],
    duration_ms: 15,
    automation_actions: [
      {
        workflow_id: 'send_webhook_notification',
        execution_id: 'exec-1',
        status: 'requires_approval',
        requires_approval: true,
        approval_id: 'approval-1',
      },
    ],
  };
  const { request, calls } = makeRequest<AgentExecuteResponse>(async () => response);
  const result = await executeAgent(
    {
      message: 'Escalate to on-call',
      agent_id: 'customer_support',
      automation: {
        workflow_id: 'send_webhook_notification',
        input: { event_type: 'support.escalation', message: 'VIP' },
      },
    },
    request,
  );
  const sent = JSON.parse(String(calls[0].init?.body));
  assert.deepEqual(sent.automation, {
    workflow_id: 'send_webhook_notification',
    input: { event_type: 'support.escalation', message: 'VIP' },
  });
  assert.equal('company_id' in sent, false);
  assert.equal(result.actions_performed, false);
  assert.equal(result.automation_actions?.length, 1);
  assert.equal(result.automation_actions?.[0].status, 'requires_approval');
  assert.equal(result.automation_actions?.[0].approval_id, 'approval-1');
});
