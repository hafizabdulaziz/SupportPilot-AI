/** Backend contract types (backend/app/schemas.py). */

export interface LoginRequest {
  email: string;
  password: string;
  /** Company-specific employee access code (second company credential). */
  company_access_code?: string;
}

export interface LoginResponse {
  access_token: string;
  company_id: number;
}

export interface RefreshResponse {
  access_token: string;
  company_id: number;
}

export interface CompanyMembershipOut {
  id: number;
  user_id: number;
  company_id: number;
  company_name?: string | null;
  role: string;
  status: string;
}

/** GET /api/auth/me — safe profile returned by the backend. */
export interface MeResponse {
  user_id: number;
  email: string;
  company_id: number;
  company_name: string;
  role: string;
  memberships: CompanyMembershipOut[];
  display_name?: string | null;
  has_avatar?: boolean;
  avatar_updated_at?: string | null;
}

export interface SwitchCompanyRequest {
  company_id: number;
}

export interface SwitchCompanyResponse {
  access_token: string;
  company_id: number;
}

export interface LogoutResponse {
  success: boolean;
}

export type AuthStatus = 'initializing' | 'unauthenticated' | 'authenticated';

export interface AuthState {
  status: AuthStatus;
  /** In-memory only. Never written to browser storage. */
  accessToken: string | null;
  user: MeResponse | null;
  error: string | null;
  isBusy: boolean;
}
