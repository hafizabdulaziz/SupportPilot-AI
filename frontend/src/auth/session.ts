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
      case 422: {
        const safe = new Set([
          'Email is required.',
          'Enter a valid email address.',
          'Password is required.',
        ]);
        return safe.has(error.message)
          ? error.message
          : 'Please check the email, password and company access code.';
      }
      case 401: {
        // Keep backend credential/access-code messages, but never render an
        // arbitrary proxy-supplied 401 body.
        const safe = new Set([
          'Invalid email or password.',
          'Company access code is required.',
          'Invalid company access code.',
          'Company access code matches more than one company. Contact your administrator.',
        ]);
        return safe.has(error.message) ? error.message : 'Invalid email or password.';
      }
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

/** Non-secret local marker so a failed server logout still blocks restoration. */
export const STAFF_LOGGED_OUT_MARKER_KEY = 'supportpilot.staff.logged-out';

export interface StaffMarkerStorage {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
}

function defaultMarkerStorage(): StaffMarkerStorage | null {
  try {
    return typeof window !== 'undefined' ? window.localStorage : null;
  } catch {
    return null; // storage can be blocked by browser privacy settings
  }
}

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
  private readonly markerStorage: StaffMarkerStorage | null;

  constructor(api: AuthApi, options: { storage?: StaffMarkerStorage | null } = {}) {
    this.api = api;
    this.markerStorage =
      options.storage === undefined ? defaultMarkerStorage() : options.storage;
  }

  private hasLoggedOutMarker(): boolean {
    try {
      return this.markerStorage?.getItem(STAFF_LOGGED_OUT_MARKER_KEY) === '1';
    } catch {
      return false;
    }
  }

  private setLoggedOutMarker(active: boolean): void {
    try {
      if (active) this.markerStorage?.setItem(STAFF_LOGGED_OUT_MARKER_KEY, '1');
      else this.markerStorage?.removeItem(STAFF_LOGGED_OUT_MARKER_KEY);
    } catch {
      /* storage unavailable: in-memory state still clears */
    }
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
    if (this.hasLoggedOutMarker()) {
      // A previous logout could not confirm server revocation. Never let the
      // surviving HttpOnly cookie silently sign the user back in.
      this.clearLocal();
      return Promise.resolve();
    }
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
      // A new explicit sign-in supersedes any prior failed-logout marker.
      this.setLoggedOutMarker(false);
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

  async switchCompany(companyId: number, companyAccessCode?: string): Promise<MeResponse> {
    this.setState({ isBusy: true, error: null });
    try {
      // Goes through request() so an expired token triggers the single refresh.
      const body: { company_id: number; company_access_code?: string } = {
        company_id: companyId,
      };
      const code = (companyAccessCode ?? '').trim();
      if (code) body.company_access_code = code;
      const result = await this.request<{ access_token: string; company_id: number }>(
        '/api/auth/switch-company',
        { method: 'POST', body: JSON.stringify(body) },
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
    // Set before the network call: if revocation fails, the next page load
    // must still refuse to restore the surviving refresh cookie.
    this.setLoggedOutMarker(true);
    let confirmed = false;
    try {
      if (token) {
        await this.api.logout(token);
        confirmed = true;
        this.setLoggedOutMarker(false);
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
