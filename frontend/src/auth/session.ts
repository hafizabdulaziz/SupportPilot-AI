import { ApiError, NetworkError, readJson } from './api.ts';
import type { AuthApi } from './api.ts';
import type { AuthState, MeResponse } from './types.ts';
import { clearSupportpilotConversationStorage } from '../services/conversationStorage.ts';

export class AuthError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'AuthError';
  }
}

/** Maps backend errors to safe, non-disclosing UI messages. */
export function friendlyError(error: unknown, fallback: string): string {
  if (error instanceof AuthError) return error.message;
  if (error instanceof ApiError) {
    switch (error.status) {
      case 400:
        return 'Please check the information you entered.';
      case 401:
        return 'Invalid email or password.';
      case 403:
        return 'Your account does not have access to this company.';
      case 404:
        return 'The requested resource was not found.';
      case 429:
        return 'Too many attempts. Please try again shortly.';
      case 503:
        return 'Authentication is temporarily unavailable. Please try again later.';
      default:
        return fallback;
    }
  }
  if (error instanceof NetworkError) {
    return 'Unable to connect to the server. Check your connection and try again.';
  }
  return fallback;
}

type Listener = () => void;

/**
 * Framework-agnostic authentication session. The access token lives only in
 * memory; the refresh token stays in the backend's HttpOnly cookie.
 */
export class AuthSession {
  private state: AuthState = {
    status: 'initializing',
    accessToken: null,
    user: null,
    error: null,
    isBusy: false,
  };
  private readonly listeners = new Set<Listener>();
  private refreshInFlight: Promise<string | null> | null = null;
  private hydrateInFlight: Promise<void> | null = null;

  private readonly api: AuthApi;

  constructor(api: AuthApi) {
    this.api = api;
  }

  getState(): AuthState {
    return { ...this.state };
  }

  subscribe(listener: Listener): () => void {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  }

  private setState(patch: Partial<AuthState>): void {
    this.state = { ...this.state, ...patch };
    for (const listener of this.listeners) listener();
  }

  clearLocal(): void {
    // Privacy: once authentication ends (logout, expiry or failed refresh) the
    // locally persisted customer conversations must not outlive the session on
    // a shared device. Unrelated localStorage keys are untouched.
    clearSupportpilotConversationStorage();
    this.setState({
      status: 'unauthenticated',
      accessToken: null,
      user: null,
      error: null,
      isBusy: false,
    });
  }

  /** Refresh-cookie bootstrap. Guarded so StrictMode/double mounts cannot double-refresh. */
  hydrate(): Promise<void> {
    if (this.hydrateInFlight) return this.hydrateInFlight;
    this.setState({ status: 'initializing', error: null });
    this.hydrateInFlight = (async () => {
      try {
        const refreshed = await this.api.refresh();
        this.setState({ accessToken: refreshed.access_token });
        const user = await this.api.me(refreshed.access_token);
        this.setState({ status: 'authenticated', user, error: null });
      } catch {
        this.clearLocal();
      }
      this.hydrateInFlight = null;
    })();
    return this.hydrateInFlight;
  }

  async login(email: string, password: string, companyAccessCode?: string): Promise<MeResponse> {
    this.setState({ isBusy: true, error: null });
    try {
      const result = await this.api.login(email, password, companyAccessCode);
      // Hydrate the profile with the freshly issued token (no second refresh).
      const user = await this.api.me(result.access_token);
      this.setState({
        status: 'authenticated',
        accessToken: result.access_token,
        user,
        error: null,
      });
      return user;
    } catch (error) {
      const message = friendlyError(error, 'Sign in failed. Please try again.');
      this.setState({
        status: 'unauthenticated',
        accessToken: null,
        user: null,
        error: message,
      });
      throw new AuthError(message);
    } finally {
      this.setState({ isBusy: false });
    }
  }

  /** Single-flight refresh: concurrent 401s share one refresh call. */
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
    if (!token) throw new AuthError('Your session has ended. Please sign in again.');

    let response = await this.api.rawRequest(path, token, init);
    if (response.status === 401) {
      const next = await this.ensureFreshToken();
      if (!next) throw new AuthError('Your session has expired. Please sign in again.');
      response = await this.api.rawRequest(path, next, init);
      if (response.status === 401) {
        this.clearLocal();
        throw new AuthError('Your session has expired. Please sign in again.');
      }
    }
    return readJson<T>(response);
  }

  /** Authenticated binary request (avatars) with the same 401 refresh policy. */
  async blob(path: string): Promise<Blob> {
    const token = this.state.accessToken;
    if (!token) throw new AuthError('Your session has ended. Please sign in again.');

    let response = await this.api.rawRequest(path, token, { method: 'GET' });
    if (response.status === 401) {
      const next = await this.ensureFreshToken();
      if (!next) throw new AuthError('Your session has expired. Please sign in again.');
      response = await this.api.rawRequest(path, next, { method: 'GET' });
      if (response.status === 401) {
        this.clearLocal();
        throw new AuthError('Your session has expired. Please sign in again.');
      }
    }
    if (!response.ok) {
      throw new AuthError(
        response.status === 404
          ? 'The requested resource was not found.'
          : 'Could not load the requested resource.',
      );
    }
    return response.blob();
  }

  /** Re-reads the safe profile (e.g. after accepting a company invitation). */
  async refreshProfile(): Promise<void> {
    const token = this.state.accessToken;
    if (!token) return;
    try {
      const user = await this.api.me(token);
      this.setState({ user });
    } catch {
      // Non-critical: the profile refreshes on the next successful request.
    }
  }

  async switchCompany(companyId: number): Promise<MeResponse> {
    this.setState({ isBusy: true, error: null });
    try {
      // Goes through request() so an expired token triggers the single refresh.
      const result = await this.request<{ access_token: string; company_id: number }>(
        '/api/auth/switch-company',
        { method: 'POST', body: JSON.stringify({ company_id: companyId }) },
      );
      // Backend confirmed the switch; only now replace the in-memory token.
      this.setState({ accessToken: result.access_token });
      const user = await this.api.me(result.access_token);
      this.setState({ status: 'authenticated', user, error: null });
      return user;
    } catch (error) {
      const message = friendlyError(error, 'Could not switch company. Please try again.');
      // Preserve the previous token/company on failure.
      this.setState({ error: message });
      throw new AuthError(message);
    } finally {
      this.setState({ isBusy: false });
    }
  }

  /** Clears local state regardless of the network result; reports server confirmation. */
  async logout(): Promise<boolean> {
    const token = this.state.accessToken;
    this.setState({ isBusy: true });
    let confirmed = false;
    try {
      if (token) {
        await this.api.logout(token);
        confirmed = true;
      }
    } catch {
      // The backend cookie/session state is uncertain; never claim success.
      confirmed = false;
    } finally {
      this.clearLocal();
    }
    return confirmed;
  }
}
