import React from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { CustomerAuthProvider } from '../../src/customer/CustomerAuthContext.tsx';
import { CustomerEntry } from '../../src/customer/CustomerEntry.tsx';

const ME = {
  customer_id: 3,
  email: 'new@example.com',
  full_name: 'New Customer',
  email_verified: true,
};

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

function stubFetch(handler: (url: string, init?: RequestInit) => Response | Promise<Response>) {
  const mock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) =>
    handler(String(input), init),
  );
  vi.stubGlobal('fetch', mock);
  return mock;
}

function renderEntry(onStaffLogin = vi.fn()) {
  return render(
    <CustomerAuthProvider>
      <CustomerEntry onStaffLogin={onStaffLogin} />
    </CustomerAuthProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('CustomerEntry', () => {
  it('starts on login and offers account creation plus staff sign-in', async () => {
    stubFetch((url) =>
      url.endsWith('/api/customer/auth/refresh')
        ? json({ detail: 'no session' }, 401)
        : json({ detail: 'unexpected' }, 404),
    );
    const onStaffLogin = vi.fn();
    renderEntry(onStaffLogin);

    expect(await screen.findByText('Welcome back')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Login' })).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Create Account' })).toBeTruthy();

    fireEvent.click(screen.getByRole('button', { name: /Company staff sign in/ }));
    expect(onStaffLogin).toHaveBeenCalledTimes(1);
  });

  it('validates matching passwords before calling the backend', async () => {
    const fetchMock = stubFetch((url) =>
      url.endsWith('/api/customer/auth/refresh')
        ? json({ detail: 'no session' }, 401)
        : json({ detail: 'unexpected' }, 404),
    );
    renderEntry();
    await screen.findByText('Welcome back');

    fireEvent.click(screen.getByRole('button', { name: 'Create Account' }));
    fireEvent.change(screen.getByLabelText('Full name'), { target: { value: 'New Customer' } });
    fireEvent.change(screen.getByLabelText('Email address'), {
      target: { value: 'new@example.com' },
    });
    fireEvent.change(screen.getByLabelText('Password'), {
      target: { value: 'long-enough-password' },
    });
    fireEvent.change(screen.getByLabelText('Confirm password'), {
      target: { value: 'different-password' },
    });
    fireEvent.click(screen.getByRole('button', { name: /Create account/ }));

    expect(await screen.findByText('Passwords do not match.')).toBeTruthy();
    expect(
      fetchMock.mock.calls.some(([url]) => String(url).endsWith('/api/customer/auth/register')),
    ).toBe(false);
  });

  it('moves to the verification screen after registration and submits the code', async () => {
    const fetchMock = stubFetch((url) => {
      if (url.endsWith('/api/customer/auth/refresh')) return json({ detail: 'no session' }, 401);
      if (url.endsWith('/api/customer/auth/register'))
        return json(
          { message: 'pending', email: 'new@example.com', verification_required: true },
          201,
        );
      if (url.endsWith('/api/customer/auth/verify-email'))
        return json({ access_token: 'verified', token_type: 'bearer' });
      if (url.endsWith('/api/customer/auth/me')) return json(ME);
      return json({ detail: 'unexpected' }, 404);
    });
    renderEntry();
    await screen.findByText('Welcome back');

    fireEvent.click(screen.getByRole('button', { name: 'Create Account' }));
    fireEvent.change(screen.getByLabelText('Full name'), { target: { value: 'New Customer' } });
    fireEvent.change(screen.getByLabelText('Email address'), {
      target: { value: 'new@example.com' },
    });
    fireEvent.change(screen.getByLabelText('Password'), {
      target: { value: 'long-enough-password' },
    });
    fireEvent.change(screen.getByLabelText('Confirm password'), {
      target: { value: 'long-enough-password' },
    });
    fireEvent.click(screen.getByRole('button', { name: /Create account/ }));

    expect(await screen.findByText('Verify your email')).toBeTruthy();
    fireEvent.change(screen.getByLabelText('Verification code'), {
      target: { value: '123456' },
    });
    fireEvent.click(screen.getByRole('button', { name: /Verify and continue/ }));

    await vi.waitFor(() => {
      const verifyCall = fetchMock.mock.calls.find(([url]) =>
        String(url).endsWith('/api/customer/auth/verify-email'),
      );
      expect(verifyCall).toBeTruthy();
      expect(JSON.parse(String(verifyCall?.[1]?.body))).toEqual({
        email: 'new@example.com',
        code: '123456',
      });
    });
  });

  it('shows a safe message for invalid credentials', async () => {
    stubFetch((url) => {
      if (url.endsWith('/api/customer/auth/refresh')) return json({ detail: 'no session' }, 401);
      if (url.endsWith('/api/customer/auth/login'))
        return json({ detail: 'Invalid email or password.' }, 401);
      return json({ detail: 'unexpected' }, 404);
    });
    renderEntry();
    await screen.findByText('Welcome back');

    fireEvent.change(screen.getByLabelText('Email address'), {
      target: { value: 'new@example.com' },
    });
    fireEvent.change(screen.getByLabelText('Password'), {
      target: { value: 'wrong-password' },
    });
    fireEvent.click(screen.getByRole('button', { name: /Sign in/ }));

    expect(await screen.findByText('Invalid email or password.')).toBeTruthy();
  });
});
