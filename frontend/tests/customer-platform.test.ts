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
import {
  CustomerRequestAbortedError,
  CustomerRequestTimeoutError,
} from '../src/customer/types.ts';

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
