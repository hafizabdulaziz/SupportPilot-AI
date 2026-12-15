import type {
  IntegrationListResponse,
  IntegrationOut,
  IntegrationTestResponse,
  WebhookEndpointListResponse,
  WebhookEndpointOut,
  WorkflowApprovalListResponse,
  WorkflowApprovalOut,
  WorkflowExecutionDetailOut,
  WorkflowExecutionOut,
  WorkflowListResponse,
  WorkflowOut,
  WorkflowValidateResponse,
} from '../types.ts';
import type { AuthorizedRequest } from './n8nService.ts';

export class AutomationServiceError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'AutomationServiceError';
  }
}

/** All authenticated roles may read integrations, workflows and history. */
export function canReadAutomation(role: string | undefined | null): boolean {
  return role === 'owner' || role === 'admin' || role === 'agent' || role === 'analyst';
}

/** Integration configuration, workflow toggles, approvals and webhooks. */
export function canManageAutomation(role: string | undefined | null): boolean {
  return role === 'owner' || role === 'admin';
}

/** Roles allowed to execute workflows (sensitives still need approval). */
export function canExecuteWorkflows(role: string | undefined | null): boolean {
  return role === 'owner' || role === 'admin' || role === 'agent';
}

function toServiceError(error: unknown, fallback: string): AutomationServiceError {
  if (error instanceof AutomationServiceError) return error;
  if (error instanceof Error && error.message) return new AutomationServiceError(error.message);
  return new AutomationServiceError(fallback);
}

function asIntegrationList(data: IntegrationListResponse): IntegrationOut[] {
  return Array.isArray(data?.integrations) ? data.integrations : [];
}

/** Lists registered integrations with this company's non-secret configuration. */
export async function listIntegrations(request: AuthorizedRequest): Promise<IntegrationOut[]> {
  try {
    const data = await request<IntegrationListResponse>('/api/integrations', { method: 'GET' });
    return asIntegrationList(data);
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not load integrations.');
  }
}

export async function updateIntegrationConfig(
  integrationId: string,
  payload: { enabled: boolean; config: Record<string, unknown> },
  request: AuthorizedRequest,
): Promise<IntegrationOut> {
  try {
    return await request<IntegrationOut>(
      `/api/integrations/${encodeURIComponent(integrationId)}/config`,
      {
        method: 'PUT',
        body: JSON.stringify({ enabled: payload.enabled, config: payload.config }),
      },
    );
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not save integration configuration.');
  }
}

export async function setIntegrationCredential(
  integrationId: string,
  secret: string,
  request: AuthorizedRequest,
): Promise<IntegrationOut> {
  const cleaned = secret.trim();
  if (cleaned.length < 16) {
    throw new AutomationServiceError('Credential must be at least 16 characters.');
  }
  try {
    return await request<IntegrationOut>(
      `/api/integrations/${encodeURIComponent(integrationId)}/credential`,
      {
        method: 'PUT',
        body: JSON.stringify({ secret: cleaned }),
      },
    );
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not store the integration credential.');
  }
}

export async function revokeIntegrationCredential(
  integrationId: string,
  request: AuthorizedRequest,
): Promise<IntegrationOut> {
  try {
    return await request<IntegrationOut>(
      `/api/integrations/${encodeURIComponent(integrationId)}/credential`,
      { method: 'DELETE' },
    );
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not revoke the integration credential.');
  }
}

export async function testIntegration(
  integrationId: string,
  request: AuthorizedRequest,
): Promise<IntegrationTestResponse> {
  try {
    return await request<IntegrationTestResponse>(
      `/api/integrations/${encodeURIComponent(integrationId)}/test`,
      { method: 'POST' },
    );
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not test integration connectivity.');
  }
}

export async function disconnectIntegration(
  integrationId: string,
  request: AuthorizedRequest,
): Promise<IntegrationOut> {
  try {
    return await request<IntegrationOut>(
      `/api/integrations/${encodeURIComponent(integrationId)}/disconnect`,
      { method: 'POST' },
    );
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not disconnect the integration.');
  }
}

/** Lists registered workflows with this company's enabled state. */
export async function listWorkflows(request: AuthorizedRequest): Promise<WorkflowOut[]> {
  try {
    const data = await request<WorkflowListResponse>('/api/automation/workflows', {
      method: 'GET',
    });
    return Array.isArray(data?.workflows) ? data.workflows : [];
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not load workflows.');
  }
}

export async function updateWorkflowConfig(
  workflowId: string,
  enabled: boolean,
  request: AuthorizedRequest,
): Promise<WorkflowOut> {
  try {
    return await request<WorkflowOut>(
      `/api/automation/workflows/${encodeURIComponent(workflowId)}/config`,
      {
        method: 'PUT',
        body: JSON.stringify({ enabled }),
      },
    );
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not update workflow configuration.');
  }
}

export async function validateWorkflow(
  workflowId: string,
  input: Record<string, unknown>,
  request: AuthorizedRequest,
): Promise<WorkflowValidateResponse> {
  try {
    return await request<WorkflowValidateResponse>(
      `/api/automation/workflows/${encodeURIComponent(workflowId)}/validate`,
      {
        method: 'POST',
        body: JSON.stringify({ input }),
      },
    );
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not validate workflow input.');
  }
}

export async function executeWorkflow(
  workflowId: string,
  input: Record<string, unknown>,
  request: AuthorizedRequest,
): Promise<WorkflowExecutionOut> {
  try {
    return await request<WorkflowExecutionOut>(
      `/api/automation/workflows/${encodeURIComponent(workflowId)}/execute`,
      {
        method: 'POST',
        body: JSON.stringify({ input }),
      },
    );
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not execute the workflow.');
  }
}

export async function listExecutions(
  request: AuthorizedRequest,
  options: { limit?: number; status?: string; workflowId?: string } = {},
): Promise<WorkflowExecutionOut[]> {
  const params = new URLSearchParams();
  params.set('limit', String(options.limit ?? 25));
  if (options.status) params.set('status', options.status);
  if (options.workflowId) params.set('workflow_id', options.workflowId);
  try {
    const data = await request<WorkflowExecutionOut[]>(
      `/api/automation/executions?${params.toString()}`,
      { method: 'GET' },
    );
    return Array.isArray(data) ? data : [];
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not load execution history.');
  }
}

export async function getExecution(
  executionId: string,
  request: AuthorizedRequest,
): Promise<WorkflowExecutionDetailOut> {
  try {
    return await request<WorkflowExecutionDetailOut>(
      `/api/automation/executions/${encodeURIComponent(executionId)}`,
      { method: 'GET' },
    );
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not load execution details.');
  }
}

export async function retryExecution(
  executionId: string,
  request: AuthorizedRequest,
): Promise<WorkflowExecutionOut> {
  try {
    return await request<WorkflowExecutionOut>(
      `/api/automation/executions/${encodeURIComponent(executionId)}/retry`,
      { method: 'POST' },
    );
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not retry the execution.');
  }
}

export async function listApprovals(
  request: AuthorizedRequest,
  status?: string,
): Promise<WorkflowApprovalOut[]> {
  const query = status ? `?status=${encodeURIComponent(status)}` : '';
  try {
    const data = await request<WorkflowApprovalListResponse>(
      `/api/automation/approvals${query}`,
      { method: 'GET' },
    );
    return Array.isArray(data?.approvals) ? data.approvals : [];
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not load approval requests.');
  }
}

async function decideApproval(
  approvalId: string,
  decision: 'approve' | 'reject',
  reason: string | undefined,
  request: AuthorizedRequest,
): Promise<WorkflowExecutionOut> {
  const body: { reason?: string } = {};
  if (reason && reason.trim()) body.reason = reason.trim();
  try {
    return await request<WorkflowExecutionOut>(
      `/api/automation/approvals/${encodeURIComponent(approvalId)}/${decision}`,
      {
        method: 'POST',
        body: JSON.stringify(body),
      },
    );
  } catch (error: unknown) {
    throw toServiceError(error, `Could not ${decision} the approval request.`);
  }
}

export async function approveApproval(
  approvalId: string,
  reason: string | undefined,
  request: AuthorizedRequest,
): Promise<WorkflowExecutionOut> {
  return decideApproval(approvalId, 'approve', reason, request);
}

export async function rejectApproval(
  approvalId: string,
  reason: string | undefined,
  request: AuthorizedRequest,
): Promise<WorkflowExecutionOut> {
  return decideApproval(approvalId, 'reject', reason, request);
}

export async function listWebhookEndpoints(
  request: AuthorizedRequest,
): Promise<WebhookEndpointOut[]> {
  try {
    const data = await request<WebhookEndpointListResponse>('/api/webhooks/endpoints', {
      method: 'GET',
    });
    return Array.isArray(data?.endpoints) ? data.endpoints : [];
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not load webhook endpoints.');
  }
}

export async function createWebhookEndpoint(
  name: string,
  signingSecret: string,
  request: AuthorizedRequest,
): Promise<WebhookEndpointOut> {
  const cleanName = name.trim();
  if (!cleanName) throw new AutomationServiceError('Webhook endpoint name is required.');
  const cleanSecret = signingSecret.trim();
  if (cleanSecret.length < 16) {
    throw new AutomationServiceError('Signing secret must be at least 16 characters.');
  }
  try {
    return await request<WebhookEndpointOut>('/api/webhooks/endpoints', {
      method: 'POST',
      body: JSON.stringify({ name: cleanName, signing_secret: cleanSecret }),
    });
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not create the webhook endpoint.');
  }
}

export async function updateWebhookEndpoint(
  endpointId: string,
  payload: { name?: string; signing_secret?: string; is_active?: boolean },
  request: AuthorizedRequest,
): Promise<WebhookEndpointOut> {
  const body: { name?: string; signing_secret?: string; is_active?: boolean } = {};
  if (payload.name !== undefined) {
    const cleanName = payload.name.trim();
    if (!cleanName) throw new AutomationServiceError('Webhook endpoint name cannot be blank.');
    body.name = cleanName;
  }
  if (payload.signing_secret !== undefined) {
    const cleanSecret = payload.signing_secret.trim();
    if (cleanSecret.length < 16) {
      throw new AutomationServiceError('Signing secret must be at least 16 characters.');
    }
    body.signing_secret = cleanSecret;
  }
  if (payload.is_active !== undefined) body.is_active = payload.is_active;
  try {
    return await request<WebhookEndpointOut>(
      `/api/webhooks/endpoints/${encodeURIComponent(endpointId)}`,
      {
        method: 'PUT',
        body: JSON.stringify(body),
      },
    );
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not update the webhook endpoint.');
  }
}

export async function deactivateWebhookEndpoint(
  endpointId: string,
  request: AuthorizedRequest,
): Promise<WebhookEndpointOut> {
  try {
    return await request<WebhookEndpointOut>(
      `/api/webhooks/endpoints/${encodeURIComponent(endpointId)}`,
      { method: 'DELETE' },
    );
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not deactivate the webhook endpoint.');
  }
}
