import React from 'react';
import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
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

  it('renders nothing when closed', () => {
    const { container } = renderPanel({ open: false });
    expect(container.textContent).toBe('');
  });
});
