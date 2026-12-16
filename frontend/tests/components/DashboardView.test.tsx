import React from 'react';
import { describe, expect, it } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { DashboardView } from '../../src/components/DashboardView.tsx';
import type { AuthorizedRequest } from '../../src/services/n8nService.ts';
import type { DashboardAnalytics, DashboardSummary } from '../../src/types.ts';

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

describe('DashboardView', () => {
  it('renders real summary metrics, integration health and analytics', async () => {
    const { request } = requestFrom((path) =>
      path.includes('/summary') ? SUMMARY : ANALYTICS,
    );
    render(<DashboardView request={request} />);

    expect(await screen.findByText('Agent executions')).toBeTruthy();
    expect(screen.getByText('137')).toBeTruthy();
    expect(screen.getByText('Pending approvals')).toBeTruthy();
    expect(screen.getByText('Local Ollama Runtime')).toBeTruthy();
    expect(screen.getByText('configured')).toBeTruthy();
    expect(await screen.findByText('Daily activity (30 days)')).toBeTruthy();
  });

  it('shows loading first and a safe error state with retry', async () => {
    const { request } = requestFrom(() => {
      throw new Error('backend offline');
    });
    render(<DashboardView request={request} />);

    expect(screen.getByText(/Loading dashboard/)).toBeTruthy();
    expect((await screen.findAllByText('backend offline')).length).toBeGreaterThan(0);
    expect(screen.getByRole('button', { name: /Retry/ })).toBeTruthy();
  });

  it('presents unavailable metrics as not tracked instead of fabricated zeros', async () => {
    const { request } = requestFrom((path) =>
      path.includes('/summary') ? SUMMARY : ANALYTICS,
    );
    render(<DashboardView request={request} />);

    expect(await screen.findByText(/support_conversations · not tracked/)).toBeTruthy();
    expect(screen.getByText(/Chat conversations are stored in the browser/)).toBeTruthy();
    expect(screen.queryByText('Support conversations')).toBeNull();
  });

  it('keeps real summary data visible when analytics fails and shows the empty activity state', async () => {
    const { request } = requestFrom((path) => {
      if (path.includes('/summary')) return SUMMARY;
      throw new Error('analytics unavailable');
    });
    render(<DashboardView request={request} />);

    expect(await screen.findByText('137')).toBeTruthy();
    expect(await screen.findByText('analytics unavailable')).toBeTruthy();
    expect(screen.getByText('No operational activity in this window.')).toBeTruthy();
  });

  it('reloads with the selected date window', async () => {
    const { request, paths } = requestFrom((path) =>
      path.includes('/summary') ? SUMMARY : ANALYTICS,
    );
    render(<DashboardView request={request} />);
    await screen.findByText('Agent executions');

    fireEvent.click(screen.getByRole('button', { name: '7d' }));
    await waitFor(() =>
      expect(paths).toContain('/api/dashboard/summary?days=7'),
    );
  });
});
