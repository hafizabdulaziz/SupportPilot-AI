import React from 'react';
import { describe, expect, it } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { DashboardView } from '../../src/components/DashboardView.tsx';
import type { MeResponse } from '../../src/auth/types.ts';
import type { AuthorizedRequest } from '../../src/services/n8nService.ts';
import type { AgentOut, DashboardAnalytics, DashboardSummary } from '../../src/types.ts';

const USER: MeResponse = {
  user_id: 1,
  email: 'abdul.aziz@example.com',
  company_id: 2,
  company_name: 'Acme',
  role: 'owner',
  memberships: [{ id: 1, user_id: 1, company_id: 2, role: 'owner', status: 'active' }],
};

const AGENTS: AgentOut[] = [
  {
    id: 'customer_support',
    name: 'Customer Support Agent',
    description: 'Handles general support questions.',
    version: '1.0.0',
    status: 'active',
    capabilities: ['general_support'],
    supported_categories: ['general'],
    tools: [{ name: 'order_lookup', description: 'Looks up an order.', version: '1.0.0' }],
    input_contract: { message: 'string' },
    output_contract: { response: 'string' },
    enabled: true,
    available: true,
    settings: { knowledge_enabled: true, handoff_enabled: true },
    updated_at: null,
  },
];

const SUMMARY: DashboardSummary = {
  generated_at: '2026-02-01T10:00:00',
  window_days: 30,
  team: { total_members: 6, active_members: 5, pending_invites: 1, active_owners: 2 },
  agents: {
    total_executions: 137,
    completed: 120,
    failed: 12,
    timed_out: 3,
    running: 2,
    requires_human_review: 7,
    average_duration_ms: 1250,
    last_execution_at: '2026-02-01T09:00:00',
  },
  workflows: {
    total_executions: 42,
    completed: 33,
    failed: 4,
    timed_out: 1,
    rejected: 1,
    requires_approval: 3,
    pending_approvals: 9,
  },
  knowledge: {
    knowledge_bases: 2,
    documents: 23,
    documents_completed: 20,
    documents_processing: 2,
    documents_failed: 1,
    chunks: 61,
    retrievals: 11,
  },
  integrations: [
    {
      id: 'ollama_local',
      name: 'Local Ollama Runtime',
      status: 'configured',
      enabled: true,
      credential_configured: false,
      last_test_status: 'connected',
      last_test_error_code: null,
      last_tested_at: null,
    },
  ],
  webhooks: { active_endpoints: 1, deliveries_received: 8 },
  recent_activity: [],
  unavailable_metrics: [
    {
      key: 'support_conversations',
      reason: 'Chat conversations are stored in the browser.',
    },
  ],
};

const ANALYTICS: DashboardAnalytics = {
  window_days: 30,
  points: [
    {
      date: '2026-02-01',
      agent_executions: 2,
      agent_failures: 0,
      workflow_executions: 1,
      workflow_failures: 0,
      knowledge_retrievals: 1,
      approvals_requested: 0,
    },
  ],
};

function requestFrom(
  handler: (path: string) => unknown,
): { request: AuthorizedRequest; paths: string[] } {
  const paths: string[] = [];
  const request = (async (path: string) => {
    paths.push(path);
    return handler(path);
  }) as AuthorizedRequest;
  return { request, paths };
}

function renderDashboard(request: AuthorizedRequest) {
  return render(
    <DashboardView
      request={request}
      user={USER}
      agents={AGENTS}
      onNavigate={() => {}}
    />,
  );
}

describe('DashboardView', () => {
  it('renders real summary metrics, integration health and analytics', async () => {
    const { request } = requestFrom((path) =>
      path.includes('/summary') ? SUMMARY : ANALYTICS,
    );
    renderDashboard(request);

    expect(await screen.findByText('Tasks completed')).toBeTruthy();
    expect(screen.getByText('153')).toBeTruthy();
    expect(screen.getByText('Pending approvals')).toBeTruthy();
    expect(screen.getByText('1.3 s')).toBeTruthy();
    expect(screen.getByText('Local Ollama Runtime')).toBeTruthy();
    expect(screen.getByText('Configured')).toBeTruthy();
    expect(screen.getByText('Agent executions')).toBeTruthy();
    expect(screen.getAllByText('Customer Support Agent').length).toBeGreaterThan(0);
  });

  it('keeps the shell visible and shows a safe error state with retry', async () => {
    const { request } = requestFrom(() => {
      throw new Error('backend offline');
    });
    renderDashboard(request);

    expect(screen.getByText(/Welcome back/)).toBeTruthy();
    expect((await screen.findAllByText('backend offline')).length).toBeGreaterThan(0);
    expect(screen.getAllByRole('button', { name: /Retry/ }).length).toBeGreaterThan(0);
  });

  it('presents unavailable metrics as not tracked instead of fabricated zeros', async () => {
    const { request } = requestFrom((path) =>
      path.includes('/summary') ? SUMMARY : ANALYTICS,
    );
    renderDashboard(request);

    expect(await screen.findByText('support_conversations')).toBeTruthy();
    expect(screen.getByText(/Chat conversations are stored in the browser/)).toBeTruthy();
    expect(screen.getByText('Not tracked by the backend')).toBeTruthy();
    expect(screen.queryByText('Support conversations')).toBeNull();
  });

  it('keeps real summary data visible when analytics fails and shows the empty activity state', async () => {
    const { request } = requestFrom((path) => {
      if (path.includes('/summary')) return SUMMARY;
      throw new Error('analytics unavailable');
    });
    renderDashboard(request);

    expect(await screen.findByText('Local Ollama Runtime')).toBeTruthy();
    expect((await screen.findAllByText('analytics unavailable')).length).toBeGreaterThan(0);
    expect(screen.getByText('No operational activity in this window.')).toBeTruthy();
  });

  it('reports workflow, execution-history and AI status failures instead of showing zeros or loading forever', async () => {
    const { request } = requestFrom((path) => {
      if (path.includes('/summary')) return SUMMARY;
      if (path.includes('/analytics')) return ANALYTICS;
      throw new Error('registry unavailable');
    });
    renderDashboard(request);

    expect(await screen.findByText('Execution history unavailable')).toBeTruthy();
    expect(screen.getByText('Status unavailable')).toBeTruthy();
    expect(screen.getAllByText('registry unavailable').length).toBeGreaterThan(0);
  });

  it('reloads with the selected date window', async () => {
    const { request, paths } = requestFrom((path) =>
      path.includes('/summary') ? SUMMARY : ANALYTICS,
    );
    renderDashboard(request);
    await screen.findByText('Tasks completed');

    fireEvent.click(screen.getByRole('button', { name: '7d' }));
    await waitFor(() => expect(paths).toContain('/api/dashboard/summary?days=7'));
  });
});
