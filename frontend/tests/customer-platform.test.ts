import test from 'node:test';
import assert from 'node:assert/strict';
import { ApiError, NetworkError } from '../src/auth/api.ts';
import { createCustomerApi } from '../src/customer/api.ts';
import type { CustomerApi } from '../src/customer/api.ts';
import {
  CustomerAuthError,
  CustomerAuthSession,
  customerFriendlyError,
} from '../src/customer/session.ts';
import type { CustomerMe } from '../src/customer/types.ts';

const ME: CustomerMe = {
  customer_id: 3,
  email: 'customer@example.com',
  full_name: 'Test Customer',
  email_verified: true,
};

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

function fakeFetch(handler: (url: string, init?: RequestInit) => Promise<Response>): typeof fetch {
  return (async (input: RequestInfo | URL, init?: RequestInit) =>
    handler(String(input), init)) as typeof fetch;
}

function headersOf(init?: RequestInit): Headers {
  return new Headers(init?.headers);
}

function stubApi(overrides: Partial<CustomerApi> = {}): CustomerApi {
  return {
    rawRequest: async () => json({ ok: true }),
    register: async () => ({
      message: 'pending verification',
      email: 'customer@example.com',
      verification_required: true,
    }),
    verifyEmail: async () => ({ access_token: 'verified-token', token_type: 'bearer' }),
    resendCode: async () => ({ message: 'sent if needed' }),
    login: async () => ({ access_token: 'login-token', token_type: 'bearer' }),
    refresh: async () => ({ access_token: 'refresh-token', token_type: 'bearer' }),
    logout: async () => ({ message: 'Signed out.' }),
    me: async () => ME,
    ...overrides,
  };
}

/* ------------------------------------------------------------------ */
/* Customer API client                                                */
/* ------------------------------------------------------------------ */

test('customer registration posts normalized email and never sends a bearer token', async () => {
  const seen: { url: string; init?: RequestInit }[] = [];
  const api = createCustomerApi({
    baseUrl: 'http://localhost:8000/',
    fetchImpl: fakeFetch(async (url, init) => {
      seen.push({ url, init });
      return json(
        { message: 'pending', email: 'customer@example.com', verification_required: true },
        201,
      );
    }),
  });

  await api.register('Test Customer', ' Customer@Example.com ', 'long-password');
  assert.equal(seen[0].url, 'http://localhost:8000/api/customer/auth/register');
  assert.equal(seen[0].init?.method, 'POST');
  assert.equal(headersOf(seen[0].init).get('authorization'), null);
  assert.equal(seen[0].init?.credentials, 'include');
  const body = JSON.parse(String(seen[0].init?.body));
  assert.equal(body.email, 'customer@example.com');
  assert.equal(body.full_name, 'Test Customer');
});

test('customer refresh relies on the HttpOnly cookie only', async () => {
  let seen: { url: string; init?: RequestInit } | undefined;
  const api = createCustomerApi({
    baseUrl: 'http://localhost:8000',
    fetchImpl: fakeFetch(async (url, init) => {
      seen = { url, init };
      return json({ access_token: 'fresh', token_type: 'bearer' });
    }),
  });
  await api.refresh();
  assert.equal(seen?.url, 'http://localhost:8000/api/customer/auth/refresh');
  assert.equal(headersOf(seen?.init).get('authorization'), null);
  assert.equal(seen?.init?.credentials, 'include');
});

/* ------------------------------------------------------------------ */
/* Customer session                                                   */
/* ------------------------------------------------------------------ */

test('hydrate restores a customer session from the refresh cookie', async () => {
  const session = new CustomerAuthSession(stubApi());
  await session.hydrate();
  const state = session.getState();
  assert.equal(state.status, 'authenticated');
  assert.equal(state.accessToken, 'refresh-token');
  assert.equal(state.me?.full_name, 'Test Customer');
});

test('hydrate failure leaves the customer unauthenticated', async () => {
  const session = new CustomerAuthSession(
    stubApi({
      refresh: async () => {
        throw new ApiError(401, 'nope');
      },
    }),
  );
  await session.hydrate();
  assert.equal(session.getState().status, 'unauthenticated');
  assert.equal(session.getState().accessToken, null);
});

test('customer request refreshes once on 401 and retries', async () => {
  let calls = 0;
  const session = new CustomerAuthSession(
    stubApi({
      rawRequest: async () => {
        calls += 1;
        return calls === 1 ? json({ detail: 'expired' }, 401) : json({ companies: [] });
      },
    }),
  );
  await session.hydrate();
  const result = await session.request<{ companies: unknown[] }>('/api/customer/companies');
  assert.deepEqual(result.companies, []);
  assert.equal(calls, 2);
});

test('a second 401 clears the customer session', async () => {
  const session = new CustomerAuthSession(
    stubApi({ rawRequest: async () => json({ detail: 'expired' }, 401) }),
  );
  await session.hydrate();
  await assert.rejects(
    () => session.request('/api/customer/companies'),
    (error: unknown) => error instanceof CustomerAuthError,
  );
  assert.equal(session.getState().status, 'unauthenticated');
});

test('customer logout clears local state even when the API fails', async () => {
  const session = new CustomerAuthSession(
    stubApi({
      logout: async () => {
        throw new NetworkError();
      },
    }),
  );
  await session.hydrate();
  await session.logout();
  assert.equal(session.getState().status, 'unauthenticated');
  assert.equal(session.getState().me, null);
});

test('customer errors are mapped to safe messages', () => {
  assert.equal(
    customerFriendlyError(new ApiError(429, 'raw'), 'fallback'),
    'Too many attempts. Please try again shortly.',
  );
  assert.equal(
    customerFriendlyError(new ApiError(401, 'raw'), 'fallback'),
    'Invalid email or password.',
  );
  assert.equal(
    customerFriendlyError(new NetworkError(), 'fallback'),
    'Unable to connect to the server. Check your connection and try again.',
  );
});
