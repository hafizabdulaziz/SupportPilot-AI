import React from 'react';
import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { SettingsView } from '../../src/components/SettingsView';
import { AgentStudioView } from '../../src/components/AgentStudioView';
import type { MeResponse } from '../../src/auth/types';
import type { AuthorizedRequest } from '../../src/services/n8nService';
import type { AgentOut, CompanyProfile } from '../../src/types';

const USER: MeResponse = {
  user_id: 1,
  email: 'owner@example.com',
  company_id: 2,
  company_name: 'Acme',
  role: 'owner',
  memberships: [{ id: 1, user_id: 1, company_id: 2, role: 'owner', status: 'active' }],
};

const PROFILE: CompanyProfile = {
  id: 2,
  name: 'Acme',
  slug: 'acme',
  status: 'active',
  created_at: '2026-01-01T00:00:00',
  updated_at: '2026-01-02T00:00:00',
  my_membership_id: 1,
  my_role: 'owner',
  my_membership_status: 'active',
  member_count: 4,
};

const AVAILABLE_AGENT: AgentOut = {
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
};

const DISABLED_AGENT: AgentOut = {
  ...AVAILABLE_AGENT,
  id: 'order_support',
  name: 'Order Support Agent',
  description: 'Handles order questions.',
  enabled: false,
  available: false,
  settings: { knowledge_enabled: false, handoff_enabled: false },
};

describe('SettingsView', () => {
  it('loads the real company profile and exposes functional preferences', async () => {
    const onNavigate = vi.fn();
    const onToggleSidebar = vi.fn();
    const request = (async (path: string) => {
      if (path === '/api/company') return PROFILE;
      throw new Error(`unexpected path ${path}`);
    }) as AuthorizedRequest;

    render(
      <SettingsView
        user={USER}
        request={request}
        onNavigate={onNavigate}
        onLogout={() => {}}
        isBusy={false}
        sidebarCollapsed={false}
        onToggleSidebarCollapsed={onToggleSidebar}
      />,
    );

    expect(screen.getByRole('heading', { name: 'Workspace' })).toBeTruthy();
    expect((await screen.findAllByText('Acme')).length).toBeGreaterThan(0);
    expect(screen.getByText('acme')).toBeTruthy();
    expect(screen.getByText('4')).toBeTruthy();

    fireEvent.click(screen.getByRole('checkbox', { name: 'Collapse navigation sidebar' }));
    expect(onToggleSidebar).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole('button', { name: /Agent Studio/ }));
    expect(onNavigate).toHaveBeenCalledWith('agents');
  });
});

describe('AgentStudioView', () => {
  it('filters agents, expands configuration and saves through the real API', async () => {
    const onUpdated = vi.fn();
    const request = (async (path: string, init?: RequestInit) => {
      if (path.startsWith('/api/agents/executions')) return [];
      if (path === '/api/agents/customer_support/config' && init?.method === 'PUT') {
        return { ...AVAILABLE_AGENT, enabled: false, available: false };
      }
      throw new Error(`unexpected path ${path}`);
    }) as AuthorizedRequest;

    render(
      <AgentStudioView
        agents={[AVAILABLE_AGENT, DISABLED_AGENT]}
        isLoading={false}
        loadError={null}
        request={request}
        canConfigure
        canExecute
        onReload={() => {}}
        onAgentUpdated={onUpdated}
      />,
    );

    expect(screen.getByText('Customer Support Agent')).toBeTruthy();
    expect(screen.getByText('Order Support Agent')).toBeTruthy();

    fireEvent.change(screen.getByLabelText('Search agents'), {
      target: { value: 'order questions' },
    });
    expect(screen.queryByText('Customer Support Agent')).toBeNull();
    expect(screen.getByText('Order Support Agent')).toBeTruthy();

    fireEvent.change(screen.getByLabelText('Search agents'), { target: { value: '' } });
    fireEvent.click(screen.getAllByText('Configure & test')[0]);

    expect(screen.getByText('Company configuration')).toBeTruthy();
    expect(screen.getByText('Test this agent')).toBeTruthy();
    expect(screen.getByText('order_lookup')).toBeTruthy();

    fireEvent.click(screen.getByRole('checkbox', { name: 'Enable for this company' }));
    fireEvent.click(screen.getByRole('button', { name: /Save configuration/ }));

    await waitFor(() => expect(onUpdated).toHaveBeenCalledTimes(1));
    expect(onUpdated.mock.calls[0][0]).toMatchObject({ id: 'customer_support', enabled: false });
  });
});
