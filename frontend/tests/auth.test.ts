import test from 'node:test';
import assert from 'node:assert/strict';
import { ApiError, NetworkError, createAuthApi } from '../src/auth/api.ts';
import type { AuthApi } from '../src/auth/api.ts';
import {
  AuthError,
  AuthSession,
  STAFF_LOGGED_OUT_MARKER_KEY,
  friendlyError,
} from '../src/auth/session.ts';
import type { StaffMarkerStorage } from '../src/auth/session.ts';
import { guardView } from '../src/auth/guards.ts';
import type { MeResponse } from '../src/auth/types.ts';

const ME: MeResponse = {
  user_id: 7,
  email: 'agent@example.com',
  company_id: 1,
  company_name: 'Company One',
  role: 'agent',
  memberships: [
    { id: 1, user_id: 7, company_id: 1, role: 'agent', status: 'active' },
    { id: 2, user_id: 7, company_id: 2, role: 'owner', status: 'active' },
  ],
};

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

function noContent(status: number): Response {
  return new Response('', { status });
}

function fakeFetch(handler: (url: string, init?: RequestInit) => Promise<Response>): typeof fetch {
  return (async (input: RequestInfo | URL, init?: RequestInit) => handler(String(input), init)) as typeof fetch;
}

function headersOf(init?: RequestInit): Headers {
  return new Headers(init?.headers);
}

function stubApi(overrides: Partial<AuthApi> = {}): AuthApi {
  return {
    rawRequest: async () => json({ ok: true }),
    login: async () => ({ access_token: 'old-token', company_id: 1 }),
    refresh: async () => ({ access_token: 'new-token', company_id: 1 }),
    me: async () => ME,
    logout: async () => ({ success: true }),
    switchCompany: async () => ({ access_token: 'new-token', company_id: 2 }),
    ...overrides,
  };
}

async function authenticatedSession(api: AuthApi): Promise<AuthSession> {
  const session = new AuthSession(api);
  await session.login('user@example.com', 'password');
  return session;
}

/* ------------------------------------------------------------------ */
/* API client                                                          */
/* ------------------------------------------------------------------ */

test('api client injects bearer token, credentials and JSON headers', async () => {
  const seen: { url: string; init?: RequestInit }[] = [];
  const api = createAuthApi({
    baseUrl: 'https://api.example.com/',
    fetchImpl: fakeFetch(async (url, init) => {
      seen.push({ url, init });
      return json({ user_id: 7, email: 'agent@example.com', company_id: 1, company_name: 'Company One', role: 'agent', memberships: [] });
    }),
  });

  const result = await api.me('my-token');
  assert.equal(result.user_id, 7);
  assert.equal(seen[0].url, 'https://api.example.com/api/auth/me');
  assert.equal(headersOf(seen[0].init).get('authorization'), 'Bearer my-token');
  assert.equal(seen[0].init?.credentials, 'include');
  assert.equal(headersOf(seen[0].init).get('accept'), 'application/json');
});

test('refresh uses the HttpOnly cookie without a bearer token', async () => {
  let seenInit: RequestInit | undefined;
  let seenUrl = '';
  const api = createAuthApi({
    baseUrl: 'https://api.example.com',
    fetchImpl: fakeFetch(async (url, init) => {
      seenUrl = url;
      seenInit = init;
      return json({ access_token: 'fresh', company_id: 1 });
    }),
  });

  const result = await api.refresh();
  assert.equal(result.access_token, 'fresh');
  assert.equal(seenUrl, 'https://api.example.com/api/auth/refresh');
  assert.equal(seenInit?.credentials, 'include');
  assert.equal(headersOf(seenInit).get('authorization'), null);
});

test('login forwards the company access code only when provided', async () => {
  const bodies: Array<Record<string, unknown>> = [];
  const api = createAuthApi({
    baseUrl: 'https://api.example.com',
    fetchImpl: fakeFetch(async (_url, init) => {
      bodies.push(JSON.parse(String(init?.body)) as Record<string, unknown>);
      return json({ access_token: 'token', company_id: 1 });
    }),
  });

  await api.login(' User@Example.com ', 'secret', ' Company-Code-2026 ');
  await api.login('user@example.com', 'secret');

  assert.deepEqual(bodies[0], {
    email: 'user@example.com',
    password: 'secret',
    company_access_code: 'Company-Code-2026',
  });
  assert.deepEqual(bodies[1], { email: 'user@example.com', password: 'secret' });
});

test('api client surfaces non-JSON/network failures as safe errors', async () => {
  const api = createAuthApi({
    baseUrl: 'https://api.example.com',
    fetchImpl: fakeFetch(async () => {
      throw new Error('offline');
    }),
  });
  await assert.rejects(() => api.refresh(), NetworkError);
  assert.match(friendlyError(new NetworkError(), 'fallback'), /Unable to connect/);
});

test('staff auth errors keep safe company-code messages only', async () => {
  assert.equal(
    friendlyError(new ApiError(401, 'Invalid company access code.'), 'fallback'),
    'Invalid company access code.',
  );
  assert.equal(
    friendlyError(new ApiError(401, 'upstream internal detail'), 'fallback'),
    'Invalid email or password.',
  );

  const api = createAuthApi({
    baseUrl: 'https://api.example.com',
    fetchImpl: fakeFetch(async () =>
      new Response(JSON.stringify({ detail: 'Invalid company access code.' }), {
        status: 401,
        headers: {
          'content-type': 'application/json',
          'x-company-auth-code': 'company_access_code_invalid',
        },
      }),
    ),
  });
  await assert.rejects(
    () => api.login('user@example.com', 'secret', 'wrong-code'),
    (error: unknown) =>
      error instanceof ApiError &&
      error.code === 'company_access_code_invalid' &&
      error.message === 'Invalid company access code.',
  );
});

/* ------------------------------------------------------------------ */
/* Auth state                                                          */
/* ------------------------------------------------------------------ */

test('initial state is initializing, failed refresh leaves unauthenticated state', async () => {
  const api = stubApi({ refresh: async () => { throw new ApiError(401, 'Invalid refresh token.'); } });
  const session = new AuthSession(api);
  assert.equal(session.getState().status, 'initializing');
  await session.hydrate();
  const state = session.getState();
  assert.equal(state.status, 'unauthenticated');
  assert.equal(state.accessToken, null);
  assert.equal(state.user, null);
});

test('successful hydration stores token in memory and hydrates the user', async () => {
  let meToken = '';
  const api = stubApi({
    me: async (token) => {
      meToken = token;
      return ME;
    },
  });
  const session = new AuthSession(api);
  await session.hydrate();
  assert.equal(session.getState().status, 'authenticated');
  assert.equal(session.getState().accessToken, 'new-token');
  assert.equal(meToken, 'new-token');
  assert.equal(session.getState().user?.company_name, 'Company One');
});

test('double hydration shares one refresh (StrictMode safety)', async () => {
  let refreshes = 0;
  const api = stubApi({
    refresh: async () => {
      refreshes += 1;
      return { access_token: 'new-token', company_id: 1 };
    },
  });
  const session = new AuthSession(api);
  await Promise.all([session.hydrate(), session.hydrate()]);
  assert.equal(refreshes, 1);
});

test('login success, failure and loading state', async () => {
  const api = stubApi();
  const session = new AuthSession(api);
  const pending = session.login('user@example.com', 'password');
  assert.equal(session.getState().isBusy, true);
  await pending;
  assert.equal(session.getState().status, 'authenticated');
  assert.equal(session.getState().accessToken, 'old-token');
  assert.equal(session.getState().user?.email, ME.email);

  const failing = new AuthSession(stubApi({
    login: async () => { throw new ApiError(401, 'Invalid email or password.'); },
  }));
  await assert.rejects(() => failing.login('user@example.com', 'wrong'), AuthError);
  assert.equal(failing.getState().status, 'unauthenticated');
  assert.equal(failing.getState().error, 'Invalid email or password.');
});

/* ------------------------------------------------------------------ */
/* Refresh and retry                                                   */
/* ------------------------------------------------------------------ */

test('401 triggers one single-flight refresh and retries original requests', async () => {
  let refreshes = 0;
  const api = stubApi({
    rawRequest: async (_path, token) => {
      if (token === 'old-token') return noContent(401);
      return json({ ok: true });
    },
    refresh: async () => {
      refreshes += 1;
      await new Promise((resolve) => setTimeout(resolve, 5));
      return { access_token: 'new-token', company_id: 1 };
    },
  });
  const session = await authenticatedSession(api);
  const [a, b] = await Promise.all([session.request('/a'), session.request('/b')]);
  assert.deepEqual(a, { ok: true });
  assert.deepEqual(b, { ok: true });
  assert.equal(refreshes, 1);
  assert.equal(session.getState().accessToken, 'new-token');
});

test('403 does not trigger refresh', async () => {
  let refreshes = 0;
  const api = stubApi({
    rawRequest: async () => noContent(403),
    refresh: async () => {
      refreshes += 1;
      return { access_token: 'new-token', company_id: 1 };
    },
  });
  const session = await authenticatedSession(api);
  await assert.rejects(() => session.request('/forbidden'), (error: unknown) => error instanceof ApiError && error.status === 403);
  assert.equal(refreshes, 0);
  assert.equal(session.getState().status, 'authenticated');
});

test('failed refresh clears auth state and never retries forever', async () => {
  let refreshes = 0;
  let rawCalls = 0;
  const api = stubApi({
    rawRequest: async () => {
      rawCalls += 1;
      return noContent(401);
    },
    refresh: async () => {
      refreshes += 1;
      throw new ApiError(401, 'Invalid refresh token.');
    },
  });
  const session = await authenticatedSession(api);
  await assert.rejects(() => session.request('/x'), AuthError);
  assert.equal(refreshes, 1);
  assert.equal(rawCalls, 1);
  assert.equal(session.getState().status, 'unauthenticated');
  assert.equal(session.getState().accessToken, null);
});

/* ------------------------------------------------------------------ */
/* Company switching and logout                                        */
/* ------------------------------------------------------------------ */

test('successful switch replaces the access token and company context', async () => {
  let switchToken = '';
  let meToken = '';
  const switchedMe: MeResponse = { ...ME, company_id: 2, company_name: 'Company Two' };
  const api = stubApi({
    rawRequest: async (path, token, init) => {
      assert.equal(path, '/api/auth/switch-company');
      switchToken = token ?? '';
      const body = JSON.parse(String(init?.body));
      assert.equal(body.company_id, 2);
      assert.equal(body.company_access_code, 'Company-Code');
      return json({ access_token: 'switched-token', company_id: 2 });
    },
    me: async (token) => {
      meToken = token;
      return switchedMe;
    },
  });
  const session = await authenticatedSession(api);
  const user = await session.switchCompany(2, ' Company-Code ');
  assert.equal(switchToken, 'old-token');
  assert.equal(meToken, 'switched-token');
  assert.equal(session.getState().accessToken, 'switched-token');
  assert.equal(user.company_id, 2);
  assert.equal(session.getState().user?.company_name, 'Company Two');
});

test('failed switch preserves the previous company and token', async () => {
  const api = stubApi({ rawRequest: async () => noContent(403) });
  const session = await authenticatedSession(api);
  await assert.rejects(() => session.switchCompany(2), AuthError);
  const state = session.getState();
  assert.equal(state.accessToken, 'old-token');
  assert.equal(state.user?.company_id, 1);
  assert.match(state.error || '', /access to this company/);
});

function memoryStorage(): StaffMarkerStorage {
  const values = new Map<string, string>();
  return {
    getItem: (key) => values.get(key) ?? null,
    setItem: (key, value) => values.set(key, value),
    removeItem: (key) => values.delete(key),
  };
}

test('failed staff logout blocks refresh-cookie restoration until next sign-in', async () => {
  const storage = memoryStorage();
  let refreshCalls = 0;
  const api = stubApi({
    logout: async () => {
      throw new NetworkError();
    },
    refresh: async () => {
      refreshCalls += 1;
      return { access_token: 'restored-token', company_id: 1 };
    },
  });
  const session = new AuthSession(api, { storage });
  await session.login('user@example.com', 'password');
  assert.equal(await session.logout(), false);
  assert.equal(storage.getItem(STAFF_LOGGED_OUT_MARKER_KEY), '1');

  // Reopening the app must not silently restore the surviving refresh cookie.
  await session.hydrate();
  assert.equal(refreshCalls, 0);
  assert.equal(session.getState().status, 'unauthenticated');

  // An explicit new sign-in clears the marker.
  await session.login('user@example.com', 'password');
  assert.equal(storage.getItem(STAFF_LOGGED_OUT_MARKER_KEY), null);
});

test('successful staff logout clears the restoration marker', async () => {
  const storage = memoryStorage();
  const session = new AuthSession(stubApi(), { storage });
  await session.login('user@example.com', 'password');
  assert.equal(await session.logout(), true);
  assert.equal(storage.getItem(STAFF_LOGGED_OUT_MARKER_KEY), null);
});

test('logout clears local state on success and on network failure', async () => {
  const ok = await authenticatedSession(stubApi());
  assert.equal(await ok.logout(), true);
  assert.equal(ok.getState().status, 'unauthenticated');
  assert.equal(ok.getState().accessToken, null);
  assert.equal(ok.getState().user, null);

  const failed = await authenticatedSession(stubApi({ logout: async () => { throw new NetworkError(); } }));
  assert.equal(await failed.logout(), false);
  assert.equal(failed.getState().status, 'unauthenticated');
  assert.equal(failed.getState().accessToken, null);
});

/* ------------------------------------------------------------------ */
/* Route guard                                                         */
/* ------------------------------------------------------------------ */

test('guard does not render protected UI before hydration completes', () => {
  assert.equal(guardView({ status: 'initializing', accessToken: null, user: null, error: null, isBusy: false }), 'loading');
  assert.equal(guardView({ status: 'unauthenticated', accessToken: null, user: null, error: null, isBusy: false }), 'login');
  assert.equal(guardView({ status: 'authenticated', accessToken: 't', user: ME, error: null, isBusy: false }), 'app');
  // Authenticated status without validated user is not enough.
  assert.equal(guardView({ status: 'authenticated', accessToken: 't', user: null, error: null, isBusy: false }), 'login');
});
