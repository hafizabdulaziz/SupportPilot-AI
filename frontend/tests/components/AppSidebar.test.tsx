import React from 'react';
import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { AppSidebar } from '../../src/components/layout/AppSidebar';
import { NAV_ITEMS } from '../../src/navigation';
import { AuthContext } from '../../src/auth/AuthContext';
import type { AuthSession } from '../../src/auth/session';
import type { MeResponse } from '../../src/auth/types';

const USER: MeResponse = {
  user_id: 7,
  email: 'abdul.aziz@example.com',
  company_id: 3,
  company_name: 'SupportPilot Demo',
  role: 'owner',
  memberships: [
    { id: 11, user_id: 7, company_id: 3, role: 'owner', status: 'active' },
  ],
};

function renderSidebar(ui: React.ReactElement) {
  const session = {
    getState: () => ({
      status: 'authenticated',
      accessToken: 'test-token',
      user: USER,
      error: null,
      isBusy: false,
    }),
    subscribe: () => () => {},
    blob: vi.fn(),
  } as unknown as AuthSession;
  return render(<AuthContext.Provider value={session}>{ui}</AuthContext.Provider>);
}

describe('AppSidebar', () => {
  it('renders only the provided permission-filtered items and navigates', () => {
    const onNavigate = vi.fn();
    const items = NAV_ITEMS.filter((item) =>
      ['dashboard', 'agents', 'settings'].includes(item.id),
    );

    renderSidebar(
      <AppSidebar
        items={items}
        activeView="dashboard"
        onNavigate={onNavigate}
        onOpenProfile={() => {}}
        user={USER}
        collapsed={false}
        onToggleCollapsed={() => {}}
        mobileOpen={false}
        onCloseMobile={() => {}}
      />,
    );

    expect(screen.getByText('Dashboard')).toBeTruthy();
    expect(screen.getByText('Agent Studio')).toBeTruthy();
    expect(screen.getByText('Settings')).toBeTruthy();
    // Permission-filtered items are absent.
    expect(screen.queryByText('Workflow Builder')).toBeNull();

    const dashboard = screen.getByRole('button', { name: /Dashboard/ });
    expect(dashboard.getAttribute('aria-current')).toBe('page');

    fireEvent.click(screen.getByRole('button', { name: /Agent Studio/ }));
    expect(onNavigate).toHaveBeenCalledWith('agents');
  });

  it('shows the authenticated identity and closes the mobile drawer', () => {
    const onCloseMobile = vi.fn();
    renderSidebar(
      <AppSidebar
        items={NAV_ITEMS.slice(0, 2)}
        activeView="dashboard"
        onNavigate={() => {}}
        onOpenProfile={() => {}}
        user={USER}
        collapsed={false}
        onToggleCollapsed={() => {}}
        mobileOpen
        onCloseMobile={onCloseMobile}
      />,
    );

    expect(screen.getByText('abdul.aziz@example.com')).toBeTruthy();
    expect(screen.getByText(/owner · SupportPilot Demo/)).toBeTruthy();

    fireEvent.click(screen.getByRole('button', { name: 'Close navigation' }));
    expect(onCloseMobile).toHaveBeenCalled();
  });
});
