import test from 'node:test';
import assert from 'node:assert/strict';
import { ApiError, NetworkError } from '../src/auth/api.ts';
import { createCustomerApi } from '../src/customer/api.ts';
import type { CustomerApi } from '../src/customer/api.ts';
import {
  CUSTOMER_LOGGED_OUT_MARKER_KEY,
  CustomerAuthError,
  CustomerAuthSession,
  DEFAULT_CUSTOMER_REQUEST_TIMEOUT_MS,
  DEFAULT_DISCOVERY_TIMEOUT_MS,
  DEFAULT_SUPPORT_STREAM_IDLE_TIMEOUT_MS,
  DEFAULT_SUPPORT_STREAM_TIMEOUT_MS,
  customerFriendlyError,
} from '../src/customer/session.ts';
import type { CustomerMe } from '../src/customer/types.ts';
import {
  CustomerRequestAbortedError,
  CustomerRequestTimeoutError,
} from '../src/customer/types.ts';

const ME: CustomerMe = {
  customer_id: 3,
  email: 'customer@example.com',
  full_name: 'Test Customer',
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

class MemoryStorage {
  private readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
  removeItem(key: string): void {
    this.data.delete(key);
  }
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
  assert.equal(
    customerFriendlyError(new ApiError(500, 'sql detail'), 'fallback'),
    'Something went wrong. Please try again shortly.',
  );
  assert.equal(
    customerFriendlyError(
      new ApiError(429, 'Please wait before requesting another code.', {
        code: 'resend_cooldown',
        retryAfterSeconds: 42,
      }),
      'fallback',
    ),
    'Please wait before requesting another code.',
  );
});

test('customer API surfaces safe error codes and Retry-After metadata', async () => {
  const api = createCustomerApi({
    baseUrl: 'http://localhost:8000',
    fetchImpl: fakeFetch(async () =>
      json({ detail: 'Please wait before requesting another code.' }, 429, {
        'x-customer-auth-code': 'resend_cooldown',
        'retry-after': '37',
      }),
    ),
  });
  await assert.rejects(
    () => api.resendCode('customer@example.com'),
    (error: unknown) => {
      assert.ok(error instanceof ApiError);
      assert.equal(error.status, 429);
      assert.equal(error.code, 'resend_cooldown');
      assert.equal(error.retryAfterSeconds, 37);
      assert.equal(error.message, 'Please wait before requesting another code.');
      return true;
    },
  );
});

test('customer logout forwards the access token so the session can be revoked', async () => {
  const seen: string[] = [];
  const api = createCustomerApi({
    baseUrl: 'http://localhost:8000',
    fetchImpl: fakeFetch(async (url, init) => {
      if (url.endsWith('/auth/me')) return json(ME);
      if (url.endsWith('/auth/refresh')) {
        return json({ access_token: 'refresh-token', token_type: 'bearer' });
      }
      if (url.endsWith('/auth/logout')) {
        seen.push(new Headers(init?.headers).get('authorization') ?? '');
        return json({ message: 'Signed out.' });
      }
      return json({ detail: 'unexpected' }, 404);
    }),
  });
  const session = new CustomerAuthSession(api, { storage: new MemoryStorage() });
  await session.hydrate();
  await session.logout();
  assert.deepEqual(seen, ['Bearer refresh-token']);
});

test('concurrent duplicate registration is rejected at the session layer', async () => {
  let release: (() => void) | null = null;
  let registerCalls = 0;
  const session = new CustomerAuthSession(
    stubApi({
      register: async () => {
        registerCalls += 1;
        await new Promise<void>((resolve) => {
          release = resolve;
        });
        return {
          message: 'pending',
          email: 'customer@example.com',
          verification_required: true,
          resend_cooldown_seconds: 60,
        };
      },
    }),
  );
  const first = session.register('Test Customer', 'customer@example.com', 'long-password');
  assert.equal(session.getState().isBusy, true);
  await assert.rejects(
    () => session.register('Test Customer', 'customer@example.com', 'long-password'),
    (error: unknown) => error instanceof CustomerAuthError,
  );
  assert.equal(registerCalls, 1);
  release?.();
  const result = await first;
  assert.equal(result.verification_required, true);
  assert.equal(session.getState().isBusy, false);
});

test('concurrent duplicate resend is rejected at the session layer and maps cooldown', async () => {
  let release: (() => void) | null = null;
  let resendCalls = 0;
  const session = new CustomerAuthSession(
    stubApi({
      resendCode: async () => {
        resendCalls += 1;
        await new Promise<void>((resolve) => {
          release = resolve;
        });
        return { message: 'sent', resend_cooldown_seconds: 60 };
      },
    }),
  );
  const first = session.resendCode('customer@example.com');
  assert.equal(session.getState().isBusy, true);
  await assert.rejects(
    () => session.resendCode('customer@example.com'),
    (error: unknown) => error instanceof CustomerAuthError,
  );
  assert.equal(resendCalls, 1);
  release?.();
  const result = await first;
  assert.equal(result.resend_cooldown_seconds, 60);
  assert.equal(session.getState().isBusy, false);

  const cooldownSession = new CustomerAuthSession(
    stubApi({
      resendCode: async () => {
        throw new ApiError(429, 'Please wait before requesting another code.', {
          code: 'resend_cooldown',
          retryAfterSeconds: 25,
        });
      },
    }),
  );
  await assert.rejects(
    () => cooldownSession.resendCode('customer@example.com'),
    (error: unknown) =>
      error instanceof CustomerAuthError &&
      error.code === 'resend_cooldown' &&
      error.retryAfterSeconds === 25,
  );
  assert.equal(cooldownSession.getState().isBusy, false);
});

test('login preserves the pending-verification code for recovery', async () => {
  const session = new CustomerAuthSession(
    stubApi({
      login: async () => {
        throw new ApiError(403, 'Please verify your email address before signing in.', {
          code: 'verification_required',
        });
      },
    }),
  );
  await assert.rejects(
    () => session.login('pending@example.com', 'long-password'),
    (error: unknown) =>
      error instanceof CustomerAuthError && error.code === 'verification_required',
  );
  assert.equal(session.getState().status, 'unauthenticated');
  assert.equal(session.getState().isBusy, false);
});

test('failed logout keeps a non-secret marker so a fresh session cannot restore the cookie', async () => {
  const storage = new MemoryStorage();
  let refreshCalls = 0;
  let logoutCalls = 0;
  const failingLogout = stubApi({
    refresh: async () => {
      refreshCalls += 1;
      return { access_token: 'refresh-token', token_type: 'bearer' };
    },
    logout: async () => {
      logoutCalls += 1;
      throw new NetworkError();
    },
  });
  const first = new CustomerAuthSession(failingLogout, { storage });
  await first.hydrate();
  assert.equal(first.getState().status, 'authenticated');
  await first.logout();
  assert.equal(first.getState().status, 'unauthenticated');
  assert.equal(storage.getItem(CUSTOMER_LOGGED_OUT_MARKER_KEY), '1');

  // Simulate reopening the app: the surviving HttpOnly cookie must not sign in.
  const second = new CustomerAuthSession(
    stubApi({
      refresh: async () => {
        refreshCalls += 1;
        return { access_token: 'refresh-token', token_type: 'bearer' };
      },
      logout: async () => {
        logoutCalls += 1;
        throw new NetworkError();
      },
    }),
    { storage },
  );
  await second.hydrate();
  assert.equal(second.getState().status, 'unauthenticated');
  assert.equal(second.getState().accessToken, null);
  assert.equal(refreshCalls, 1);
  assert.equal(logoutCalls, 2);
});

test('successful login clears the failed-logout marker', async () => {
  const storage = new MemoryStorage();
  storage.setItem(CUSTOMER_LOGGED_OUT_MARKER_KEY, '1');
  const session = new CustomerAuthSession(
    stubApi({
      logout: async () => {
        throw new NetworkError();
      },
    }),
    { storage },
  );
  await session.hydrate();
  assert.equal(storage.getItem(CUSTOMER_LOGGED_OUT_MARKER_KEY), '1');
  await session.login('customer@example.com', 'long-password');
  assert.equal(session.getState().status, 'authenticated');
  assert.equal(storage.getItem(CUSTOMER_LOGGED_OUT_MARKER_KEY), null);
});


/* ------------------------------------------------------------------ */
/* Request bounds, cancellation and NDJSON streaming                  */
/* ------------------------------------------------------------------ */

test('customer request times out with a clear error instead of hanging forever', async () => {
  const session = new CustomerAuthSession(
    stubApi({
      rawRequest: () => new Promise<Response>(() => {}),
    }),
  );
  await session.hydrate();
  await assert.rejects(
    () => session.request('/api/customer/companies', {}, { timeoutMs: 15 }),
    (error: unknown) => error instanceof CustomerRequestTimeoutError,
  );
});

test('customer request can be cancelled by the user', async () => {
  const session = new CustomerAuthSession(
    stubApi({
      rawRequest: () => new Promise<Response>(() => {}),
    }),
  );
  await session.hydrate();
  const controller = new AbortController();
  const pending = session.request('/api/customer/discovery', { method: 'POST' }, {
    signal: controller.signal,
    timeoutMs: 5000,
  });
  controller.abort();
  await assert.rejects(
    () => pending,
    (error: unknown) => error instanceof CustomerRequestAbortedError,
  );
});

function ndjsonResponse(chunks: string[]): Response {
  const encoder = new TextEncoder();
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk));
      controller.close();
    },
  });
  return new Response(stream, {
    status: 200,
    headers: { 'content-type': 'application/x-ndjson' },
  });
}

test('customer stream parses split NDJSON events and sends the support payload', async () => {
  let seenUrl = '';
  let seenInit: RequestInit | undefined;
  const session = new CustomerAuthSession(
    stubApi({
      rawRequest: async (url, token, init) => {
        seenUrl = url;
        seenInit = init;
        assert.equal(token, 'refresh-token');
        return ndjsonResponse([
          '{"type":"meta","intent":"general"}\n{"type":"delta","content":"Hel',
          'lo"}\n{"type":"done","model":"test-model"}\n',
        ]);
      },
    }),
  );
  await session.hydrate();
  const events: unknown[] = [];
  await session.stream(
    '/api/customer/companies/1/support/stream',
    {
      method: 'POST',
      body: JSON.stringify({ message: 'Hello' }),
    },
    { onEvent: (event) => events.push(event) },
  );
  assert.equal(seenUrl, '/api/customer/companies/1/support/stream');
  assert.equal(seenInit?.method, 'POST');
  assert.equal(new Headers(seenInit?.headers).get('accept'), 'application/x-ndjson');
  assert.deepEqual(events, [
    { type: 'meta', intent: 'general' },
    { type: 'delta', content: 'Hello' },
    { type: 'done', model: 'test-model' },
  ]);
});

test('customer stream surfaces backend error events without throwing', async () => {
  const session = new CustomerAuthSession(
    stubApi({
      rawRequest: async () =>
        ndjsonResponse([
          '{"type":"meta","intent":"general"}\n',
          '{"type":"error","code":"llm_timeout","detail":"Took too long."}\n',
        ]),
    }),
  );
  await session.hydrate();
  const events: { type: string; detail?: string }[] = [];
  await session.stream(
    '/api/customer/companies/1/support/stream',
    { method: 'POST', body: '{}' },
    { onEvent: (event) => events.push(event as { type: string; detail?: string }) },
  );
  assert.equal(events.at(-1)?.type, 'error');
  assert.equal(events.at(-1)?.detail, 'Took too long.');
});

test('customer stream can be cancelled mid-answer and reports cancellation', async () => {
  const controller = new AbortController();
  const encoder = new TextEncoder();
  const response = new Response(
    new ReadableStream<Uint8Array>({
      start(streamController) {
        streamController.enqueue(encoder.encode('{"type":"meta"}\n'));
      },
    }),
    { status: 200, headers: { 'content-type': 'application/x-ndjson' } },
  );
  const session = new CustomerAuthSession(
    stubApi({ rawRequest: async () => response }),
  );
  await session.hydrate();
  const events: unknown[] = [];
  await assert.rejects(
    () =>
      session.stream(
        '/api/customer/companies/1/support/stream',
        { method: 'POST', body: '{}' },
        {
          signal: controller.signal,
          idleTimeoutMs: 5000,
          totalTimeoutMs: 5000,
          onEvent: (event) => {
            events.push(event);
            controller.abort();
          },
        },
      ),
    (error: unknown) => error instanceof CustomerRequestAbortedError,
  );
  assert.deepEqual(events, [{ type: 'meta' }]);
});

test('customer stream has a bounded total deadline when the server never finishes', async () => {
  const encoder = new TextEncoder();
  const response = new Response(
    new ReadableStream<Uint8Array>({
      start(streamController) {
        streamController.enqueue(encoder.encode('{"type":"meta"}\n'));
      },
    }),
    { status: 200, headers: { 'content-type': 'application/x-ndjson' } },
  );
  const session = new CustomerAuthSession(
    stubApi({ rawRequest: async () => response }),
  );
  await session.hydrate();
  await assert.rejects(
    () =>
      session.stream(
        '/api/customer/companies/1/support/stream',
        { method: 'POST', body: '{}' },
        {
          idleTimeoutMs: 5000,
          totalTimeoutMs: 25,
          onEvent: () => {},
        },
      ),
    (error: unknown) => error instanceof CustomerRequestTimeoutError,
  );
});

test('customer stream refreshes a 401 once before streaming', async () => {
  let calls = 0;
  const session = new CustomerAuthSession(
    stubApi({
      rawRequest: async () => {
        calls += 1;
        if (calls === 1) return new Response('{"detail":"expired"}', { status: 401 });
        return ndjsonResponse(['{"type":"done","model":"test-model"}\n']);
      },
    }),
  );
  await session.hydrate();
  const events: unknown[] = [];
  await session.stream(
    '/api/customer/companies/1/support/stream',
    { method: 'POST', body: '{}' },
    { onEvent: (event) => events.push(event) },
  );
  assert.equal(calls, 2);
  assert.deepEqual(events, [{ type: 'done', model: 'test-model' }]);
});

test('customer client timeouts leave headroom after the 70s backend assistant bounds', () => {
  assert.equal(DEFAULT_CUSTOMER_REQUEST_TIMEOUT_MS, 80_000);
  assert.equal(DEFAULT_DISCOVERY_TIMEOUT_MS, 80_000);
  assert.equal(DEFAULT_SUPPORT_STREAM_TIMEOUT_MS, 85_000);
  assert.equal(DEFAULT_SUPPORT_STREAM_IDLE_TIMEOUT_MS, 75_000);
  assert.ok(DEFAULT_CUSTOMER_REQUEST_TIMEOUT_MS > 70_000);
  assert.ok(DEFAULT_DISCOVERY_TIMEOUT_MS > 70_000);
  assert.ok(DEFAULT_SUPPORT_STREAM_TIMEOUT_MS > 70_000);
  assert.ok(DEFAULT_SUPPORT_STREAM_IDLE_TIMEOUT_MS > 70_000);
});

test('customer updateProfile patches only the display name and updates session state', async () => {
  let seenUrl = '';
  let seenInit: RequestInit | undefined;
  const session = new CustomerAuthSession(
    stubApi({
      rawRequest: async (url, _token, init) => {
        seenUrl = url;
        seenInit = init;
        return json({ ...ME, full_name: 'Updated Customer' });
      },
    }),
  );
  await session.hydrate();
  const updated = await session.updateProfile('  Updated Customer  ');
  assert.equal(seenUrl, '/api/customer/auth/me');
  assert.equal(seenInit?.method, 'PATCH');
  assert.deepEqual(JSON.parse(String(seenInit?.body)), { full_name: 'Updated Customer' });
  assert.equal(updated.full_name, 'Updated Customer');
  assert.equal(session.getState().me?.full_name, 'Updated Customer');
});

test('customer updateProfile rejects an empty name before calling the backend', async () => {
  let calls = 0;
  const session = new CustomerAuthSession(
    stubApi({
      rawRequest: async () => {
        calls += 1;
        return json(ME);
      },
    }),
  );
  await session.hydrate();
  await assert.rejects(
    () => session.updateProfile('  '),
    (error: unknown) => error instanceof CustomerAuthError,
  );
  assert.equal(calls, 0);
});

test('customer theme preference is persisted through the backend and updates session state', async () => {
  let seenUrl = '';
  let seenInit: RequestInit | undefined;
  const session = new CustomerAuthSession(
    stubApi({
      rawRequest: async (url, _token, init) => {
        seenUrl = url;
        seenInit = init;
        return json({ ...ME, theme_preference: 'light' });
      },
    }),
  );
  await session.hydrate();
  const updated = await session.updateThemePreference('light');
  assert.equal(seenUrl, '/api/customer/auth/me');
  assert.equal(seenInit?.method, 'PATCH');
  assert.deepEqual(JSON.parse(String(seenInit?.body)), { theme_preference: 'light' });
  assert.equal(updated.theme_preference, 'light');
  assert.equal(session.getState().me?.theme_preference, 'light');
});

test('customer changePassword validates inputs locally and posts only password fields', async () => {
  const calls: { url: string; init?: RequestInit }[] = [];
  const session = new CustomerAuthSession(
    stubApi({
      rawRequest: async (url, _token, init) => {
        calls.push({ url, init });
        return json({ message: 'Your password was updated.' });
      },
    }),
  );
  await session.hydrate();

  await assert.rejects(
    () => session.changePassword('', 'long-enough-password'),
    (error: unknown) => error instanceof CustomerAuthError,
  );
  await assert.rejects(
    () => session.changePassword('current-password', 'short'),
    (error: unknown) => error instanceof CustomerAuthError,
  );
  await assert.rejects(
    () => session.changePassword('same-password-value', 'same-password-value'),
    (error: unknown) => error instanceof CustomerAuthError,
  );
  assert.equal(calls.length, 0);

  const message = await session.changePassword('current-password', 'long-enough-password');
  assert.equal(message, 'Your password was updated.');
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, '/api/customer/auth/change-password');
  assert.equal(calls[0].init?.method, 'POST');
  assert.deepEqual(JSON.parse(String(calls[0].init?.body)), {
    current_password: 'current-password',
    new_password: 'long-enough-password',
  });
});
