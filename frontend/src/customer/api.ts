import { getApiBaseUrl, readJson } from '../auth/api.ts';
import type {
  CustomerAuthResponse,
  CustomerMe,
  CustomerMessageResponse,
  CustomerRegisterResponse,
} from './types.ts';

export interface CustomerApi {
  rawRequest(
    path: string,
    accessToken: string | null,
    init?: RequestInit,
  ): Promise<Response>;
  register(fullName: string, email: string, password: string): Promise<CustomerRegisterResponse>;
  verifyEmail(email: string, code: string): Promise<CustomerAuthResponse>;
  resendCode(email: string): Promise<CustomerMessageResponse>;
  login(email: string, password: string): Promise<CustomerAuthResponse>;
  refresh(): Promise<CustomerAuthResponse>;
  logout(accessToken?: string | null): Promise<CustomerMessageResponse>;
  me(accessToken: string): Promise<CustomerMe>;
}

export function createCustomerApi(
  options: { baseUrl?: string; fetchImpl?: typeof fetch } = {},
): CustomerApi {
  const root = (options.baseUrl ?? getApiBaseUrl()).replace(/\/$/, '');
  const doFetch: typeof fetch = options.fetchImpl
    ? (input, init) => options.fetchImpl!(input, init)
    : (input, init) => fetch(input, init);

  async function request<T>(
    path: string,
    token: string | null,
    init: RequestInit = {},
  ): Promise<T> {
    const response = await rawRequest(path, token, init);
    return readJson<T>(response);
  }

  function rawRequest(
    path: string,
    token: string | null,
    init: RequestInit = {},
  ): Promise<Response> {
    const headers = new Headers(init.headers);
    if (!headers.has('Accept')) headers.set('Accept', 'application/json');
    const isFormBody =
      typeof FormData !== 'undefined' && init.body instanceof FormData;
    const isBlobBody = typeof Blob !== 'undefined' && init.body instanceof Blob;
    if (init.body !== undefined && !isFormBody && !isBlobBody && !headers.has('Content-Type')) {
      headers.set('Content-Type', 'application/json');
    }
    if (token) headers.set('Authorization', `Bearer ${token}`);
    return doFetch(`${root}${path}`, { ...init, headers, credentials: 'include' });
  }

  return {
    rawRequest,
    register(fullName, email, password) {
      return request<CustomerRegisterResponse>('/api/customer/auth/register', null, {
        method: 'POST',
        body: JSON.stringify({ full_name: fullName, email: email.trim().toLowerCase(), password }),
      });
    },
    verifyEmail(email, code) {
      return request<CustomerAuthResponse>('/api/customer/auth/verify-email', null, {
        method: 'POST',
        body: JSON.stringify({ email: email.trim().toLowerCase(), code }),
      });
    },
    resendCode(email) {
      return request<CustomerMessageResponse>('/api/customer/auth/resend-code', null, {
        method: 'POST',
        body: JSON.stringify({ email: email.trim().toLowerCase() }),
      });
    },
    login(email, password) {
      return request<CustomerAuthResponse>('/api/customer/auth/login', null, {
        method: 'POST',
        body: JSON.stringify({ email: email.trim().toLowerCase(), password }),
      });
    },
    refresh() {
      return request<CustomerAuthResponse>('/api/customer/auth/refresh', null, {
        method: 'POST',
      });
    },
    logout(accessToken = null) {
      return request<CustomerMessageResponse>('/api/customer/auth/logout', accessToken, {
        method: 'POST',
      });
    },
    me(accessToken) {
      return request<CustomerMe>('/api/customer/auth/me', accessToken, {
        method: 'GET',
      });
    },
  };
}
