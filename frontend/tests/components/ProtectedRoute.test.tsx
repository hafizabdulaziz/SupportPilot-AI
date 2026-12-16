import React from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import type { AuthState } from '../../src/auth/types.ts';

const stateRef = vi.hoisted(() => ({
  current: {
    status: 'initializing',
    accessToken: null,
    user: null,
    error: null,
    isBusy: false,
  } as AuthState,
}));

vi.mock('../../src/auth/AuthContext.tsx', () => ({
  useAuthState: () => stateRef.current,
  useAuth: () => ({ login: vi.fn(), logout: vi.fn(), switchCompany: vi.fn() }),
}));

import { ProtectedRoute } from '../../src/auth/ProtectedRoute.tsx';

const WORKSPACE = 'confidential workspace content';

describe('ProtectedRoute', () => {
  beforeEach(() => {
    stateRef.current = {
      status: 'initializing',
      accessToken: null,
      user: null,
      error: null,
      isBusy: false,
    };
  });

  it('shows a loading state during hydration and never the workspace', () => {
    render(
      <ProtectedRoute>
        <div>{WORKSPACE}</div>
      </ProtectedRoute>,
    );
    expect(screen.getByText(/Preparing your secure workspace/)).toBeTruthy();
    expect(screen.queryByText(WORKSPACE)).toBeNull();
  });

  it('renders the login page (not the workspace) when unauthenticated', () => {
    stateRef.current = {
      status: 'unauthenticated',
      accessToken: null,
      user: null,
      error: null,
      isBusy: false,
    };
    render(
      <ProtectedRoute>
        <div>{WORKSPACE}</div>
      </ProtectedRoute>,
    );
    expect(screen.getByRole('heading', { name: 'Sign in to your workspace' })).toBeTruthy();
    expect(screen.queryByText(WORKSPACE)).toBeNull();
  });

  it('renders the login page without leaking workspace data after session expiry', () => {
    stateRef.current = {
      status: 'unauthenticated',
      accessToken: null,
      user: null,
      error: 'Your session has expired. Please sign in again.',
      isBusy: false,
    };
    render(
      <ProtectedRoute>
        <div>{WORKSPACE}</div>
      </ProtectedRoute>,
    );
    expect(screen.getByRole('heading', { name: 'Sign in to your workspace' })).toBeTruthy();
    expect(screen.queryByText(WORKSPACE)).toBeNull();
  });

  it('renders the workspace only for an authenticated session', () => {
    stateRef.current = {
      status: 'authenticated',
      accessToken: 'token',
      user: {
        user_id: 1,
        email: 'agent@example.com',
        company_id: 2,
        company_name: 'Acme',
        role: 'agent',
        memberships: [],
      },
      error: null,
      isBusy: false,
    };
    render(
      <ProtectedRoute>
        <div>{WORKSPACE}</div>
      </ProtectedRoute>,
    );
    expect(screen.getByText(WORKSPACE)).toBeTruthy();
    expect(screen.queryByRole('heading', { name: 'Sign in to your workspace' })).toBeNull();
  });
});
