import { ApiError, NetworkError, readJson } from '../auth/api.ts';
import type { CustomerApi } from './api.ts';
import {
  CustomerRequestAbortedError,
  CustomerRequestTimeoutError,
} from './types.ts';
import type {
  CustomerActivityEvent,
  CustomerAuthState,
  CustomerMe,
  CustomerSessionInfo,
  CustomerTheme,
} from './types.ts';

/** Default client-side bounds; the server also enforces its own LLM timeouts.
 * Client deadlines are deliberately slightly longer than the backend support
 * assistant timeout (70s) so an honest backend error/fallback is not cut off
 * by a simultaneous client-side timeout. */
export const DEFAULT_CUSTOMER_REQUEST_TIMEOUT_MS = 80_000;
export const DEFAULT_DISCOVERY_TIMEOUT_MS = 80_000;
export const DEFAULT_SUPPORT_STREAM_TIMEOUT_MS = 85_000;
export const DEFAULT_SUPPORT_STREAM_IDLE_TIMEOUT_MS = 75_000;

export interface CustomerRequestOptions {
  timeoutMs?: number;
  signal?: AbortSignal;
}

export interface CustomerStreamOptions {
  signal?: AbortSignal;
  totalTimeoutMs?: number;
  idleTimeoutMs?: number;
}

export type CustomerMarkerStorage = Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>;

/** Non-secret local marker so a failed server logout still blocks restoration. */
export const CUSTOMER_LOGGED_OUT_MARKER_KEY = 'supportpilot.customer.logged-out';

export class CustomerAuthError extends Error {
  public readonly code?: string;
  public readonly retryAfterSeconds?: number;

  constructor(
    message: string,
    options: { code?: string | null; retryAfterSeconds?: number | null } = {},
  ) {
    super(message);
    this.name = 'CustomerAuthError';
    if (options.code) this.code = options.code;
    if (typeof options.retryAfterSeconds === 'number' && Number.isFinite(options.retryAfterSeconds)) {
      this.retryAfterSeconds = Math.max(0, Math.ceil(options.retryAfterSeconds));
    }
  }
}

/** Maps backend errors to safe, non-disclosing customer messages. */
export function customerFriendlyError(error: unknown, fallback: string): string {
  if (error instanceof CustomerAuthError) return error.message;
  if (error instanceof CustomerRequestTimeoutError) return error.message;
  if (error instanceof ApiError) {
    if (error.status === 429) {
      if (
        error.code === 'resend_cooldown' ||
        error.code === 'resend_limit' ||
        error.code === 'otp_attempts_exceeded'
      ) {
        return error.message || 'Too many attempts. Please try again shortly.';
      }
      return 'Too many attempts. Please try again shortly.';
    }
    if (error.status === 503) return 'Email or AI service is temporarily unavailable.';
    if (error.status === 401) return 'Invalid email or password.';
    if (error.status === 403) return error.message || fallback;
    if (error.status === 409) return error.message || fallback;
    if (error.status >= 500) return 'Something went wrong. Please try again shortly.';
    return error.message || fallback;
  }
  if (error instanceof NetworkError) {
    return 'Unable to connect to the server. Check your connection and try again.';
  }
  return fallback;
}

function asCustomerAuthError(error: unknown, fallback: string): CustomerAuthError {
  if (error instanceof CustomerAuthError) return error;
  const message = customerFriendlyError(error, fallback);
  if (error instanceof ApiError) {
    return new CustomerAuthError(message, {
      code: error.code,
      retryAfterSeconds: error.retryAfterSeconds,
    });
  }
  return new CustomerAuthError(message);
}

function isAbortError(error: unknown): boolean {
  if (error instanceof CustomerRequestAbortedError) return true;
  if (error instanceof CustomerRequestTimeoutError) return true;
  return (
    typeof error === 'object' &&
    error !== null &&
    'name' in error &&
    (error as { name?: unknown }).name === 'AbortError'
  );
}

function abortReason(
  externalSignal: AbortSignal | undefined,
  timedOut: boolean,
  timeoutMessage: string,
): Error {
  if (timedOut) return new CustomerRequestTimeoutError(timeoutMessage);
  if (externalSignal?.aborted) return new CustomerRequestAbortedError();
  return new NetworkError();
}

function raceWithAbort<T>(
  promise: Promise<T>,
  signal: AbortSignal,
  reason: () => Error,
): Promise<T> {
  if (signal.aborted) return Promise.reject(reason());
  return new Promise<T>((resolve, reject) => {
    const onAbort = () => reject(reason());
    signal.addEventListener('abort', onAbort, { once: true });
    promise.then(
      (value) => {
        signal.removeEventListener('abort', onAbort);
        resolve(value);
      },
      (error: unknown) => {
        signal.removeEventListener('abort', onAbort);
        reject(error);
      },
    );
  });
}

type Listener = () => void;

/**
 * Customer authentication session. Access token stays in memory; the refresh
 * token is an HttpOnly cookie owned by the backend.
 */
export class CustomerAuthSession {
  private state: CustomerAuthState = {
    status: 'initializing',
    accessToken: null,
    me: null,
    error: null,
    isBusy: false,
  };
  private readonly listeners = new Set<Listener>();
  private refreshInFlight: Promise<string | null> | null = null;
  private hydrateInFlight: Promise<void> | null = null;
  private actionInFlight = false;
  private logoutInFlight: Promise<void> | null = null;
  private loggedOutInMemory = false;
  private readonly markerStorage: CustomerMarkerStorage | null;
  private readonly api: CustomerApi;

  constructor(
    api: CustomerApi,
    options: { storage?: CustomerMarkerStorage | null } = {},
  ) {
    this.api = api;
    if (options.storage !== undefined) {
      this.markerStorage = options.storage;
    } else {
      try {
        this.markerStorage =
          typeof globalThis.localStorage !== 'undefined' ? globalThis.localStorage : null;
      } catch {
        this.markerStorage = null;
      }
    }
  }

  private hasLoggedOutMarker(): boolean {
    if (this.loggedOutInMemory) return true;
    try {
      return this.markerStorage?.getItem(CUSTOMER_LOGGED_OUT_MARKER_KEY) === '1';
    } catch {
      return false;
    }
  }

  private setLoggedOutMarker(active: boolean): void {
    this.loggedOutInMemory = active;
    try {
      if (active) this.markerStorage?.setItem(CUSTOMER_LOGGED_OUT_MARKER_KEY, '1');
      else this.markerStorage?.removeItem(CUSTOMER_LOGGED_OUT_MARKER_KEY);
    } catch {
      /* storage unavailable: the in-memory marker still blocks this instance */
    }
  }

  private beginAction(): boolean {
    if (this.actionInFlight) return false;
    this.actionInFlight = true;
    this.setState({ isBusy: true, error: null });
    return true;
  }

  private endAction(): void {
    this.actionInFlight = false;
    this.setState({ isBusy: false });
  }

  getState(): CustomerAuthState {
    return { ...this.state };
  }

  subscribe(listener: Listener): () => void {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  }

  private setState(patch: Partial<CustomerAuthState>): void {
    this.state = { ...this.state, ...patch };
    for (const listener of this.listeners) listener();
  }

  clearLocal(): void {
    this.setState({
      status: 'unauthenticated',
      accessToken: null,
      me: null,
      error: null,
      isBusy: false,
    });
  }

  clearError(): void {
    if (this.state.error !== null) this.setState({ error: null });
  }

  hydrate(): Promise<void> {
    if (this.hydrateInFlight) return this.hydrateInFlight;
    this.setState({ status: 'initializing', error: null });
    this.hydrateInFlight = (async () => {
      if (this.hasLoggedOutMarker()) {
        // A previous explicit logout could not reach the server. Never restore
        // the old session from the cookie; try once more to revoke it, then
        // stay signed out until the customer signs in again.
        try {
          await this.api.logout(null);
          this.setLoggedOutMarker(false);
        } catch {
          /* keep the marker so future opens still refuse the old cookie */
        }
        this.clearLocal();
        this.hydrateInFlight = null;
        return;
      }
      try {
        const refreshed = await this.api.refresh();
        this.setState({ accessToken: refreshed.access_token });
        const me = await this.api.me(refreshed.access_token);
        this.setState({ status: 'authenticated', me, error: null });
      } catch {
        this.clearLocal();
      }
      this.hydrateInFlight = null;
    })();
    return this.hydrateInFlight;
  }

  private async runAuthAction<T>(
    action: () => Promise<T>,
    fallback: string,
    onError: (error: CustomerAuthError) => void = () => {},
  ): Promise<T> {
    if (!this.beginAction()) {
      throw new CustomerAuthError('Please wait for the current request to finish.');
    }
    try {
      return await action();
    } catch (error) {
      const authError = asCustomerAuthError(error, fallback);
      onError(authError);
      throw authError;
    } finally {
      this.endAction();
    }
  }

  async login(email: string, password: string): Promise<CustomerMe> {
    return this.runAuthAction(
      async () => {
        const result = await this.api.login(email, password);
        const me = await this.api.me(result.access_token);
        this.setLoggedOutMarker(false);
        this.setState({
          status: 'authenticated',
          accessToken: result.access_token,
          me,
          error: null,
        });
        return me;
      },
      'Sign in failed. Please try again.',
      (authError) => {
        this.setState({
          status: 'unauthenticated',
          accessToken: null,
          me: null,
          error: authError.message,
        });
      },
    );
  }

  async verifyEmail(email: string, code: string): Promise<CustomerMe> {
    return this.runAuthAction(
      async () => {
        const result = await this.api.verifyEmail(email, code);
        const me = await this.api.me(result.access_token);
        this.setLoggedOutMarker(false);
        this.setState({
          status: 'authenticated',
          accessToken: result.access_token,
          me,
          error: null,
        });
        return me;
      },
      'Verification failed. Check the code and try again.',
      (authError) => {
        this.setState({ error: authError.message });
      },
    );
  }

  async register(fullName: string, email: string, password: string) {
    return this.runAuthAction(
      async () => this.api.register(fullName, email, password),
      'Registration failed. Please try again.',
      (authError) => {
        this.setState({ error: authError.message });
      },
    );
  }

  async resendCode(email: string) {
    return this.runAuthAction(
      () => this.api.resendCode(email),
      'Could not resend the code. Please try again.',
      (authError) => {
        this.setState({ error: authError.message });
      },
    );
  }

  /** Updates only the display name through the backend; email stays read-only. */
  async updateProfile(fullName: string): Promise<CustomerMe> {
    const cleaned = fullName.trim();
    if (cleaned.length < 2) {
      throw new CustomerAuthError('Enter your full name (at least 2 characters).');
    }
    const me = await this.request<CustomerMe>('/api/customer/auth/me', {
      method: 'PATCH',
      body: JSON.stringify({ full_name: cleaned }),
    });
    this.setState({ me });
    return me;
  }

  /** Persists the portal theme preference on the customer's backend account. */
  async updateThemePreference(theme: CustomerTheme): Promise<CustomerMe> {
    const me = await this.request<CustomerMe>('/api/customer/auth/me', {
      method: 'PATCH',
      body: JSON.stringify({ theme_preference: theme }),
    });
    this.setState({ me });
    return me;
  }

  /** Changes the password after backend verification of the current password. */
  async changePassword(currentPassword: string, newPassword: string): Promise<string> {
    if (!currentPassword) {
      throw new CustomerAuthError('Enter your current password.');
    }
    if (newPassword.length < 8) {
      throw new CustomerAuthError('New password must be at least 8 characters.');
    }
    if (newPassword === currentPassword) {
      throw new CustomerAuthError('New password must be different from your current password.');
    }
    const result = await this.request<{ message: string }>('/api/customer/auth/change-password', {
      method: 'POST',
      body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
    });
    return result.message;
  }

  /** Uploads or replaces the signed-in customer's avatar through the backend. */
  async uploadAvatar(file: File): Promise<CustomerMe> {
    const form = new FormData();
    form.append('file', file);
    const me = await this.request<CustomerMe>('/api/customer/auth/avatar', {
      method: 'POST',
      body: form,
    });
    this.setState({ me });
    return me;
  }

  /** Removes the signed-in customer's avatar and returns to initials fallback. */
  async removeAvatar(): Promise<CustomerMe> {
    const me = await this.request<CustomerMe>('/api/customer/auth/avatar', {
      method: 'DELETE',
    });
    this.setState({ me });
    return me;
  }

  /** Loads the authenticated avatar bytes (null when no avatar is stored). */
  async loadAvatar(): Promise<Blob | null> {
    const token = this.state.accessToken;
    if (!token) throw new CustomerAuthError('Your session has ended. Please sign in again.');
    let response = await this.api.rawRequest('/api/customer/auth/avatar', token, {
      method: 'GET',
      headers: { Accept: 'image/png,image/jpeg,image/webp' },
    });
    if (response.status === 401) {
      const next = await this.ensureFreshToken();
      if (!next) throw new CustomerAuthError('Your session has expired. Please sign in again.');
      response = await this.api.rawRequest('/api/customer/auth/avatar', next, {
        method: 'GET',
        headers: { Accept: 'image/png,image/jpeg,image/webp' },
      });
      if (response.status === 401) {
        this.clearLocal();
        throw new CustomerAuthError('Your session has expired. Please sign in again.');
      }
    }
    if (response.status === 404) return null;
    if (!response.ok) throw new ApiError(response.status, 'Could not load your avatar.');
    return response.blob();
  }

  /** Lists active sessions for the signed-in customer. */
  async listSessions(): Promise<CustomerSessionInfo[]> {
    return this.request<CustomerSessionInfo[]>('/api/customer/auth/sessions');
  }

  /** Revokes one non-current session. */
  async revokeSession(sessionId: number): Promise<string> {
    const result = await this.request<{ message: string; revoked_sessions?: number }>(
      `/api/customer/auth/sessions/${sessionId}`,
      { method: 'DELETE' },
    );
    return result.message;
  }

  /** Revokes every other active session, keeping this one signed in. */
  async revokeOtherSessions(): Promise<string> {
    const result = await this.request<{ message: string; revoked_sessions?: number }>(
      '/api/customer/auth/sessions/revoke-others',
      { method: 'POST' },
    );
    return result.message;
  }

  /** Returns safe account activity (no tokens, IPs or passwords). */
  async accountActivity(): Promise<CustomerActivityEvent[]> {
    return this.request<CustomerActivityEvent[]>('/api/customer/auth/activity');
  }

  private ensureFreshToken(): Promise<string | null> {
    if (this.refreshInFlight) return this.refreshInFlight;
    this.refreshInFlight = (async () => {
      try {
        const refreshed = await this.api.refresh();
        this.setState({ accessToken: refreshed.access_token });
        return refreshed.access_token;
      } catch {
        this.clearLocal();
        return null;
      } finally {
        this.refreshInFlight = null;
      }
    })();
    return this.refreshInFlight;
  }

  /** Authenticated request with one refresh-and-retry on 401 only. */
  async request<T>(
    path: string,
    init: RequestInit = {},
    options: CustomerRequestOptions = {},
  ): Promise<T> {
    const token = this.state.accessToken;
    if (!token) throw new CustomerAuthError('Your session has ended. Please sign in again.');

    const timeoutMs = Math.max(1, options.timeoutMs ?? DEFAULT_CUSTOMER_REQUEST_TIMEOUT_MS);
    const controller = new AbortController();
    let timedOut = false;
    const timer = setTimeout(() => {
      timedOut = true;
      controller.abort();
    }, timeoutMs);
    const externalSignal = options.signal;
    const onExternalAbort = () => controller.abort();
    if (externalSignal?.aborted) controller.abort();
    else externalSignal?.addEventListener('abort', onExternalAbort, { once: true });
    const reason = () => abortReason(externalSignal, timedOut, 'The request took too long. Please try again.');
    const retryInit = { ...init, signal: controller.signal };

    try {
      let response: Response;
      try {
        response = await raceWithAbort(
          this.api.rawRequest(path, token, retryInit),
          controller.signal,
          reason,
        );
      } catch (error) {
        if (error instanceof CustomerAuthError || error instanceof ApiError) throw error;
        if (isAbortError(error) || controller.signal.aborted) throw reason();
        if (error instanceof NetworkError) throw error;
        throw new NetworkError();
      }
      if (response.status === 401) {
        const next = await raceWithAbort(this.ensureFreshToken(), controller.signal, reason);
        if (!next) throw new CustomerAuthError('Your session has expired. Please sign in again.');
        try {
          response = await raceWithAbort(
            this.api.rawRequest(path, next, retryInit),
            controller.signal,
            reason,
          );
        } catch (error) {
          if (error instanceof CustomerAuthError || error instanceof ApiError) throw error;
          if (isAbortError(error) || controller.signal.aborted) throw reason();
          throw new NetworkError();
        }
        if (response.status === 401) {
          this.clearLocal();
          throw new CustomerAuthError('Your session has expired. Please sign in again.');
        }
      }
      try {
        return await raceWithAbort(readJson<T>(response), controller.signal, reason);
      } catch (error) {
        if (error instanceof CustomerAuthError || error instanceof ApiError) throw error;
        if (isAbortError(error) || controller.signal.aborted) throw reason();
        if (error instanceof NetworkError) throw error;
        throw error;
      }
    } catch (error) {
      if (isAbortError(error) && controller.signal.aborted) {
        throw reason();
      }
      throw error;
    } finally {
      clearTimeout(timer);
      externalSignal?.removeEventListener('abort', onExternalAbort);
    }
  }

  /**
   * Streams newline-delimited JSON events with a bounded total deadline and an
   * idle timeout. Supports user cancellation through ``options.signal``.
   */
  async stream<T>(
    path: string,
    init: RequestInit,
    options: {
      signal?: AbortSignal;
      totalTimeoutMs?: number;
      idleTimeoutMs?: number;
      onEvent: (event: T) => void;
    },
  ): Promise<void> {
    const token = this.state.accessToken;
    if (!token) throw new CustomerAuthError('Your session has ended. Please sign in again.');

    const totalTimeoutMs = Math.max(
      1,
      options.totalTimeoutMs ?? DEFAULT_SUPPORT_STREAM_TIMEOUT_MS,
    );
    const idleTimeoutMs = Math.max(1, options.idleTimeoutMs ?? DEFAULT_SUPPORT_STREAM_IDLE_TIMEOUT_MS);
    const controller = new AbortController();
    let timedOut = false;
    let idleTimedOut = false;
    let idleTimer: ReturnType<typeof setTimeout> | null = null;
    const externalSignal = options.signal;
    const onExternalAbort = () => controller.abort();
    if (externalSignal?.aborted) controller.abort();
    else externalSignal?.addEventListener('abort', onExternalAbort, { once: true });
    const totalTimer = setTimeout(() => {
      timedOut = true;
      controller.abort();
    }, totalTimeoutMs);
    const armIdle = () => {
      if (idleTimer) clearTimeout(idleTimer);
      idleTimer = setTimeout(() => {
        idleTimedOut = true;
        controller.abort();
      }, idleTimeoutMs);
    };
    armIdle();
    const reason = () => {
      if (idleTimedOut) {
        return new CustomerRequestTimeoutError(
          'The assistant stopped responding. Please try again or contact the company directly.',
        );
      }
      if (timedOut) {
        return new CustomerRequestTimeoutError(
          'The assistant took too long to answer. Please try again or contact the company directly.',
        );
      }
      return abortReason(externalSignal, false, 'The assistant request was interrupted.');
    };
    const headers = new Headers(init.headers);
    if (!headers.has('Accept')) headers.set('Accept', 'application/x-ndjson');
    const streamInit: RequestInit = { ...init, headers, signal: controller.signal };

    const handleLine = (rawLine: string) => {
      const line = rawLine.trim();
      if (!line) return;
      let parsed: T;
      try {
        parsed = JSON.parse(line) as T;
      } catch {
        throw new NetworkError('The assistant returned an invalid stream.');
      }
      options.onEvent(parsed);
    };

    let reader: ReadableStreamDefaultReader<Uint8Array> | null = null;
    try {
      let response: Response;
      try {
        response = await raceWithAbort(
          this.api.rawRequest(path, token, streamInit),
          controller.signal,
          reason,
        );
      } catch (error) {
        if (error instanceof CustomerAuthError || error instanceof ApiError) throw error;
        if (isAbortError(error) || controller.signal.aborted) throw reason();
        if (error instanceof NetworkError) throw error;
        throw new NetworkError();
      }
      if (response.status === 401) {
        const next = await raceWithAbort(this.ensureFreshToken(), controller.signal, reason);
        if (!next) throw new CustomerAuthError('Your session has expired. Please sign in again.');
        try {
          response = await raceWithAbort(
            this.api.rawRequest(path, next, streamInit),
            controller.signal,
            reason,
          );
        } catch (error) {
          if (error instanceof CustomerAuthError || error instanceof ApiError) throw error;
          if (isAbortError(error) || controller.signal.aborted) throw reason();
          throw new NetworkError();
        }
        if (response.status === 401) {
          this.clearLocal();
          throw new CustomerAuthError('Your session has expired. Please sign in again.');
        }
      }
      if (!response.ok) {
        let detail = `Request failed (${response.status}).`;
        try {
          const text = await raceWithAbort(response.text(), controller.signal, reason);
          const body: unknown = JSON.parse(text);
          if (body && typeof body === 'object' && 'detail' in body) {
            const value = (body as { detail?: unknown }).detail;
            if (typeof value === 'string' && value) detail = value;
          }
        } catch (error) {
          if (isAbortError(error) || controller.signal.aborted) throw reason();
        }
        const code = response.headers.get('x-customer-auth-code') || undefined;
        throw new ApiError(response.status, detail, { code });
      }

      armIdle();
      if (response.body && typeof response.body.getReader === 'function') {
        reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';
        while (true) {
          const read = await raceWithAbort(reader.read(), controller.signal, reason);
          if (read.done) break;
          armIdle();
          buffer += decoder.decode(read.value, { stream: true });
          let newlineIndex = buffer.indexOf('\n');
          while (newlineIndex >= 0) {
            handleLine(buffer.slice(0, newlineIndex));
            buffer = buffer.slice(newlineIndex + 1);
            newlineIndex = buffer.indexOf('\n');
          }
        }
        buffer += decoder.decode();
        handleLine(buffer);
      } else {
        const text = await raceWithAbort(response.text(), controller.signal, reason);
        for (const line of text.split('\n')) handleLine(line);
      }
    } catch (error) {
      if (error instanceof CustomerAuthError || error instanceof ApiError || error instanceof NetworkError) {
        throw error;
      }
      if (isAbortError(error) || controller.signal.aborted) throw reason();
      if (error instanceof TypeError) throw new NetworkError();
      throw error;
    } finally {
      clearTimeout(totalTimer);
      if (idleTimer) clearTimeout(idleTimer);
      externalSignal?.removeEventListener('abort', onExternalAbort);
      if (reader) {
        try {
          await reader.cancel();
        } catch {
          /* stream already closed */
        }
      }
    }
  }

  async logout(): Promise<void> {
    if (this.logoutInFlight) return this.logoutInFlight;
    const accessToken = this.state.accessToken;
    this.setState({ isBusy: true });
    this.setLoggedOutMarker(true);
    this.logoutInFlight = (async () => {
      try {
        await this.api.logout(accessToken);
        this.setLoggedOutMarker(false);
      } catch {
        // Local state is cleared even when the network call fails. The marker
        // prevents the surviving HttpOnly cookie from restoring the session.
      } finally {
        this.clearLocal();
        this.logoutInFlight = null;
      }
    })();
    return this.logoutInFlight;
  }
}
