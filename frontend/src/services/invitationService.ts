import type {
  AccessInvitationListResponse,
  AccessInvitationOut,
  AccessInvitationPublicOut,
  InvitationAcceptanceResponse,
  InvitationRegistrationResponse,
} from '../types.ts';
import type { AuthorizedRequest } from './n8nService.ts';

export class InvitationServiceError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'InvitationServiceError';
  }
}

const TOKEN_RE = /^[A-Za-z0-9_-]{32,128}$/;

function cleanToken(token: string): string {
  const value = (token || '').trim();
  if (!TOKEN_RE.test(value)) {
    throw new InvitationServiceError('Invitation code is invalid.');
  }
  return value;
}

function toInvitationError(error: unknown, fallback: string): InvitationServiceError {
  if (error instanceof InvitationServiceError) return error;
  if (error instanceof Error && error.message) return new InvitationServiceError(error.message);
  return new InvitationServiceError(fallback);
}

/** Public inspection: the token is sent in the body, never the URL path. */
export async function inspectInvitation(
  token: string,
  request: AuthorizedRequest,
): Promise<AccessInvitationPublicOut> {
  try {
    return await request<AccessInvitationPublicOut>('/api/invitations/inspect', {
      method: 'POST',
      body: JSON.stringify({ token: cleanToken(token) }),
    });
  } catch (error: unknown) {
    throw toInvitationError(error, 'Invitation is invalid or has expired.');
  }
}

export async function registerWithInvitation(
  payload: { token: string; displayName: string; password: string },
  request: AuthorizedRequest,
): Promise<InvitationRegistrationResponse> {
  const displayName = payload.displayName.trim();
  if (!displayName) throw new InvitationServiceError('Display name is required.');
  if (payload.password.length < 12) {
    throw new InvitationServiceError('Password must be at least 12 characters.');
  }
  if (!/[A-Za-z]/.test(payload.password) || !/[0-9]/.test(payload.password)) {
    throw new InvitationServiceError('Password must contain a letter and a digit.');
  }
  try {
    return await request<InvitationRegistrationResponse>('/api/invitations/register', {
      method: 'POST',
      body: JSON.stringify({
        token: cleanToken(payload.token),
        display_name: displayName,
        password: payload.password,
      }),
    });
  } catch (error: unknown) {
    throw toInvitationError(error, 'Could not create your account from this invitation.');
  }
}

export async function acceptInvitation(
  token: string,
  request: AuthorizedRequest,
): Promise<InvitationAcceptanceResponse> {
  try {
    return await request<InvitationAcceptanceResponse>('/api/invitations/accept', {
      method: 'POST',
      body: JSON.stringify({ token: cleanToken(token) }),
    });
  } catch (error: unknown) {
    throw toInvitationError(error, 'Could not accept this invitation.');
  }
}

export async function listAccessInvitations(
  request: AuthorizedRequest,
): Promise<AccessInvitationOut[]> {
  try {
    const data = await request<AccessInvitationListResponse>('/api/invitations', {
      method: 'GET',
    });
    return Array.isArray(data?.invitations) ? data.invitations : [];
  } catch (error: unknown) {
    throw toInvitationError(error, 'Could not load company invitations.');
  }
}

export async function createAccessInvitation(
  email: string,
  role: 'admin' | 'agent' | 'analyst',
  request: AuthorizedRequest,
): Promise<AccessInvitationOut> {
  const cleanEmail = email.trim().toLowerCase();
  if (!cleanEmail.includes('@')) {
    throw new InvitationServiceError('A valid email address is required.');
  }
  try {
    return await request<AccessInvitationOut>('/api/invitations', {
      method: 'POST',
      body: JSON.stringify({ email: cleanEmail, role }),
    });
  } catch (error: unknown) {
    throw toInvitationError(error, 'Could not create the invitation.');
  }
}

export async function revokeAccessInvitation(
  id: number,
  request: AuthorizedRequest,
): Promise<AccessInvitationOut> {
  if (!Number.isInteger(id) || id <= 0) {
    throw new InvitationServiceError('Invalid invitation identifier.');
  }
  try {
    return await request<AccessInvitationOut>(`/api/invitations/${id}`, {
      method: 'DELETE',
    });
  } catch (error: unknown) {
    throw toInvitationError(error, 'Could not revoke the invitation.');
  }
}
