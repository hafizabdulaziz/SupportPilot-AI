import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Database,
  Loader2,
  Lock,
  Pencil,
  Plus,
  RefreshCw,
  RotateCw,
  Save,
  Send,
  Settings,
  ShieldCheck,
  Trash2,
  Wrench,
  X,
} from 'lucide-react';
import type {
  IntegrationOut,
  IntegrationTestResponse,
  WebhookEndpointOut,
  WorkflowApprovalOut,
  WorkflowExecutionDetailOut,
  WorkflowExecutionOut,
  WorkflowOut,
  WorkflowValidateResponse,
} from '../types';
import type { AuthorizedRequest } from '../services/n8nService';
import {
  approveApproval,
  AutomationServiceError,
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
} from '../services/automationService';

interface AutomationPanelProps {
  open: boolean;
  canManage: boolean;
  canExecute: boolean;
  request: AuthorizedRequest;
  onClose: () => void;
  /** Render as an in-shell module page instead of a modal overlay. */
  inline?: boolean;
  /** Tab to open first (e.g. Workflows or Integrations from the sidebar). */
  initialTab?: TabId;
}

export type TabId = 'integrations' | 'workflows' | 'approvals' | 'executions' | 'webhooks';

const TABS: { id: TabId; label: string }[] = [
  { id: 'integrations', label: 'Integrations' },
  { id: 'workflows', label: 'Workflows' },
  { id: 'approvals', label: 'Approvals' },
  { id: 'executions', label: 'Executions' },
  { id: 'webhooks', label: 'Webhooks' },
];

const fieldClass =
  'w-full rounded-lg border border-ink-700 bg-ink-950/70 px-3 py-2 text-xs text-ink-100 outline-none placeholder:text-ink-500 focus:border-brand-400 disabled:opacity-60';
const smallButtonClass =
  'inline-flex items-center gap-1.5 rounded-lg border border-ink-700 bg-ink-900 px-2.5 py-1.5 text-[11px] font-medium text-ink-300 transition-colors hover:border-ink-600 hover:text-ink-100 disabled:opacity-50';
const primaryButtonClass =
  'inline-flex items-center gap-1.5 rounded-lg border border-brand-400/40 bg-brand-500/20 px-2.5 py-1.5 text-[11px] font-medium text-brand-100 transition-colors hover:bg-brand-500/30 disabled:opacity-50';
const dangerButtonClass =
  'inline-flex items-center gap-1.5 rounded-lg border border-rose-500/30 bg-rose-500/10 px-2.5 py-1.5 text-[11px] font-medium text-rose-200 transition-colors hover:bg-rose-500/20 disabled:opacity-50';

function errorMessage(error: unknown, fallback: string): string {
  if (error instanceof AutomationServiceError) return error.message;
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

function statusBadgeClass(status: string): string {
  if (['connected', 'completed', 'approved', 'active', 'accepted'].includes(status)) {
    return 'border-emerald-500/25 bg-emerald-500/10 text-emerald-300';
  }
  if (['failed', 'timed_out', 'rejected', 'expired', 'error', 'revoked'].includes(status)) {
    return 'border-rose-500/25 bg-rose-500/10 text-rose-300';
  }
  if (['requires_approval', 'pending', 'needs_configuration', 'requested', 'running'].includes(status)) {
    return 'border-amber-500/25 bg-amber-500/10 text-amber-300';
  }
  return 'border-ink-700 bg-ink-900 text-ink-300';
}

function formatDate(value?: string | null): string {
  if (!value) return 'n/a';
  const date = new Date(value.endsWith('Z') ? value : `${value}Z`);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString();
}

export const AutomationPanel: React.FC<AutomationPanelProps> = ({
  open,
  canManage,
  canExecute,
  request,
  onClose,
  inline = false,
  initialTab = 'integrations',
}) => {
  const [activeTab, setActiveTab] = useState<TabId>(initialTab);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [busyKey, setBusyKey] = useState<string | null>(null);

  const [integrations, setIntegrations] = useState<IntegrationOut[]>([]);
  const [integrationDrafts, setIntegrationDrafts] = useState<
    Record<string, { enabled: boolean; config: Record<string, string> }>
  >({});
  const [credentialInputs, setCredentialInputs] = useState<Record<string, string>>({});
  const [testResults, setTestResults] = useState<Record<string, IntegrationTestResponse>>({});

  const [workflows, setWorkflows] = useState<WorkflowOut[]>([]);
  const [workflowInputs, setWorkflowInputs] = useState<Record<string, Record<string, string>>>({});
  const [workflowValidation, setWorkflowValidation] = useState<
    Record<string, WorkflowValidateResponse | null>
  >({});
  const [workflowResults, setWorkflowResults] = useState<Record<string, string>>({});

  const [approvals, setApprovals] = useState<WorkflowApprovalOut[]>([]);
  const [approvalStatus, setApprovalStatus] = useState('pending');

  const [executions, setExecutions] = useState<WorkflowExecutionOut[]>([]);
  const [executionStatus, setExecutionStatus] = useState('');
  const [executionDetail, setExecutionDetail] = useState<WorkflowExecutionDetailOut | null>(null);

  const [webhooks, setWebhooks] = useState<WebhookEndpointOut[]>([]);
  const [webhookName, setWebhookName] = useState('');
  const [webhookSecret, setWebhookSecret] = useState('');
  const [rotateId, setRotateId] = useState<string | null>(null);
  const [rotateSecret, setRotateSecret] = useState('');

  const canRun = canExecute;

  const hydrateIntegrationDrafts = (items: IntegrationOut[]) => {
    const drafts: Record<string, { enabled: boolean; config: Record<string, string> }> = {};
    for (const item of items) {
      const config: Record<string, string> = {};
      for (const field of item.config_fields) {
        const value = item.config?.[field.name];
        config[field.name] = value === undefined || value === null ? '' : String(value);
      }
      drafts[item.id] = { enabled: Boolean(item.enabled), config };
    }
    setIntegrationDrafts(drafts);
  };

  const refreshIntegrations = async () => {
    setLoading(true);
    setError(null);
    try {
      const items = await listIntegrations(request);
      setIntegrations(items);
      hydrateIntegrationDrafts(items);
    } catch (err: unknown) {
      setError(errorMessage(err, 'Could not load integrations.'));
    } finally {
      setLoading(false);
    }
  };

  const refreshWorkflows = async () => {
    setLoading(true);
    setError(null);
    try {
      const items = await listWorkflows(request);
      setWorkflows(items);
    } catch (err: unknown) {
      setError(errorMessage(err, 'Could not load workflows.'));
    } finally {
      setLoading(false);
    }
  };

  const refreshApprovals = async (status: string = approvalStatus) => {
    setLoading(true);
    setError(null);
    try {
      setApprovals(await listApprovals(request, status || undefined));
    } catch (err: unknown) {
      setError(errorMessage(err, 'Could not load approval requests.'));
    } finally {
      setLoading(false);
    }
  };

  const refreshExecutions = async (status: string = executionStatus) => {
    setLoading(true);
    setError(null);
    try {
      setExecutions(await listExecutions(request, { status: status || undefined }));
    } catch (err: unknown) {
      setError(errorMessage(err, 'Could not load execution history.'));
    } finally {
      setLoading(false);
    }
  };

  const refreshWebhooks = async () => {
    if (!canManage) return;
    setLoading(true);
    setError(null);
    try {
      setWebhooks(await listWebhookEndpoints(request));
    } catch (err: unknown) {
      setError(errorMessage(err, 'Could not load webhook endpoints.'));
    } finally {
      setLoading(false);
    }
  };

  const refreshTab = async (tab: TabId) => {
    setMessage(null);
    setError(null);
    if (tab === 'integrations') await refreshIntegrations();
    else if (tab === 'workflows') await refreshWorkflows();
    else if (tab === 'approvals') await refreshApprovals();
    else if (tab === 'executions') await refreshExecutions();
    else if (tab === 'webhooks') await refreshWebhooks();
  };

  useEffect(() => {
    if (!open) return;
    const tab = initialTab;
    setActiveTab(tab);
    setMessage(null);
    setError(null);
    setExecutionDetail(null);
    if (tab === 'integrations') void refreshIntegrations();
    else if (tab === 'workflows') void refreshWorkflows();
    else if (tab === 'approvals') void refreshApprovals();
    else if (tab === 'executions') void refreshExecutions();
    else if (tab === 'webhooks') void refreshWebhooks();
    // Intentionally reload only when the panel opens or its target tab changes;
    // request is session-scoped and the refresh helpers are re-created locally.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, initialTab]);

  if (!open) return null;

  const openTab = (tab: TabId) => {
    setActiveTab(tab);
    void refreshTab(tab);
  };

  const saveIntegration = async (item: IntegrationOut) => {
    const draft = integrationDrafts[item.id];
    if (!draft) return;
    setBusyKey(`config-${item.id}`);
    setError(null);
    setMessage(null);
    try {
      const payload: Record<string, unknown> = {};
      for (const field of item.config_fields) {
        payload[field.name] = (draft.config[field.name] ?? '').trim();
      }
      const updated = await updateIntegrationConfig(
        item.id,
        { enabled: draft.enabled, config: payload },
        request,
      );
      setIntegrations((prev) => prev.map((entry) => (entry.id === item.id ? updated : entry)));
      setMessage(`Integration '${updated.name}' configuration saved.`);
    } catch (err: unknown) {
      setError(errorMessage(err, 'Could not save integration configuration.'));
    } finally {
      setBusyKey(null);
    }
  };

  const saveCredential = async (item: IntegrationOut) => {
    const secret = credentialInputs[item.id] || '';
    setBusyKey(`cred-${item.id}`);
    setError(null);
    setMessage(null);
    try {
      const updated = await setIntegrationCredential(item.id, secret, request);
      setIntegrations((prev) => prev.map((entry) => (entry.id === item.id ? updated : entry)));
      setCredentialInputs((prev) => ({ ...prev, [item.id]: '' }));
      setMessage(
        `Credential stored encrypted for '${updated.name}' (version ${updated.credential_version ?? 1}).`,
      );
    } catch (err: unknown) {
      setError(errorMessage(err, 'Could not store the credential.'));
    } finally {
      setBusyKey(null);
    }
  };

  const revokeCredential = async (item: IntegrationOut) => {
    if (!window.confirm(`Revoke the stored credential for '${item.name}'?`)) return;
    setBusyKey(`cred-${item.id}`);
    setError(null);
    setMessage(null);
    try {
      const updated = await revokeIntegrationCredential(item.id, request);
      setIntegrations((prev) => prev.map((entry) => (entry.id === item.id ? updated : entry)));
      setMessage(`Credential revoked for '${updated.name}'.`);
    } catch (err: unknown) {
      setError(errorMessage(err, 'Could not revoke the credential.'));
    } finally {
      setBusyKey(null);
    }
  };

  const runIntegrationTest = async (item: IntegrationOut) => {
    setBusyKey(`test-${item.id}`);
    setError(null);
    setMessage(null);
    try {
      const result = await testIntegration(item.id, request);
      setTestResults((prev) => ({ ...prev, [item.id]: result }));
      await refreshIntegrations();
    } catch (err: unknown) {
      setError(errorMessage(err, 'Could not test integration connectivity.'));
    } finally {
      setBusyKey(null);
    }
  };

  const runDisconnect = async (item: IntegrationOut) => {
    if (
      !window.confirm(
        `Disconnect '${item.name}'? This disables it and revokes any stored encrypted credential.`,
      )
    ) {
      return;
    }
    setBusyKey(`disconnect-${item.id}`);
    setError(null);
    setMessage(null);
    try {
      const updated = await disconnectIntegration(item.id, request);
      setIntegrations((prev) => prev.map((entry) => (entry.id === item.id ? updated : entry)));
      await refreshIntegrations();
      setMessage(`Integration '${updated.name}' disconnected.`);
    } catch (err: unknown) {
      setError(errorMessage(err, 'Could not disconnect the integration.'));
    } finally {
      setBusyKey(null);
    }
  };

  const toggleWorkflow = async (workflow: WorkflowOut) => {
    setBusyKey(`wf-toggle-${workflow.id}`);
    setError(null);
    setMessage(null);
    try {
      const updated = await updateWorkflowConfig(workflow.id, !workflow.enabled, request);
      setWorkflows((prev) => prev.map((entry) => (entry.id === updated.id ? updated : entry)));
      setMessage(`Workflow '${updated.name}' ${updated.enabled ? 'enabled' : 'disabled'}.`);
    } catch (err: unknown) {
      setError(errorMessage(err, 'Could not update workflow configuration.'));
    } finally {
      setBusyKey(null);
    }
  };

  const buildWorkflowInput = (workflow: WorkflowOut): Record<string, unknown> => {
    const draft = workflowInputs[workflow.id] || {};
    const input: Record<string, unknown> = {};
    for (const field of workflow.input_fields) {
      const raw = (draft[field.name] ?? '').trim();
      if (!raw) continue;
      if (field.input_type === 'number') {
        const numeric = Number(raw);
        input[field.name] = Number.isFinite(numeric) ? numeric : raw;
      } else {
        input[field.name] = raw;
      }
    }
    return input;
  };

  const validateWorkflowInput = async (workflow: WorkflowOut) => {
    setBusyKey(`wf-validate-${workflow.id}`);
    setError(null);
    setMessage(null);
    try {
      const result = await validateWorkflow(workflow.id, buildWorkflowInput(workflow), request);
      setWorkflowValidation((prev) => ({ ...prev, [workflow.id]: result }));
    } catch (err: unknown) {
      setError(errorMessage(err, 'Could not validate workflow input.'));
    } finally {
      setBusyKey(null);
    }
  };

  const runWorkflow = async (workflow: WorkflowOut) => {
    if (
      workflow.requires_approval &&
      !window.confirm(
        `'${workflow.name}' has external side effects and requires owner/admin approval. Submit this request for approval?`,
      )
    ) {
      return;
    }
    setBusyKey(`wf-run-${workflow.id}`);
    setError(null);
    setMessage(null);
    try {
      const execution = await executeWorkflow(
        workflow.id,
        buildWorkflowInput(workflow),
        request,
      );
      const parts = [
        `status: ${execution.status}`,
        execution.approval_id ? `approval: ${execution.approval_id}` : '',
        execution.error_code ? `error: ${execution.error_code}` : '',
      ].filter(Boolean);
      setWorkflowResults((prev) => ({
        ...prev,
        [workflow.id]: `Execution ${execution.execution_id} - ${parts.join(', ')}`,
      }));
      if (execution.status === 'requires_approval') setApprovalStatus('pending');
    } catch (err: unknown) {
      setError(errorMessage(err, 'Could not execute the workflow.'));
    } finally {
      setBusyKey(null);
    }
  };

  const decideApproval = async (approval: WorkflowApprovalOut, approve: boolean) => {
    const label = approve ? 'Approve' : 'Reject';
    if (
      !window.confirm(
        `${label} workflow '${approval.workflow_id}' for execution ${approval.execution_id}?` +
          (approve ? ' This will execute the action.' : ''),
      )
    ) {
      return;
    }
    const reason = window.prompt(`${label} reason (optional):`, '') ?? undefined;
    setBusyKey(`approval-${approval.approval_id}`);
    setError(null);
    setMessage(null);
    try {
      const execution = approve
        ? await approveApproval(approval.approval_id, reason, request)
        : await rejectApproval(approval.approval_id, reason, request);
      setMessage(`Approval ${approval.approval_id} ${label.toLowerCase()}d. Execution status: ${execution.status}.`);
      await refreshApprovals(approvalStatus);
    } catch (err: unknown) {
      setError(errorMessage(err, 'Could not update the approval request.'));
    } finally {
      setBusyKey(null);
    }
  };

  const viewExecution = async (executionId: string) => {
    setBusyKey(`exec-view-${executionId}`);
    setError(null);
    try {
      setExecutionDetail(await getExecution(executionId, request));
    } catch (err: unknown) {
      setError(errorMessage(err, 'Could not load execution details.'));
    } finally {
      setBusyKey(null);
    }
  };

  const retryExecutionRow = async (execution: WorkflowExecutionOut) => {
    if (!window.confirm(`Retry execution ${execution.execution_id}?`)) return;
    setBusyKey(`exec-retry-${execution.execution_id}`);
    setError(null);
    setMessage(null);
    try {
      const updated = await retryExecution(execution.execution_id, request);
      setMessage(`Retry finished with status: ${updated.status}.`);
      await refreshExecutions(executionStatus);
      if (executionDetail && executionDetail.execution_id === updated.execution_id) {
        await viewExecution(updated.execution_id);
      }
    } catch (err: unknown) {
      setError(errorMessage(err, 'Could not retry the execution.'));
    } finally {
      setBusyKey(null);
    }
  };

  const createWebhook = async (event: React.FormEvent) => {
    event.preventDefault();
    setBusyKey('webhook-create');
    setError(null);
    setMessage(null);
    try {
      const created = await createWebhookEndpoint(webhookName, webhookSecret, request);
      setWebhookName('');
      setWebhookSecret('');
      setMessage(`Webhook endpoint created. Inbound path: ${created.inbound_path}`);
      await refreshWebhooks();
    } catch (err: unknown) {
      setError(errorMessage(err, 'Could not create the webhook endpoint.'));
    } finally {
      setBusyKey(null);
    }
  };

  const renameWebhook = async (endpoint: WebhookEndpointOut) => {
    const name = window.prompt('Webhook endpoint name:', endpoint.name);
    if (name === null) return;
    setBusyKey(`webhook-name-${endpoint.endpoint_id}`);
    setError(null);
    setMessage(null);
    try {
      await updateWebhookEndpoint(endpoint.endpoint_id, { name }, request);
      setMessage('Webhook endpoint renamed.');
      await refreshWebhooks();
    } catch (err: unknown) {
      setError(errorMessage(err, 'Could not rename the webhook endpoint.'));
    } finally {
      setBusyKey(null);
    }
  };

  const rotateWebhookSecret = async (endpoint: WebhookEndpointOut) => {
    setBusyKey(`webhook-secret-${endpoint.endpoint_id}`);
    setError(null);
    setMessage(null);
    try {
      const updated = await updateWebhookEndpoint(
        endpoint.endpoint_id,
        { signing_secret: rotateSecret },
        request,
      );
      setRotateId(null);
      setRotateSecret('');
      setMessage(`Signing secret rotated (version ${updated.secret_version}).`);
      await refreshWebhooks();
    } catch (err: unknown) {
      setError(errorMessage(err, 'Could not rotate the signing secret.'));
    } finally {
      setBusyKey(null);
    }
  };

  const deactivateWebhook = async (endpoint: WebhookEndpointOut) => {
    if (
      !window.confirm(
        `Deactivate webhook endpoint '${endpoint.name}'? Its stored signing secret is erased.`,
      )
    ) {
      return;
    }
    setBusyKey(`webhook-delete-${endpoint.endpoint_id}`);
    setError(null);
    setMessage(null);
    try {
      await deactivateWebhookEndpoint(endpoint.endpoint_id, request);
      setMessage('Webhook endpoint deactivated and secret erased.');
      await refreshWebhooks();
    } catch (err: unknown) {
      setError(errorMessage(err, 'Could not deactivate the webhook endpoint.'));
    } finally {
      setBusyKey(null);
    }
  };

  return (
    <div
      className={
        inline
          ? 'flex h-full min-h-0 w-full flex-col'
          : 'fixed inset-0 z-50 flex items-center justify-center bg-scrim/75 p-3 backdrop-blur-sm sm:p-4'
      }
      role={inline ? undefined : 'dialog'}
      aria-modal={inline ? undefined : true}
      aria-label={inline ? undefined : 'Automation and integrations'}
    >
      <div
        className={
          inline
            ? 'flex min-h-0 w-full flex-1 flex-col overflow-hidden'
            : 'flex max-h-[92vh] w-full max-w-5xl flex-col overflow-hidden rounded-2xl border border-ink-800 bg-ink-950 shadow-2xl'
        }
      >
        <div className="flex items-start justify-between gap-3 border-b border-ink-800 bg-ink-900/50 px-4 py-4 sm:px-5">
          <div className="flex min-w-0 items-start gap-3">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-brand-500/30 bg-brand-500/10 text-brand-300">
              <Wrench className="h-4 w-4" />
            </div>
            <div className="min-w-0">
              <h2 className="text-base font-semibold tracking-tight text-ink-100">
                Automation &amp; Integrations
              </h2>
              <p className="mt-0.5 max-w-3xl text-[11px] leading-relaxed text-ink-400">
                Company-scoped integrations, workflows, approvals and execution history. Secrets are stored encrypted server-side and never displayed.
              </p>
            </div>
          </div>
          {!inline && (
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg p-2 text-ink-400 transition-colors hover:bg-ink-800 hover:text-ink-200"
              title="Close automation panel"
              aria-label="Close automation panel"
            >
              <X className="h-4 w-4" />
            </button>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-1 border-b border-ink-800 bg-ink-950/60 px-2 sm:px-4">
          {TABS.filter((tab) => tab.id !== 'webhooks' || canManage).map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => openTab(tab.id)}
              className={`sp-tab ${
                activeTab === tab.id ? 'sp-tab-active' : 'sp-tab-idle'
              }`}
              aria-current={activeTab === tab.id ? 'page' : undefined}
            >
              {tab.label}
            </button>
          ))}
          <button
            type="button"
            onClick={() => void refreshTab(activeTab)}
            disabled={loading}
            className="ml-auto inline-flex items-center gap-1.5 px-2 py-1 text-[11px] text-ink-400 hover:text-ink-200 disabled:opacity-50"
            title="Refresh current tab"
          >
            {loading ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <RefreshCw className="h-3.5 w-3.5" />
            )}
            Refresh
          </button>
        </div>

        <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-4 sp-scroll sm:p-5">
          {error && (
            <div
              role="alert"
              className="flex items-center gap-2 rounded-xl border border-rose-500/25 bg-rose-500/10 px-3 py-2 text-xs text-rose-200"
            >
              <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
              <span>{error}</span>
            </div>
          )}
          {message && (
            <div className="flex items-center gap-2 rounded-xl border border-emerald-500/25 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-200">
              <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
              <span>{message}</span>
            </div>
          )}
          {!canManage && (
            <div className="rounded-xl border border-ink-800 bg-ink-900/50 px-3 py-2 text-[11px] text-ink-400">
              Read-only access: only owners and admins can change integration configuration, approve actions, or manage webhooks.
            </div>
          )}

          {activeTab === 'integrations' && (
            <div className="space-y-4">
              {loading && integrations.length === 0 ? (
                <div className="flex items-center gap-2 text-xs text-ink-400">
                  <Loader2 className="h-4 w-4 animate-spin" /> Loading integrations...
                </div>
              ) : integrations.length === 0 ? (
                <p className="text-xs text-ink-400">No integrations are registered.</p>
              ) : (
                integrations.map((item) => {
                  const draft = integrationDrafts[item.id] || { enabled: item.enabled, config: {} };
                  const testResult = testResults[item.id];
                  return (
                    <article
                      key={item.id}
                      className="rounded-xl border border-ink-800 bg-ink-900/50 p-4"
                    >
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div className="min-w-0">
                          <h3 className="flex flex-wrap items-center gap-2 text-sm font-semibold text-ink-100">
                            <Settings className="h-4 w-4 text-brand-300" />
                            {item.name}
                            <span className="font-mono text-[10px] text-ink-500">
                              {item.id} v{item.version}
                            </span>
                          </h3>
                          <p className="mt-1 text-[11px] leading-relaxed text-ink-400">
                            {item.description}
                          </p>
                          <div className="mt-2 flex flex-wrap gap-1.5">
                            {item.capabilities.map((capability) => (
                              <span
                                key={capability}
                                className="rounded-full border border-ink-700 bg-ink-950/60 px-2 py-0.5 font-mono text-[10px] text-ink-400"
                              >
                                {capability}
                              </span>
                            ))}
                          </div>
                        </div>
                        <span
                          className={`rounded-full border px-2 py-0.5 text-[10px] font-medium ${statusBadgeClass(
                            item.status,
                          )}`}
                        >
                          {item.status}
                        </span>
                      </div>

                      <div className="mt-3 grid gap-3 sm:grid-cols-2">
                        <div className="space-y-2">
                          <label className="flex min-h-9 items-center gap-2 text-xs text-ink-300">
                            <input
                              type="checkbox"
                              checked={draft.enabled}
                              disabled={!canManage}
                              onChange={(event) =>
                                setIntegrationDrafts((prev) => ({
                                  ...prev,
                                  [item.id]: {
                                    enabled: event.target.checked,
                                    config: draft.config,
                                  },
                                }))
                              }
                            />
                            Enabled for this company
                          </label>
                          {item.config_fields.map((field) => (
                            <label key={field.name} className="block space-y-1">
                              <span className="text-[11px] text-ink-400">
                                {field.label}
                                {field.required ? ' *' : ''}
                              </span>
                              <input
                                type={field.input_type === 'url' ? 'url' : 'text'}
                                value={draft.config[field.name] ?? ''}
                                placeholder={field.placeholder || ''}
                                disabled={!canManage}
                                onChange={(event) =>
                                  setIntegrationDrafts((prev) => ({
                                    ...prev,
                                    [item.id]: {
                                      enabled: draft.enabled,
                                      config: {
                                        ...draft.config,
                                        [field.name]: event.target.value,
                                      },
                                    },
                                  }))
                                }
                                className={fieldClass}
                              />
                              {field.help_text && (
                                <span className="block text-[10px] text-ink-500">
                                  {field.help_text}
                                </span>
                              )}
                            </label>
                          ))}
                          {item.config_fields.length === 0 && (
                            <p className="text-[11px] text-ink-500">
                              Server-side configuration only; no per-company settings required.
                            </p>
                          )}
                        </div>

                        <div className="space-y-2">
                          <div className="rounded-lg border border-ink-800 bg-ink-950/50 p-2.5 text-[11px] text-ink-400">
                            <div>
                              Credential required:{' '}
                              <span className="text-ink-200">
                                {item.credential_required ? 'yes' : 'no'}
                              </span>
                            </div>
                            <div>
                              Credential configured:{' '}
                              <span
                                className={
                                  item.credential_configured
                                    ? 'text-emerald-300'
                                    : 'text-ink-300'
                                }
                              >
                                {item.credential_configured
                                  ? `yes (version ${item.credential_version ?? 1})`
                                  : 'no'}
                              </span>
                            </div>
                            {item.last_tested_at && (
                              <div>
                                Last test:{' '}
                                <span className="text-ink-200">
                                  {item.last_test_status || 'unknown'}
                                </span>
                                {item.last_test_duration_ms !== null &&
                                item.last_test_duration_ms !== undefined
                                  ? ` (${item.last_test_duration_ms} ms)`
                                  : ''}
                                {item.last_test_error_code
                                  ? ` - ${item.last_test_error_code}`
                                  : ''}
                              </div>
                            )}
                          </div>

                          {item.credential_required && canManage && (
                            <div className="space-y-1.5">
                              <div className="flex gap-2">
                                <input
                                  type="password"
                                  autoComplete="new-password"
                                  value={credentialInputs[item.id] ?? ''}
                                  placeholder="New signing secret (min 16 chars)"
                                  onChange={(event) =>
                                    setCredentialInputs((prev) => ({
                                      ...prev,
                                      [item.id]: event.target.value,
                                    }))
                                  }
                                  className={fieldClass}
                                />
                                <button
                                  type="button"
                                  onClick={() => void saveCredential(item)}
                                  disabled={busyKey === `cred-${item.id}`}
                                  className={primaryButtonClass}
                                >
                                  {busyKey === `cred-${item.id}` ? (
                                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                                  ) : (
                                    <Lock className="h-3.5 w-3.5" />
                                  )}
                                  {item.credential_configured ? 'Rotate' : 'Store'}
                                </button>
                              </div>
                              {item.credential_configured && (
                                <button
                                  type="button"
                                  onClick={() => void revokeCredential(item)}
                                  disabled={busyKey === `cred-${item.id}`}
                                  className={dangerButtonClass}
                                >
                                  <Trash2 className="h-3.5 w-3.5" />
                                  Revoke credential
                                </button>
                              )}
                            </div>
                          )}

                          {testResult && (
                            <div
                              className={`rounded-lg border px-2.5 py-2 text-[11px] ${
                                testResult.connected
                                  ? 'border-emerald-500/25 bg-emerald-500/10 text-emerald-200'
                                  : 'border-rose-500/25 bg-rose-500/10 text-rose-200'
                              }`}
                            >
                              {testResult.message} ({testResult.duration_ms} ms)
                              {testResult.error_code ? ` - ${testResult.error_code}` : ''}
                            </div>
                          )}
                        </div>
                      </div>

                      {canManage && (
                        <div className="mt-3 flex flex-wrap gap-2">
                          <button
                            type="button"
                            onClick={() => void saveIntegration(item)}
                            disabled={busyKey === `config-${item.id}`}
                            className={primaryButtonClass}
                          >
                            {busyKey === `config-${item.id}` ? (
                              <Loader2 className="h-3.5 w-3.5 animate-spin" />
                            ) : (
                              <Save className="h-3.5 w-3.5" />
                            )}
                            Save configuration
                          </button>
                          <button
                            type="button"
                            onClick={() => void runIntegrationTest(item)}
                            disabled={busyKey === `test-${item.id}`}
                            className={smallButtonClass}
                          >
                            {busyKey === `test-${item.id}` ? (
                              <Loader2 className="h-3.5 w-3.5 animate-spin" />
                            ) : (
                              <ShieldCheck className="h-3.5 w-3.5" />
                            )}
                            Test connection
                          </button>
                          <button
                            type="button"
                            onClick={() => void runDisconnect(item)}
                            disabled={busyKey === `disconnect-${item.id}`}
                            className={dangerButtonClass}
                          >
                            <X className="h-3.5 w-3.5" />
                            Disconnect
                          </button>
                        </div>
                      )}
                    </article>
                  );
                })
              )}
            </div>
          )}

          {activeTab === 'workflows' && (
            <div className="space-y-4">
              {loading && workflows.length === 0 ? (
                <div className="flex items-center gap-2 text-xs text-ink-400">
                  <Loader2 className="h-4 w-4 animate-spin" /> Loading workflows...
                </div>
              ) : workflows.length === 0 ? (
                <p className="text-xs text-ink-400">No workflows are registered.</p>
              ) : (
                workflows.map((workflow) => {
                  const draft = workflowInputs[workflow.id] || {};
                  const validation = workflowValidation[workflow.id];
                  const lastResult = workflowResults[workflow.id];
                  return (
                    <article
                      key={workflow.id}
                      className="rounded-xl border border-ink-800 bg-ink-900/50 p-4"
                    >
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div className="min-w-0">
                          <h3 className="flex flex-wrap items-center gap-2 text-sm font-semibold text-ink-100">
                            {workflow.name}
                            <span className="font-mono text-[10px] text-ink-500">
                              {workflow.id} v{workflow.version}
                            </span>
                          </h3>
                          <p className="mt-1 text-[11px] leading-relaxed text-ink-400">
                            {workflow.description}
                          </p>
                          <div className="mt-2 flex flex-wrap gap-1.5 text-[10px]">
                            <span className="rounded-full border border-ink-700 bg-ink-950/60 px-2 py-0.5 text-ink-400">
                              side effect: {workflow.side_effect}
                            </span>
                            {workflow.requires_approval && (
                              <span className="rounded-full border border-amber-500/25 bg-amber-500/10 px-2 py-0.5 text-amber-300">
                                requires approval
                              </span>
                            )}
                            <span className="rounded-full border border-ink-700 bg-ink-950/60 px-2 py-0.5 text-ink-400">
                              max retries: {workflow.max_retries}
                            </span>
                            <span className="rounded-full border border-ink-700 bg-ink-950/60 px-2 py-0.5 text-ink-400">
                              timeout: {workflow.timeout_seconds}s
                            </span>
                          </div>
                        </div>
                        <span
                          className={`rounded-full border px-2 py-0.5 text-[10px] font-medium ${
                            workflow.enabled
                              ? 'border-emerald-500/25 bg-emerald-500/10 text-emerald-300'
                              : 'border-ink-700 bg-ink-900 text-ink-400'
                          }`}
                        >
                          {workflow.enabled ? 'enabled' : 'disabled'}
                        </span>
                      </div>

                      <div className="mt-3 grid gap-2 sm:grid-cols-2">
                        {workflow.input_fields.map((field) => (
                          <label key={field.name} className="block space-y-1">
                            <span className="text-[11px] text-ink-400">
                              {field.label}
                              {field.required ? ' *' : ''}
                            </span>
                            {field.input_type === 'textarea' ? (
                              <textarea
                                value={draft[field.name] ?? ''}
                                placeholder={field.placeholder || ''}
                                rows={3}
                                onChange={(event) =>
                                  setWorkflowInputs((prev) => ({
                                    ...prev,
                                    [workflow.id]: {
                                      ...draft,
                                      [field.name]: event.target.value,
                                    },
                                  }))
                                }
                                className={fieldClass}
                              />
                            ) : (
                              <input
                                type={field.input_type === 'number' ? 'number' : 'text'}
                                value={draft[field.name] ?? ''}
                                placeholder={field.placeholder || ''}
                                onChange={(event) =>
                                  setWorkflowInputs((prev) => ({
                                    ...prev,
                                    [workflow.id]: {
                                      ...draft,
                                      [field.name]: event.target.value,
                                    },
                                  }))
                                }
                                className={fieldClass}
                              />
                            )}
                            {field.help_text && (
                              <span className="block text-[10px] text-ink-500">
                                {field.help_text}
                              </span>
                            )}
                          </label>
                        ))}
                      </div>

                      {validation && (
                        <div
                          className={`mt-2 rounded-lg border px-2.5 py-2 text-[11px] ${
                            validation.valid
                              ? 'border-emerald-500/25 bg-emerald-500/10 text-emerald-200'
                              : 'border-rose-500/25 bg-rose-500/10 text-rose-200'
                          }`}
                        >
                          {validation.valid ? (
                            'Input is valid.'
                          ) : (
                            <ul className="list-disc space-y-0.5 pl-4">
                              {validation.errors.map((item, index) => (
                                <li key={index}>{item}</li>
                              ))}
                            </ul>
                          )}
                        </div>
                      )}

                      {lastResult && (
                        <div className="mt-2 flex items-center gap-2 rounded-lg border border-ink-800 bg-ink-950/60 px-2.5 py-2 font-mono text-[10px] text-ink-300">
                          <Clock className="h-3.5 w-3.5 shrink-0 text-ink-500" />
                          {lastResult}
                        </div>
                      )}

                      <div className="mt-3 flex flex-wrap gap-2">
                        <button
                          type="button"
                          onClick={() => void validateWorkflowInput(workflow)}
                          disabled={busyKey === `wf-validate-${workflow.id}`}
                          className={smallButtonClass}
                        >
                          {busyKey === `wf-validate-${workflow.id}` ? (
                            <Loader2 className="h-3.5 w-3.5 animate-spin" />
                          ) : (
                            <CheckCircle2 className="h-3.5 w-3.5" />
                          )}
                          Validate input
                        </button>
                        {canRun && (
                          <button
                            type="button"
                            onClick={() => void runWorkflow(workflow)}
                            disabled={
                              !workflow.enabled || busyKey === `wf-run-${workflow.id}`
                            }
                            className={primaryButtonClass}
                          >
                            {busyKey === `wf-run-${workflow.id}` ? (
                              <Loader2 className="h-3.5 w-3.5 animate-spin" />
                            ) : (
                              <Send className="h-3.5 w-3.5" />
                            )}
                            {workflow.requires_approval ? 'Request approval' : 'Execute workflow'}
                          </button>
                        )}
                        {canManage && (
                          <button
                            type="button"
                            onClick={() => void toggleWorkflow(workflow)}
                            disabled={busyKey === `wf-toggle-${workflow.id}`}
                            className={smallButtonClass}
                          >
                            {busyKey === `wf-toggle-${workflow.id}` ? (
                              <Loader2 className="h-3.5 w-3.5 animate-spin" />
                            ) : (
                              <RotateCw className="h-3.5 w-3.5" />
                            )}
                            {workflow.enabled ? 'Disable workflow' : 'Enable workflow'}
                          </button>
                        )}
                      </div>
                    </article>
                  );
                })
              )}
            </div>
          )}

          {activeTab === 'approvals' && (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <label className="text-[11px] text-ink-400" htmlFor="approval-status-filter">
                    Status
                  </label>
                  <select
                    id="approval-status-filter"
                    value={approvalStatus}
                    onChange={(event) => {
                      setApprovalStatus(event.target.value);
                      void refreshApprovals(event.target.value);
                    }}
                    className="rounded-lg border border-ink-700 bg-ink-950/70 px-2 py-1.5 text-xs text-ink-100"
                  >
                    <option value="pending">pending</option>
                    <option value="approved">approved</option>
                    <option value="rejected">rejected</option>
                    <option value="expired">expired</option>
                    <option value="">all</option>
                  </select>
                </div>
                <span className="text-[11px] text-ink-500">
                  Sensitive actions never run before explicit approval.
                </span>
              </div>

              {loading && approvals.length === 0 ? (
                <div className="flex items-center gap-2 text-xs text-ink-400">
                  <Loader2 className="h-4 w-4 animate-spin" /> Loading approvals...
                </div>
              ) : approvals.length === 0 ? (
                <p className="text-xs text-ink-400">No approval requests match this filter.</p>
              ) : (
                approvals.map((approval) => (
                  <article
                    key={approval.approval_id}
                    className="rounded-xl border border-ink-800 bg-ink-900/50 p-3"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="min-w-0">
                        <h3 className="text-xs font-semibold text-ink-100">
                          {approval.workflow_id}
                        </h3>
                        <p className="mt-1 break-all font-mono text-[10px] text-ink-500">
                          approval {approval.approval_id} - execution {approval.execution_id}
                        </p>
                        <p className="mt-1 text-[11px] text-ink-400">
                          Requested by user {approval.requested_by_user_id} at{' '}
                          {formatDate(approval.created_at)}
                          {approval.expires_at ? ` - expires ${formatDate(approval.expires_at)}` : ''}
                        </p>
                        {approval.decided_by_user_id !== null &&
                          approval.decided_by_user_id !== undefined && (
                            <p className="mt-1 text-[11px] text-ink-400">
                              Decided by user {approval.decided_by_user_id} at{' '}
                              {formatDate(approval.decided_at)}
                              {approval.decision_reason ? ` - ${approval.decision_reason}` : ''}
                            </p>
                          )}
                      </div>
                      <span
                        className={`rounded-full border px-2 py-0.5 text-[10px] font-medium ${statusBadgeClass(
                          approval.status,
                        )}`}
                      >
                        {approval.status}
                      </span>
                    </div>
                    {approval.status === 'pending' && canManage && (
                      <div className="mt-3 flex flex-wrap gap-2">
                        <button
                          type="button"
                          onClick={() => void decideApproval(approval, true)}
                          disabled={busyKey === `approval-${approval.approval_id}`}
                          className={primaryButtonClass}
                        >
                          {busyKey === `approval-${approval.approval_id}` ? (
                            <Loader2 className="h-3.5 w-3.5 animate-spin" />
                          ) : (
                            <CheckCircle2 className="h-3.5 w-3.5" />
                          )}
                          Approve &amp; execute
                        </button>
                        <button
                          type="button"
                          onClick={() => void decideApproval(approval, false)}
                          disabled={busyKey === `approval-${approval.approval_id}`}
                          className={dangerButtonClass}
                        >
                          <X className="h-3.5 w-3.5" />
                          Reject
                        </button>
                      </div>
                    )}
                  </article>
                ))
              )}
            </div>
          )}

          {activeTab === 'executions' && (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <label className="text-[11px] text-ink-400" htmlFor="execution-status-filter">
                    Status
                  </label>
                  <select
                    id="execution-status-filter"
                    value={executionStatus}
                    onChange={(event) => {
                      setExecutionStatus(event.target.value);
                      void refreshExecutions(event.target.value);
                    }}
                    className="rounded-lg border border-ink-700 bg-ink-950/70 px-2 py-1.5 text-xs text-ink-100"
                  >
                    <option value="">all</option>
                    <option value="requires_approval">requires_approval</option>
                    <option value="completed">completed</option>
                    <option value="failed">failed</option>
                    <option value="timed_out">timed_out</option>
                    <option value="rejected">rejected</option>
                  </select>
                </div>
                <span className="text-[11px] text-ink-500">
                  Raw workflow payloads are not stored in execution history.
                </span>
              </div>

              {executionDetail && (
                <div className="rounded-xl border border-brand-400/30 bg-ink-900/70 p-3">
                  <div className="flex items-start justify-between gap-2">
                    <h3 className="text-xs font-semibold text-brand-100">
                      Execution detail - {executionDetail.execution_id}
                    </h3>
                    <button
                      type="button"
                      onClick={() => setExecutionDetail(null)}
                      className="text-ink-400 hover:text-ink-200"
                      aria-label="Close execution detail"
                    >
                      <X className="h-3.5 w-3.5" />
                    </button>
                  </div>
                  <p className="mt-1 break-all font-mono text-[10px] text-ink-500">
                    correlation {executionDetail.correlation_id}
                  </p>
                  <div className="mt-2 grid gap-1 text-[11px] text-ink-300 sm:grid-cols-2">
                    <div>Workflow: {executionDetail.workflow_id}</div>
                    <div>Status: {executionDetail.status}</div>
                    <div>Trigger: {executionDetail.trigger_source}</div>
                    <div>Attempts: {executionDetail.attempt_count}</div>
                    <div>
                      Retries: {executionDetail.retry_count}/{executionDetail.max_retries}
                    </div>
                    <div>Duration: {executionDetail.duration_ms ?? 0} ms</div>
                    {executionDetail.error_code && (
                      <div>Error: {executionDetail.error_code}</div>
                    )}
                  </div>
                  <pre className="mt-2 max-h-40 overflow-auto rounded-lg border border-ink-800 bg-ink-950/70 p-2 font-mono text-[10px] text-ink-400">
                    {JSON.stringify(executionDetail.result_summary || {}, null, 2)}
                  </pre>
                  <div className="mt-2 space-y-1">
                    {executionDetail.audit.map((event, index) => (
                      <div
                        key={index}
                        className="flex flex-wrap items-center gap-2 rounded-lg border border-ink-800/80 bg-ink-950/50 px-2 py-1 text-[10px] text-ink-400"
                      >
                        <span className="font-mono text-ink-300">{event.action}</span>
                        {event.status && (
                          <span className="rounded-full border border-ink-700 px-1.5 py-0.5">
                            {event.status}
                          </span>
                        )}
                        <span>{formatDate(event.created_at)}</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {loading && executions.length === 0 ? (
                <div className="flex items-center gap-2 text-xs text-ink-400">
                  <Loader2 className="h-4 w-4 animate-spin" /> Loading executions...
                </div>
              ) : executions.length === 0 ? (
                <p className="text-xs text-ink-400">No workflow executions recorded yet.</p>
              ) : (
                executions.map((execution) => (
                  <article
                    key={execution.execution_id}
                    className="rounded-xl border border-ink-800 bg-ink-900/50 p-3"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="min-w-0">
                        <h3 className="text-xs font-semibold text-ink-100">
                          {execution.workflow_id}{' '}
                          <span className="font-mono text-[10px] text-ink-500">
                            v{execution.workflow_version}
                          </span>
                        </h3>
                        <p className="mt-1 break-all font-mono text-[10px] text-ink-500">
                          execution {execution.execution_id}
                        </p>
                        <p className="mt-1 text-[11px] text-ink-400">
                          {formatDate(execution.created_at)} - {execution.duration_ms ?? 0} ms -
                          attempts {execution.attempt_count} - retries {execution.retry_count}/
                          {execution.max_retries}
                          {execution.error_code ? ` - error ${execution.error_code}` : ''}
                        </p>
                      </div>
                      <span
                        className={`rounded-full border px-2 py-0.5 text-[10px] font-medium ${statusBadgeClass(
                          execution.status,
                        )}`}
                      >
                        {execution.status}
                      </span>
                    </div>
                    <div className="mt-2 flex flex-wrap gap-2">
                      <button
                        type="button"
                        onClick={() => void viewExecution(execution.execution_id)}
                        disabled={busyKey === `exec-view-${execution.execution_id}`}
                        className={smallButtonClass}
                      >
                        {busyKey === `exec-view-${execution.execution_id}` ? (
                          <Loader2 className="h-3.5 w-3.5 animate-spin" />
                        ) : (
                          <Database className="h-3.5 w-3.5" />
                        )}
                        View details
                      </button>
                      {canRun &&
                        ['failed', 'timed_out'].includes(execution.status) &&
                        execution.retry_count < execution.max_retries && (
                          <button
                            type="button"
                            onClick={() => void retryExecutionRow(execution)}
                            disabled={busyKey === `exec-retry-${execution.execution_id}`}
                            className={primaryButtonClass}
                          >
                            {busyKey === `exec-retry-${execution.execution_id}` ? (
                              <Loader2 className="h-3.5 w-3.5 animate-spin" />
                            ) : (
                              <RotateCw className="h-3.5 w-3.5" />
                            )}
                            Retry
                          </button>
                        )}
                    </div>
                  </article>
                ))
              )}
            </div>
          )}

          {activeTab === 'webhooks' && canManage && (
            <div className="space-y-4">
              <form
                onSubmit={(event) => void createWebhook(event)}
                className="rounded-xl border border-ink-800 bg-ink-900/50 p-4"
              >
                <h3 className="text-xs font-semibold text-ink-100">
                  Create inbound webhook endpoint
                </h3>
                <p className="mt-1 text-[11px] text-ink-500">
                  Callers sign requests with HMAC-SHA256 over timestamp and body. The signing secret is stored encrypted and never shown again.
                </p>
                <div className="mt-3 grid gap-2 sm:grid-cols-2">
                  <input
                    type="text"
                    value={webhookName}
                    placeholder="Endpoint name"
                    onChange={(event) => setWebhookName(event.target.value)}
                    className={fieldClass}
                  />
                  <input
                    type="password"
                    autoComplete="new-password"
                    value={webhookSecret}
                    placeholder="Signing secret (min 16 chars)"
                    onChange={(event) => setWebhookSecret(event.target.value)}
                    className={fieldClass}
                  />
                </div>
                <button
                  type="submit"
                  disabled={busyKey === 'webhook-create'}
                  className={`${primaryButtonClass} mt-3`}
                >
                  {busyKey === 'webhook-create' ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <Plus className="h-3.5 w-3.5" />
                  )}
                  Create endpoint
                </button>
              </form>

              {loading && webhooks.length === 0 ? (
                <div className="flex items-center gap-2 text-xs text-ink-400">
                  <Loader2 className="h-4 w-4 animate-spin" /> Loading webhook endpoints...
                </div>
              ) : webhooks.length === 0 ? (
                <p className="text-xs text-ink-400">No webhook endpoints configured.</p>
              ) : (
                webhooks.map((endpoint) => (
                  <article
                    key={endpoint.endpoint_id}
                    className="rounded-xl border border-ink-800 bg-ink-900/50 p-3"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="min-w-0">
                        <h3 className="text-xs font-semibold text-ink-100">{endpoint.name}</h3>
                        <p className="mt-1 break-all font-mono text-[10px] text-ink-500">
                          POST {endpoint.inbound_path}
                        </p>
                        <p className="mt-1 text-[11px] text-ink-400">
                          secret version {endpoint.secret_version} -{' '}
                          {endpoint.secret_configured ? 'secret configured' : 'no secret stored'}
                        </p>
                      </div>
                      <span
                        className={`rounded-full border px-2 py-0.5 text-[10px] font-medium ${
                          endpoint.is_active
                            ? 'border-emerald-500/25 bg-emerald-500/10 text-emerald-300'
                            : 'border-rose-500/25 bg-rose-500/10 text-rose-300'
                        }`}
                      >
                        {endpoint.is_active ? 'active' : 'revoked'}
                      </span>
                    </div>

                    {endpoint.is_active && (
                      <div className="mt-3 space-y-2">
                        {rotateId === endpoint.endpoint_id ? (
                          <div className="flex flex-wrap gap-2">
                            <input
                              type="password"
                              autoComplete="new-password"
                              value={rotateSecret}
                              placeholder="New signing secret (min 16 chars)"
                              onChange={(event) => setRotateSecret(event.target.value)}
                              className={`${fieldClass} flex-1`}
                            />
                            <button
                              type="button"
                              onClick={() => void rotateWebhookSecret(endpoint)}
                              disabled={busyKey === `webhook-secret-${endpoint.endpoint_id}`}
                              className={primaryButtonClass}
                            >
                              {busyKey === `webhook-secret-${endpoint.endpoint_id}` ? (
                                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                              ) : (
                                <Save className="h-3.5 w-3.5" />
                              )}
                              Save secret
                            </button>
                            <button
                              type="button"
                              onClick={() => {
                                setRotateId(null);
                                setRotateSecret('');
                              }}
                              className={smallButtonClass}
                            >
                              Cancel
                            </button>
                          </div>
                        ) : (
                          <div className="flex flex-wrap gap-2">
                            <button
                              type="button"
                              onClick={() => {
                                setRotateId(endpoint.endpoint_id);
                                setRotateSecret('');
                              }}
                              className={smallButtonClass}
                            >
                              <Lock className="h-3.5 w-3.5" />
                              Rotate secret
                            </button>
                            <button
                              type="button"
                              onClick={() => void renameWebhook(endpoint)}
                              disabled={busyKey === `webhook-name-${endpoint.endpoint_id}`}
                              className={smallButtonClass}
                            >
                              <Pencil className="h-3.5 w-3.5" />
                              Rename
                            </button>
                            <button
                              type="button"
                              onClick={() => void deactivateWebhook(endpoint)}
                              disabled={busyKey === `webhook-delete-${endpoint.endpoint_id}`}
                              className={dangerButtonClass}
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                              Deactivate
                            </button>
                          </div>
                        )}
                      </div>
                    )}
                  </article>
                ))
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
