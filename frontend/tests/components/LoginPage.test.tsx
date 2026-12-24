import React from 'react';
import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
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

describe('LoginPage', () => {
  it('presents email, password and the employee company access code clearly', () => {
    renderLogin(vi.fn());

    expect(screen.getByLabelText('Email address')).toBeTruthy();
    expect(screen.getByLabelText('Password')).toBeTruthy();
    const companyCode = screen.getByLabelText('Company access code');
    expect(companyCode).toBeTruthy();
    const help = screen.getByText(/Enter the access code for the company you belong to/);
    expect(help).toBeTruthy();
    expect(companyCode.getAttribute('aria-describedby')).toBe(help.getAttribute('id'));
  });

  it('keeps the sign-in button disabled until both fields are filled', () => {
    renderLogin(vi.fn());

    const button = screen.getByRole('button', { name: /Sign in/ }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);

    fireEvent.change(screen.getByLabelText('Email address'), {
      target: { value: 'owner@example.com' },
    });
    expect(button.disabled).toBe(true);

    fireEvent.change(screen.getByLabelText('Password'), {
      target: { value: 'correct horse battery staple' },
    });
    expect(button.disabled).toBe(false);
  });

  it('submits credentials, surfaces a friendly error and toggles password visibility', async () => {
    const login = vi.fn().mockRejectedValue(new Error('Invalid email or password.'));
    renderLogin(login);

    fireEvent.change(screen.getByLabelText('Email address'), {
      target: { value: 'owner@example.com' },
    });
    const password = screen.getByLabelText('Password') as HTMLInputElement;
    fireEvent.change(password, { target: { value: 'secret-value' } });
    fireEvent.change(screen.getByLabelText('Company access code'), {
      target: { value: 'company-code-value' },
    });
    expect(password.type).toBe('password');

    fireEvent.click(screen.getByRole('button', { name: 'Show password' }));
    expect(password.type).toBe('text');

    fireEvent.click(screen.getByRole('button', { name: /Sign in/ }));

    expect(await screen.findByRole('alert')).toHaveProperty(
      'textContent',
      'Invalid email or password.',
    );
    expect(login).toHaveBeenCalledWith(
      'owner@example.com',
      'secret-value',
      'company-code-value',
    );
  });
});
