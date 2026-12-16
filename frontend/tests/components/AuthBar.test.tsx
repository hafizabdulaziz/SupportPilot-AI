import React from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import type { AuthState } from '../../src/auth/types.ts';

const stateRef = vi.hoisted(() => ({
  current: {} as AuthState,
}));
const logoutMock = vi.hoisted(() => vi.fn());
const switchCompanyMock = vi.hoisted(() => vi.fn());

vi.mock('../../src/auth/AuthContext.tsx', () => ({
  useAuthState: () => stateRef.current,
  useAuth: () => ({
    login: vi.fn(),
    logout: logoutMock,
    switchCompany: switchCompanyMock,
    refreshProfile: vi.fn(),
  }),
}));

import { AuthBar } from '../../src/components/AuthBar.tsx';
import { ProtectedRoute } from '../../src/auth/ProtectedRoute.tsx';

const WORKSPACE = 'confidential workspace content';

const AUTHENTICATED: AuthState = {
  status: 'authenticated',
  accessToken: 'token',
  user: {
    user_id: 1,
    email: 'owner@example.com',
    company_id: 2,
    company_name: 'Acme',
    role: 'owner',
    memberships: [
      { id: 1, user_id: 1, company_id: 2, role: 'owner', status: 'active' },
      { id: 2, user_id: 1, company_id: 3, role: 'admin', status: 'active' },
      { id: 3, user_id: 1, company_id: 4, role: 'agent', status: 'suspended' },
    ],
  },
  error: null,
  isBusy: false,
};

const UNAUTHENTICATED: AuthState = {
  status: 'unauthenticated',
  accessToken: null,
  user: null,
  error: null,
  isBusy: false,
};

describe('AuthBar', () => {
  beforeEach(() => {
    stateRef.current = { ...AUTHENTICATED };
    logoutMock.mockReset();
    logoutMock.mockImplementation(async () => {
      stateRef.current = { ...UNAUTHENTICATED };
      return true;
    });
    switchCompanyMock.mockReset();
    switchCompanyMock.mockResolvedValue(AUTHENTICATED.user);
  });

  it('shows the active company, role, email and only active memberships in the switcher', () => {
    render(<AuthBar />);

    expect(screen.getByText('Acme')).toBeTruthy();
    expect(screen.getByText('owner · owner@example.com')).toBeTruthy();
    const switcher = screen.getByLabelText('Switch company') as HTMLSelectElement;
    expect(switcher.options).toHaveLength(2);
    expect(screen.queryByText(/Company #4/)).toBeNull();
  });

  it('switches company through the authenticated session action', async () => {
    render(<AuthBar />);

    fireEvent.change(screen.getByLabelText('Switch company'), { target: { value: '3' } });
    await waitFor(() => expect(switchCompanyMock).toHaveBeenCalledWith(3));
  });

  it('signs out and removes the authenticated workspace from the screen', async () => {
    const { rerender } = render(
      <>
        <AuthBar />
        <ProtectedRoute>
          <div>{WORKSPACE}</div>
        </ProtectedRoute>
      </>,
    );

    expect(screen.getByText(WORKSPACE)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: /Sign out/ }));
    await waitFor(() => expect(logoutMock).toHaveBeenCalledTimes(1));

    rerender(
      <>
        <AuthBar />
        <ProtectedRoute>
          <div>{WORKSPACE}</div>
        </ProtectedRoute>
      </>,
    );

    expect(screen.getByRole('heading', { name: 'Sign in to your workspace' })).toBeTruthy();
    expect(screen.queryByText(WORKSPACE)).toBeNull();
    expect(screen.queryByText('owner@example.com')).toBeNull();
  });
});
