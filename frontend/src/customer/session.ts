import { ApiError, NetworkError, readJson } from '../auth/api.ts';
import type { CustomerApi } from './api.ts';
import type { CustomerAuthState, CustomerMe } from './types.ts';

export class CustomerAuthError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'CustomerAuthError';
  }
}

/** Maps backend errors to safe, non-disclosing customer messages. */
export function customerFriendlyError(error: unknown, fallback: string): string {
  if (error instanceof CustomerAuthError) return error.message;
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
  async request<T>(path: string, init: RequestInit = {}): Promise<T> {
    const token = this.state.accessToken;
    if (!token) throw new CustomerAuthError('Your session has ended. Please sign in again.');

    let response = await this.api.rawRequest(path, token, init);
    if (response.status === 401) {
      const next = await this.ensureFreshToken();
      if (!next) throw new CustomerAuthError('Your session has expired. Please sign in again.');
      response = await this.api.rawRequest(path, next, init);
      if (response.status === 401) {
        this.clearLocal();
        throw new CustomerAuthError('Your session has expired. Please sign in again.');
      }
    }
    return readJson<T>(response);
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
