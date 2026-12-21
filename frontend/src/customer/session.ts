import { ApiError, NetworkError, readJson } from '../auth/api.ts';
import type { CustomerApi } from './api.ts';
import {
  CustomerRequestAbortedError,
  CustomerRequestTimeoutError,
} from './types.ts';
import type { CustomerAuthState, CustomerMe } from './types.ts';

/** Default client-side bounds; the server also enforces its own LLM timeouts. */
export const DEFAULT_CUSTOMER_REQUEST_TIMEOUT_MS = 20_000;
export const DEFAULT_DISCOVERY_TIMEOUT_MS = 60_000;
export const DEFAULT_SUPPORT_STREAM_TIMEOUT_MS = 70_000;
export const DEFAULT_SUPPORT_STREAM_IDLE_TIMEOUT_MS = 50_000;

export interface CustomerRequestOptions {
  timeoutMs?: number;
  signal?: AbortSignal;
}

export interface CustomerStreamOptions {
  signal?: AbortSignal;
  totalTimeoutMs?: number;
  idleTimeoutMs?: number;
}

export class CustomerAuthError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'CustomerAuthError';
  }
}

/** Maps backend errors to safe, non-disclosing customer messages. */
export function customerFriendlyError(error: unknown, fallback: string): string {
  if (error instanceof CustomerAuthError) return error.message;
  if (error instanceof CustomerRequestTimeoutError) return error.message;
  if (error instanceof ApiError) {
    if (error.status === 429) return 'Too many attempts. Please try again shortly.';
    if (error.status === 503) return 'Email or AI service is temporarily unavailable.';
    if (error.status === 401) return 'Invalid email or password.';
    return error.message || fallback;
  }
  if (error instanceof NetworkError) {
    return 'Unable to connect to the server. Check your connection and try again.';
  }
  return fallback;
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
  private readonly api: CustomerApi;

  constructor(api: CustomerApi) {
    this.api = api;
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

  hydrate(): Promise<void> {
    if (this.hydrateInFlight) return this.hydrateInFlight;
    this.setState({ status: 'initializing', error: null });
    this.hydrateInFlight = (async () => {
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

  async login(email: string, password: string): Promise<CustomerMe> {
    this.setState({ isBusy: true, error: null });
    try {
      const result = await this.api.login(email, password);
      const me = await this.api.me(result.access_token);
      this.setState({
        status: 'authenticated',
        accessToken: result.access_token,
        me,
        error: null,
      });
      return me;
    } catch (error) {
      const message = customerFriendlyError(error, 'Sign in failed. Please try again.');
      this.setState({
        status: 'unauthenticated',
        accessToken: null,
        me: null,
        error: message,
      });
      throw new CustomerAuthError(message);
    } finally {
      this.setState({ isBusy: false });
    }
  }

  async verifyEmail(email: string, code: string): Promise<CustomerMe> {
    this.setState({ isBusy: true, error: null });
    try {
      const result = await this.api.verifyEmail(email, code);
      const me = await this.api.me(result.access_token);
      this.setState({
        status: 'authenticated',
        accessToken: result.access_token,
        me,
        error: null,
      });
      return me;
    } catch (error) {
      const message = customerFriendlyError(
        error,
        'Verification failed. Check the code and try again.',
      );
      this.setState({ error: message });
      throw new CustomerAuthError(message);
    } finally {
      this.setState({ isBusy: false });
    }
  }

  async register(fullName: string, email: string, password: string) {
    return this.api.register(fullName, email, password);
  }

  async resendCode(email: string) {
    return this.api.resendCode(email);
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
        throw new ApiError(response.status, detail);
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
    this.setState({ isBusy: true });
    try {
      await this.api.logout();
    } catch {
      // Local state is cleared even when the network call fails.
    } finally {
      this.clearLocal();
    }
  }
}
