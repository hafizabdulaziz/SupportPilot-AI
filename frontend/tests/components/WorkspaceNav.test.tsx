import React from 'react';
import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { WorkspaceNav } from '../../src/components/WorkspaceNav.tsx';

function renderNav(overrides: Partial<React.ComponentProps<typeof WorkspaceNav>> = {}) {
  const onSelectView = vi.fn();
  const onOpenAgentSettings = vi.fn();
  const onOpenKnowledgeBase = vi.fn();
  const onOpenAutomation = vi.fn();
  render(
    <WorkspaceNav
      activeView="workspace"
      onSelectView={onSelectView}
      canConfigureAgents={false}
      onOpenAgentSettings={onOpenAgentSettings}
      canOpenKnowledge={false}
      onOpenKnowledgeBase={onOpenKnowledgeBase}
      canOpenAutomation={false}
      onOpenAutomation={onOpenAutomation}
      {...overrides}
    />,
  );
  return { onSelectView, onOpenAgentSettings, onOpenKnowledgeBase, onOpenAutomation };
}

describe('WorkspaceNav', () => {
  it('hides agent, knowledge and automation management entries from read-only roles', () => {
    renderNav();

    expect(screen.getByRole('button', { name: 'Dashboard' })).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Support' })).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Team' })).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Agents' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Knowledge' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Automation' })).toBeNull();
  });

  it('shows permitted management entries and wires their actions', () => {
    const callbacks = renderNav({
      canConfigureAgents: true,
      canOpenKnowledge: true,
      canOpenAutomation: true,
    });

    fireEvent.click(screen.getByRole('button', { name: 'Agents' }));
    fireEvent.click(screen.getByRole('button', { name: 'Knowledge' }));
    fireEvent.click(screen.getByRole('button', { name: 'Automation' }));
    fireEvent.click(screen.getByRole('button', { name: 'Dashboard' }));

    expect(callbacks.onOpenAgentSettings).toHaveBeenCalledTimes(1);
    expect(callbacks.onOpenKnowledgeBase).toHaveBeenCalledTimes(1);
    expect(callbacks.onOpenAutomation).toHaveBeenCalledTimes(1);
    expect(callbacks.onSelectView).toHaveBeenCalledWith('dashboard');
  });
});
