import React from 'react';
import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { AgentSettingsPanel } from '../../src/components/AgentSettingsPanel.tsx';
import type { AuthorizedRequest } from '../../src/services/n8nService.ts';
import type { AgentOut } from '../../src/types.ts';

const AGENT: AgentOut = {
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

const request = (async () => AGENT) as AuthorizedRequest;

function renderPanel(overrides: Partial<React.ComponentProps<typeof AgentSettingsPanel>> = {}) {
  return render(
    <AgentSettingsPanel
      open
      agents={[AGENT]}
      isLoading={false}
      loadError={null}
      request={request}
      onClose={() => {}}
      onAgentUpdated={() => {}}
      onReload={() => {}}
      {...overrides}
    />,
  );
}

describe('AgentSettingsPanel', () => {
  it('renders agent details, tools and company-scoped controls', () => {
    renderPanel();
    expect(screen.getByText('Order Support Agent')).toBeTruthy();
    expect(screen.getByText(/order_support · v1.0.0/)).toBeTruthy();
    expect(screen.getByText('lookup_order')).toBeTruthy();
    expect(screen.getByLabelText('Enable Order Support Agent')).toBeTruthy();
    expect(screen.getByLabelText('Allow fallback for Order Support Agent')).toBeTruthy();
    expect(screen.getByLabelText('Use knowledge base for Order Support Agent')).toBeTruthy();
    expect(screen.getByRole('button', { name: /Save changes/ })).toBeTruthy();
  });

  it('renders loading, error and empty states', () => {
    const { rerender } = renderPanel({ isLoading: true, agents: [] });
    expect(screen.getByText('Loading agents...')).toBeTruthy();

    rerender(
      <AgentSettingsPanel
        open
        agents={[]}
        isLoading={false}
        loadError="Could not load agents."
        request={request}
        onClose={() => {}}
        onAgentUpdated={() => {}}
        onReload={() => {}}
      />,
    );
    expect(screen.getByText('Could not load agents.')).toBeTruthy();
    expect(screen.getByRole('button', { name: /Try again/ })).toBeTruthy();

    rerender(
      <AgentSettingsPanel
        open
        agents={[]}
        isLoading={false}
        loadError={null}
        request={request}
        onClose={() => {}}
        onAgentUpdated={() => {}}
        onReload={() => {}}
      />,
    );
    expect(screen.getByText('No agents are registered yet.')).toBeTruthy();
  });

  it('saves changed company-scoped configuration and reports the updated agent', async () => {
    const calls: { path: string; method?: string; body?: unknown }[] = [];
    const updatedAgent: AgentOut = {
      ...AGENT,
      enabled: false,
      available: false,
      settings: { handoff_enabled: true, knowledge_enabled: true },
    };
    const request = (async (path: string, init?: RequestInit) => {
      calls.push({
        path,
        method: init?.method,
        body: init?.body ? JSON.parse(String(init.body)) : undefined,
      });
      return updatedAgent;
    }) as AuthorizedRequest;
    const onAgentUpdated = vi.fn();

    renderPanel({ request, onAgentUpdated });
    const saveButton = screen.getByRole('button', { name: /Save changes/ }) as HTMLButtonElement;
    expect(saveButton.disabled).toBe(true);

    fireEvent.click(screen.getByLabelText('Enable Order Support Agent'));
    expect(saveButton.disabled).toBe(false);
    fireEvent.click(saveButton);

    expect(await screen.findByText('Configuration saved.')).toBeTruthy();
    await waitFor(() => expect(onAgentUpdated).toHaveBeenCalledWith(updatedAgent));
    expect(calls).toHaveLength(1);
    expect(calls[0].path).toBe('/api/agents/order_support/config');
    expect(calls[0].method).toBe('PUT');
    expect(calls[0].body).toEqual({
      enabled: false,
      settings: { handoff_enabled: true, knowledge_enabled: true },
    });
  });

  it('renders nothing when closed', () => {
    const { container } = renderPanel({ open: false });
    expect(container.textContent).toBe('');
  });
});
