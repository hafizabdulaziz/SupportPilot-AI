import React from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen } from '@testing-library/react';
import { CustomerAuthProvider } from '../../src/customer/CustomerAuthContext.tsx';
import { CustomerEntry } from '../../src/customer/CustomerEntry.tsx';

const ME = {
  customer_id: 3,
  email: 'new@example.com',
  full_name: 'New Customer',
  email_verified: true,
  returning_customer: false,
  theme_preference: 'dark',
};

function json(body: unknown, status = 200, extraHeaders: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json', ...extraHeaders },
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

    expect(await screen.findByText('Sign in to your account')).toBeTruthy();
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
    await screen.findByText('Sign in to your account');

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
    await screen.findByText('Sign in to your account');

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
    await screen.findByText('Sign in to your account');

    fireEvent.change(screen.getByLabelText('Email address'), {
      target: { value: 'new@example.com' },
    });
    fireEvent.change(screen.getByLabelText('Password'), {
      target: { value: 'wrong-password' },
    });
    fireEvent.click(screen.getByRole('button', { name: /Sign in/ }));

    expect(await screen.findByText('Invalid email or password.')).toBeTruthy();
  });

  it('prevents duplicate registration submissions and shows loading state', async () => {
    let resolveRegister!: (response: Response) => void;
    const pendingRegister = new Promise<Response>((resolve) => {
      resolveRegister = resolve;
    });
    const fetchMock = stubFetch((url) => {
      if (url.endsWith('/api/customer/auth/refresh')) return json({ detail: 'no session' }, 401);
      if (url.endsWith('/api/customer/auth/register')) return pendingRegister;
      return json({ detail: 'unexpected' }, 404);
    });
    renderEntry();
    await screen.findByText('Sign in to your account');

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

    const form = screen.getByRole('button', { name: /Create account/ }).closest('form')!;
    fireEvent.submit(form);
    fireEvent.submit(form);

    const createButton = (await screen.findByRole('button', {
      name: /Creating account/,
    })) as HTMLButtonElement;
    expect(createButton.disabled).toBe(true);
    const registerCalls = fetchMock.mock.calls.filter(([url]) =>
      String(url).endsWith('/api/customer/auth/register'),
    );
    expect(registerCalls).toHaveLength(1);

    await act(async () => {
      resolveRegister(
        json(
          {
            message: 'pending',
            email: 'new@example.com',
            verification_required: true,
            resend_cooldown_seconds: 60,
          },
          201,
        ),
      );
    });
    expect(await screen.findByText('Verify your email')).toBeTruthy();
    expect(
      (screen.getByRole('button', { name: /Resend code in \d+s/ }) as HTMLButtonElement).disabled,
    ).toBe(true);
  });

  it('recovers a duplicate pending registration into the verify screen', async () => {
    stubFetch((url) => {
      if (url.endsWith('/api/customer/auth/refresh')) return json({ detail: 'no session' }, 401);
      if (url.endsWith('/api/customer/auth/register'))
        return json(
          { detail: 'An account with this email is awaiting verification.' },
          409,
          { 'x-customer-auth-code': 'verification_pending' },
        );
      return json({ detail: 'unexpected' }, 404);
    });
    renderEntry();
    await screen.findByText('Sign in to your account');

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
    expect(
      screen.getByText(/This email is awaiting verification/),
    ).toBeTruthy();
    expect(screen.getByLabelText('Verification code')).toBeTruthy();
  });

  it('moves an unverified login into verification recovery', async () => {
    stubFetch((url) => {
      if (url.endsWith('/api/customer/auth/refresh')) return json({ detail: 'no session' }, 401);
      if (url.endsWith('/api/customer/auth/login'))
        return json(
          { detail: 'Please verify your email address before signing in.' },
          403,
          { 'x-customer-auth-code': 'verification_required', 'retry-after': '30' },
        );
      return json({ detail: 'unexpected' }, 404);
    });
    renderEntry();
    await screen.findByText('Sign in to your account');

    fireEvent.change(screen.getByLabelText('Email address'), {
      target: { value: 'pending@example.com' },
    });
    fireEvent.change(screen.getByLabelText('Password'), {
      target: { value: 'long-enough-password' },
    });
    fireEvent.click(screen.getByRole('button', { name: /Sign in/ }));

    expect(await screen.findByText('Verify your email')).toBeTruthy();
    expect(screen.getByText(/This email is awaiting verification/)).toBeTruthy();
    expect(
      (screen.getByRole('button', { name: /Resend code in \d+s/ }) as HTMLButtonElement).disabled,
    ).toBe(true);
  });

  it('shows expiry feedback and clears the code when verification fails', async () => {
    stubFetch((url) => {
      if (url.endsWith('/api/customer/auth/refresh')) return json({ detail: 'no session' }, 401);
      if (url.endsWith('/api/customer/auth/login'))
        return json(
          { detail: 'Please verify your email address before signing in.' },
          403,
          { 'x-customer-auth-code': 'verification_required' },
        );
      if (url.endsWith('/api/customer/auth/verify-email'))
        return json(
          { detail: 'The verification code has expired. Request a new code.' },
          400,
          { 'x-customer-auth-code': 'otp_expired' },
        );
      return json({ detail: 'unexpected' }, 404);
    });
    renderEntry();
    await screen.findByText('Sign in to your account');

    fireEvent.change(screen.getByLabelText('Email address'), {
      target: { value: 'pending@example.com' },
    });
    fireEvent.change(screen.getByLabelText('Password'), {
      target: { value: 'long-enough-password' },
    });
    fireEvent.click(screen.getByRole('button', { name: /Sign in/ }));
    expect(await screen.findByText('Verify your email')).toBeTruthy();

    const codeInput = screen.getByLabelText('Verification code') as HTMLInputElement;
    fireEvent.change(codeInput, { target: { value: '123456' } });
    fireEvent.click(screen.getByRole('button', { name: /Verify and continue/ }));

    expect(
      await screen.findByText('The verification code has expired. Request a new code.'),
    ).toBeTruthy();
    expect(codeInput.value).toBe('');
  });

  it('applies backend resend cooldown metadata and disables resend', async () => {
    const fetchMock = stubFetch((url) => {
      if (url.endsWith('/api/customer/auth/refresh')) return json({ detail: 'no session' }, 401);
      if (url.endsWith('/api/customer/auth/login'))
        return json(
          { detail: 'Please verify your email address before signing in.' },
          403,
          { 'x-customer-auth-code': 'verification_required' },
        );
      if (url.endsWith('/api/customer/auth/resend-code'))
        return json(
          { detail: 'Please wait before requesting another code.' },
          429,
          { 'x-customer-auth-code': 'resend_cooldown', 'retry-after': '30' },
        );
      return json({ detail: 'unexpected' }, 404);
    });
    renderEntry();
    await screen.findByText('Sign in to your account');

    fireEvent.change(screen.getByLabelText('Email address'), {
      target: { value: 'pending@example.com' },
    });
    fireEvent.change(screen.getByLabelText('Password'), {
      target: { value: 'long-enough-password' },
    });
    fireEvent.click(screen.getByRole('button', { name: /Sign in/ }));
    expect(await screen.findByText('Verify your email')).toBeTruthy();

    fireEvent.click(screen.getByRole('button', { name: 'Resend code' }));
    expect(
      await screen.findByText('Please wait before requesting another code.'),
    ).toBeTruthy();
    expect(
      (screen.getByRole('button', { name: /Resend code in \d+s/ }) as HTMLButtonElement).disabled,
    ).toBe(true);
    const resendCalls = fetchMock.mock.calls.filter(([url]) =>
      String(url).endsWith('/api/customer/auth/resend-code'),
    );
    expect(resendCalls).toHaveLength(1);
  });

  it('clears stale errors and notices when switching between login and registration', async () => {
    stubFetch((url) => {
      if (url.endsWith('/api/customer/auth/refresh')) return json({ detail: 'no session' }, 401);
      if (url.endsWith('/api/customer/auth/login'))
        return json({ detail: 'Invalid email or password.' }, 401);
      return json({ detail: 'unexpected' }, 404);
    });
    renderEntry();
    await screen.findByText('Sign in to your account');

    fireEvent.change(screen.getByLabelText('Email address'), {
      target: { value: 'new@example.com' },
    });
    fireEvent.change(screen.getByLabelText('Password'), {
      target: { value: 'wrong-password' },
    });
    fireEvent.click(screen.getByRole('button', { name: /Sign in/ }));
    expect(await screen.findByText('Invalid email or password.')).toBeTruthy();

    fireEvent.click(screen.getByRole('button', { name: 'Create Account' }));
    expect(screen.queryByText('Invalid email or password.')).toBeNull();
    expect(screen.getByText('Create your account')).toBeTruthy();
  });
});
