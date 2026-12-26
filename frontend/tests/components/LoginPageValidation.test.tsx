import React from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { LoginPage } from '../../src/pages/LoginPage';
import { AuthContext } from '../../src/auth/AuthContext';
import type { AuthSession } from '../../src/auth/session';
import type { AuthState } from '../../src/auth/types';

const STATE: AuthState = {
  status: 'unauthenticated',
  accessToken: null,
  user: null,
  error: null,
  isBusy: false,
};

function renderLogin(login: AuthSession['login']) {
  const session = {
    getState: () => STATE,
    subscribe: () => () => {},
    login,
  } as unknown as AuthSession;

  return render(
    <AuthContext.Provider value={session}>
      <LoginPage />
    </AuthContext.Provider>,
  );
}

function submitForm() {
  const button = screen.getByRole('button', { name: /Sign in/ });
  const form = button.closest('form');
  expect(form).toBeTruthy();
  fireEvent.submit(form as HTMLFormElement);
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe('LoginPage validation', () => {
  it('blocks whitespace-only credentials before calling the backend', () => {
    const login = vi.fn();
    renderLogin(login);

    const button = screen.getByRole('button', { name: /Sign in/ }) as HTMLButtonElement;
    fireEvent.change(screen.getByLabelText('Email address'), {
      target: { value: 'owner@example.com' },
    });
    fireEvent.change(screen.getByLabelText('Password'), {
      target: { value: '   ' },
    });
    expect(button.disabled).toBe(true);

    submitForm();
    expect(screen.getByRole('alert').textContent).toBe('Enter your password.');
    expect(login).not.toHaveBeenCalled();
  });

  it('rejects an empty or malformed email with a safe message', () => {
    const login = vi.fn();
    renderLogin(login);

    submitForm();
    expect(screen.getByRole('alert').textContent).toBe('Enter your email address.');

    fireEvent.change(screen.getByLabelText('Email address'), {
      target: { value: 'not-an-email' },
    });
    fireEvent.change(screen.getByLabelText('Password'), {
      target: { value: 'secret-value' },
    });
    submitForm();
    expect(screen.getByRole('alert').textContent).toBe('Enter a valid email address.');
    expect(login).not.toHaveBeenCalled();
  });

  it('renders backend-safe validation and access-code errors from the session', async () => {
    const login = vi
      .fn()
      .mockRejectedValueOnce(new Error('Enter a valid email address.'))
      .mockRejectedValueOnce(new Error('Company access code is required.'));
    renderLogin(login);

    fireEvent.change(screen.getByLabelText('Email address'), {
      target: { value: 'owner@example.com' },
    });
    fireEvent.change(screen.getByLabelText('Password'), {
      target: { value: 'secret-value' },
    });
    fireEvent.click(screen.getByRole('button', { name: /Sign in/ }));
    expect(await screen.findByRole('alert')).toHaveProperty(
      'textContent',
      'Enter a valid email address.',
    );

    fireEvent.click(screen.getByRole('button', { name: /Sign in/ }));
    expect(await screen.findByRole('alert')).toHaveProperty(
      'textContent',
      'Company access code is required.',
    );
  });
  it('inspects a pasted invitation code from the login page', async () => {
    const token = 'a'.repeat(43);
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(
        JSON.stringify({
          company_name: 'Webora Digital',
          role: 'agent',
          email_hint: 'n***@example.com',
          expires_at: null,
          requires_registration: true,
        }),
        { status: 200, headers: { 'content-type': 'application/json' } },
      ),
    );
    renderLogin(vi.fn());

    fireEvent.click(screen.getByRole('button', { name: /Have an invitation code\?/ }));
    fireEvent.change(screen.getByLabelText('Invitation code'), { target: { value: token } });
    fireEvent.click(screen.getByRole('button', { name: 'Check' }));

    expect(await screen.findByText('Invitation to Webora Digital')).toBeTruthy();
    expect(screen.getByText(/role agent/)).toBeTruthy();
    expect(screen.getByRole('button', { name: /Create account & sign in/ })).toBeTruthy();
    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
    const [url, init] = fetchMock.mock.calls[0];
    expect(String(url)).toContain('/api/invitations/inspect');
    expect(init?.method).toBe('POST');
    expect(String(init?.body)).toContain(token);
  });
});
