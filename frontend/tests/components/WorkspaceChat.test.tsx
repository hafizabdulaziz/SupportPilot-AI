import React from 'react';
import { beforeAll, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { ChatArea } from '../../src/components/ChatArea.tsx';
import { Sidebar } from '../../src/components/Sidebar.tsx';
import type { AgentOut, Conversation } from '../../src/types.ts';

beforeAll(() => {
  // jsdom does not implement scrollIntoView, which ChatArea calls on updates.
  Element.prototype.scrollIntoView = vi.fn();
});

const AGENTS: AgentOut[] = [
  {
    id: 'customer_support',
    name: 'Customer Support Agent',
    description: 'General support',
    version: '1.0.0',
    status: 'active',
    capabilities: ['general_support'],
    supported_categories: ['general_support'],
    tools: [],
    input_contract: {},
    output_contract: {},
    enabled: true,
    available: true,
    settings: {},
  },
  {
    id: 'disabled_agent',
    name: 'Disabled Agent',
    description: 'Unavailable',
    version: '1.0.0',
    status: 'inactive',
    capabilities: [],
    supported_categories: [],
    tools: [],
    input_contract: {},
    output_contract: {},
    enabled: false,
    available: false,
    settings: {},
  },
];

const CONVERSATIONS: Conversation[] = [
  {
    id: 'conv-1',
    title: 'Refund question',
    messages: [
      {
        id: 'm1',
        sender: 'user',
        text: 'What is the refund window?',
        timestamp: new Date('2026-01-01T10:00:00Z'),
      },
      {
        id: 'm2',
        sender: 'assistant',
        text: 'The company policy allows 30 days.',
        timestamp: new Date('2026-01-01T10:00:05Z'),
        agentId: 'customer_support',
        agentName: 'Customer Support Agent',
      },
    ],
    updatedAt: new Date('2026-01-01T10:00:05Z'),
  },
  {
    id: 'conv-2',
    title: 'Delivery status',
    messages: [],
    updatedAt: new Date('2026-01-02T10:00:00Z'),
  },
];

function renderChat(overrides: Partial<React.ComponentProps<typeof ChatArea>> = {}) {
  const onSelectAgent = vi.fn();
  const onSendMessage = vi.fn();
  render(
    <ChatArea
      activeConversation={CONVERSATIONS[0]}
      onSendMessage={onSendMessage}
      onSelectPrompt={() => {}}
      onRetryMessage={() => {}}
      isLoading={false}
      onOpenSidebar={() => {}}
      agents={AGENTS}
      agentsLoading={false}
      agentsError={null}
      selectedAgentId={null}
      onSelectAgent={onSelectAgent}
      canConfigureAgents={false}
      onOpenAgentSettings={() => {}}
      canExecute={true}
      canOpenKnowledge={false}
      onOpenKnowledgeBase={() => {}}
      canManageKnowledge={false}
      canOpenAutomation={false}
      onOpenAutomation={() => {}}
      {...overrides}
    />,
  );
  return { onSelectAgent, onSendMessage };
}

describe('ChatArea', () => {
  it('shows the active conversation and only available agents in the selector', () => {
    const { onSelectAgent } = renderChat();

    expect(screen.getByRole('heading', { name: 'Refund question' })).toBeTruthy();
    expect(screen.getByText('The company policy allows 30 days.')).toBeTruthy();

    const selector = screen.getByLabelText('Select support agent') as HTMLSelectElement;
    const labels = Array.from(selector.options).map((option) => option.textContent);
    expect(labels).toContain('Auto routing');
    expect(labels).toContain('Customer Support Agent');
    expect(labels).not.toContain('Disabled Agent');

    fireEvent.change(selector, { target: { value: 'customer_support' } });
    expect(onSelectAgent).toHaveBeenCalledWith('customer_support');
  });

  it('does not display an unbacked connection or security status badge', () => {
    renderChat();
    expect(screen.queryByText(/secure gateway/i)).toBeNull();
  });

  it('disables message input with a truthful notice for read-only roles', () => {
    renderChat({ canExecute: false });

    expect(
      screen.getByText(/read-only access\. Agent execution is disabled/i),
    ).toBeTruthy();
    const input = screen.getByPlaceholderText(/read-only access/i) as HTMLTextAreaElement;
    expect(input.disabled).toBe(true);
  });
});

describe('Sidebar', () => {
  function renderSidebar(overrides: Partial<React.ComponentProps<typeof Sidebar>> = {}) {
    const onSelectConversation = vi.fn();
    const onDeleteConversation = vi.fn();
    render(
      <Sidebar
        conversations={CONVERSATIONS}
        activeConversationId="conv-1"
        onSelectConversation={onSelectConversation}
        onNewConversation={() => {}}
        onDeleteConversation={onDeleteConversation}
        onClearAll={() => {}}
        isOpen={false}
        onClose={() => {}}
        {...overrides}
      />,
    );
    return { onSelectConversation, onDeleteConversation };
  }

  it('exposes conversations as keyboard-focusable buttons with current state', () => {
    const { onSelectConversation, onDeleteConversation } = renderSidebar();

    const active = screen.getByRole('button', { name: 'Refund question' });
    expect(active.getAttribute('aria-current')).toBe('true');
    fireEvent.click(active);
    expect(onSelectConversation).toHaveBeenCalledWith('conv-1');

    const other = screen.getByRole('button', { name: 'Delivery status' });
    expect(other.getAttribute('aria-current')).toBeNull();
    fireEvent.click(other);
    expect(onSelectConversation).toHaveBeenCalledWith('conv-2');

    fireEvent.click(screen.getByRole('button', { name: 'Delete Refund question' }));
    expect(onDeleteConversation).toHaveBeenCalledTimes(1);
    expect(onDeleteConversation.mock.calls[0][0]).toBe('conv-1');
  });

  it('filters conversations by title and reports empty matches', () => {
    renderSidebar();

    const filter = screen.getByLabelText('Filter conversations');
    fireEvent.change(filter, { target: { value: 'refund' } });
    expect(screen.getByRole('button', { name: 'Refund question' })).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Delivery status' })).toBeNull();

    fireEvent.change(filter, { target: { value: 'missing' } });
    expect(screen.getByText(/no conversation matches/i)).toBeTruthy();
  });
});
