import type {
  LoginResponse,
  LogoutResponse,
  MeResponse,
  RefreshResponse,
  SwitchCompanyResponse,
} from './types.ts';

export const DEFAULT_API_BASE_URL = 'http://localhost:8000';

/**
 * Resolves the API base URL without ever relying on an implicit localhost in
 * production builds:
 *  - an explicitly configured value always wins (absolute http(s) URL or a
 *    same-origin path such as "" or "/gateway");
 *  - production builds default to same-origin (""), so the SPA works behind
 *    the same reverse proxy as the API;
 *  - development keeps the convenient localhost default.
 */
export function resolveApiBaseUrl(
  configured: string | undefined,
  isProduction: boolean,
): string {
  const value = (configured ?? '').trim();
  if (value) {
    if (/^https?:\/\//i.test(value) || value.startsWith('/')) {
      return value.replace(/\/+$/, '');
    }
    // Invalid configuration must not fall back to localhost silently.
    throw new Error(
      'VITE_API_BASE_URL must be an absolute http(s) URL or a same-origin path.',
    );
  }
  return isProduction ? '' : DEFAULT_API_BASE_URL;
}

/** Base URL from Vite env; safe to call outside Vite (e.g. node tests). */
export function getApiBaseUrl(): string {
  const env = (import.meta as unknown as { env?: Record<string, string | boolean | undefined> })
    .env;
  return resolveApiBaseUrl(
    typeof env?.VITE_API_BASE_URL === 'string' ? env.VITE_API_BASE_URL : undefined,
    env?.PROD === true || env?.PROD === 'true',
  );
}

export class ApiError extends Error {
  public readonly status: number;
  public readonly code?: string;
  public readonly retryAfterSeconds?: number;

  constructor(
    status: number,
    message: string,
    options: { code?: string | null; retryAfterSeconds?: number | null } = {},
  ) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    if (options.code) this.code = options.code;
    if (typeof options.retryAfterSeconds === 'number' && Number.isFinite(options.retryAfterSeconds)) {
      this.retryAfterSeconds = Math.max(0, Math.ceil(options.retryAfterSeconds));
    }
  }
}

export class NetworkError extends Error {
  constructor(message = 'Network request failed.') {
    super(message);
    this.name = 'NetworkError';
  }
}

export interface AuthApi {
  /** Raw JSON request used by the session controller (handles 401 refresh/retry). */
  rawRequest(path: string, accessToken: string | null, init?: RequestInit): Promise<Response>;
  login(email: string, password: string, companyAccessCode?: string): Promise<LoginResponse>;
  refresh(): Promise<RefreshResponse>;
  me(accessToken: string): Promise<MeResponse>;
  logout(accessToken: string): Promise<LogoutResponse>;
  switchCompany(
    accessToken: string,
    companyId: number,
    companyAccessCode?: string,
  ): Promise<SwitchCompanyResponse>;
}

/** Parses a typed JSON body; throws ApiError with the backend's generic `detail`. */
export async function readJson<T>(response: Response): Promise<T> {
  let detail: string | undefined;
  if (!response.ok) {
    try {
      const body: unknown = await response.json();
      if (body && typeof body === 'object' && 'detail' in body) {
        const value = (body as { detail?: unknown }).detail;
        if (typeof value === 'string') {
          detail = value;
        } else if (Array.isArray(value)) {
          const first = value.find(
            (item): item is { msg: string } =>
              Boolean(item) &&
              typeof item === 'object' &&
              typeof (item as { msg?: unknown }).msg === 'string',
          );
          if (first) detail = first.msg.replace(/^Value error,\s*/i, '');
        }
      }
    } catch {
      /* non-JSON error body */
    }
    const code =
      response.headers.get('x-customer-auth-code') ||
      response.headers.get('x-company-auth-code') ||
      undefined;
    const retryHeader = response.headers.get('retry-after');
    const retryAfterSeconds =
      retryHeader && /^\d+$/.test(retryHeader.trim()) ? Number(retryHeader.trim()) : undefined;
    throw new ApiError(response.status, detail || `Request failed (${response.status}).`, {
      code,
      retryAfterSeconds,
    });
  }
  return (await response.json()) as T;
}

export function createAuthApi(
  options: { baseUrl?: string; fetchImpl?: typeof fetch } = {},
): AuthApi {
  const root = (options.baseUrl ?? getApiBaseUrl()).replace(/\/$/, '');
  const doFetch: typeof fetch = options.fetchImpl
    ? (input, init) => options.fetchImpl!(input, init)
    : (input, init) => fetch(input, init);

  function isFormDataBody(body: RequestInit['body']): boolean {
    return typeof FormData !== 'undefined' && body instanceof FormData;
  }

  async function request<T>(path: string, token: string | null, init: RequestInit = {}): Promise<T> {
    const headers = new Headers(init.headers);
    headers.set('Accept', 'application/json');
    if (init.body !== undefined && !isFormDataBody(init.body) && !headers.has('Content-Type')) {
      headers.set('Content-Type', 'application/json');
    }
    if (token) headers.set('Authorization', `Bearer ${token}`);

    let response: Response;
    try {
      // credentials: 'include' sends the HttpOnly refresh cookie on refresh
      // and lets the backend clear it on logout.
      response = await doFetch(`${root}${path}`, { ...init, headers, credentials: 'include' });
    } catch (error) {
      if (error instanceof ApiError) throw error;
      throw new NetworkError();
    }
    return readJson<T>(response);
  }

  return {
    rawRequest(path, token, init = {}) {
      const headers = new Headers(init.headers);
      headers.set('Accept', 'application/json');
      if (init.body !== undefined && !isFormDataBody(init.body) && !headers.has('Content-Type')) {
        headers.set('Content-Type', 'application/json');
      }
      if (token) headers.set('Authorization', `Bearer ${token}`);
      return doFetch(`${root}${path}`, { ...init, headers, credentials: 'include' });
    },
    login(email, password, companyAccessCode) {
      const body: { email: string; password: string; company_access_code?: string } = {
        email: email.trim().toLowerCase(),
        password,
      };
      const code = (companyAccessCode ?? '').trim();
      if (code) body.company_access_code = code;
      return request<LoginResponse>('/api/auth/login', null, {
        method: 'POST',
        body: JSON.stringify(body),
      });
    },
    refresh() {
      // No bearer token: authentication is the HttpOnly cookie.
      return request<RefreshResponse>('/api/auth/refresh', null, { method: 'POST' });
    },
    me(accessToken) {
      return request<MeResponse>('/api/auth/me', accessToken, { method: 'GET' });
    },
    logout(accessToken) {
      return request<LogoutResponse>('/api/auth/logout', accessToken, { method: 'POST' });
    },
    switchCompany(accessToken, companyId, companyAccessCode) {
      const body: { company_id: number; company_access_code?: string } = {
        company_id: companyId,
      };
      const code = (companyAccessCode ?? '').trim();
      if (code) body.company_access_code = code;
      return request<SwitchCompanyResponse>('/api/auth/switch-company', accessToken, {
        method: 'POST',
        body: JSON.stringify(body),
      });
    },
  };
}
