import type {
  CompanyInvitation,
  CompanyInvitationListResponse,
  CompanyMember,
  CompanyMemberInviteRequest,
  CompanyMemberListResponse,
  CompanyMemberUpdateRequest,
  CompanyProfile,
  CompanyProfileUpdateRequest,
} from '../types.ts';
import type { AuthorizedRequest } from './n8nService.ts';

export class CompanyServiceError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'CompanyServiceError';
  }
}

function toServiceError(error: unknown, fallback: string): CompanyServiceError {
  if (error instanceof CompanyServiceError) return error;
  if (error instanceof Error && error.message) return new CompanyServiceError(error.message);
  return new CompanyServiceError(fallback);
}

const SLUG_PATTERN = /^[a-z0-9][a-z0-9-]*$/;

/** Current company profile derived from the authenticated session server-side. */
export async function getCompanyProfile(request: AuthorizedRequest): Promise<CompanyProfile> {
  try {
    return await request<CompanyProfile>('/api/company', { method: 'GET' });
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not load company profile.');
  }
}

export async function updateCompanyProfile(
  payload: CompanyProfileUpdateRequest,
  request: AuthorizedRequest,
): Promise<CompanyProfile> {
  const body: CompanyProfileUpdateRequest = {};
  if (payload.name !== undefined) {
    const name = payload.name.trim();
    if (!name) throw new CompanyServiceError('Company name is required.');
    if (name.length > 120) throw new CompanyServiceError('Company name is too long.');
    body.name = name;
  }
  if (payload.slug !== undefined) {
    const slug = payload.slug.trim().toLowerCase();
    if (slug.length < 2 || slug.length > 60 || !SLUG_PATTERN.test(slug)) {
      throw new CompanyServiceError(
        'Slug must be 2-60 characters: lowercase letters, digits or dashes, starting with a letter or digit.',
      );
    }
    body.slug = slug;
  }
  if (body.name === undefined && body.slug === undefined) {
    throw new CompanyServiceError('Provide a company name or slug to update.');
  }
  try {
    return await request<CompanyProfile>('/api/company', {
      method: 'PUT',
      body: JSON.stringify(body),
    });
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not update company profile.');
  }
}

/** Owner-only rotation; the backend stores only an Argon2id hash. */
export async function updateCompanyAccessCode(
  accessCode: string,
  request: AuthorizedRequest,
): Promise<void> {
  const code = accessCode.trim();
  if (code.length < 12) {
    throw new CompanyServiceError('Company access code must be at least 12 characters.');
  }
  if (code.length > 128) {
    throw new CompanyServiceError('Company access code is too long.');
  }
  try {
    await request<{ success: boolean }>('/api/company/access-code', {
      method: 'PUT',
      body: JSON.stringify({ access_code: code }),
    });
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not update the company access code.');
  }
}

export async function listCompanyMembers(
  request: AuthorizedRequest,
): Promise<CompanyMember[]> {
  try {
    const data = await request<CompanyMemberListResponse>('/api/company/members', {
      method: 'GET',
    });
    return Array.isArray(data?.members) ? data.members : [];
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not load company members.');
  }
}

export async function inviteCompanyMember(
  payload: CompanyMemberInviteRequest,
  request: AuthorizedRequest,
): Promise<CompanyMember> {
  const email = payload.email.trim().toLowerCase();
  if (!email || !email.includes('@')) {
    throw new CompanyServiceError('A valid email address is required.');
  }
  if (!['admin', 'agent', 'analyst'].includes(payload.role)) {
    throw new CompanyServiceError('Owner cannot be assigned through an invitation.');
  }
  try {
    return await request<CompanyMember>('/api/company/members', {
      method: 'POST',
      body: JSON.stringify({ email, role: payload.role }),
    });
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not invite the member.');
  }
}

export async function updateCompanyMember(
  membershipId: number,
  payload: CompanyMemberUpdateRequest,
  request: AuthorizedRequest,
): Promise<CompanyMember> {
  if (payload.role === undefined && payload.status === undefined) {
    throw new CompanyServiceError('Provide a role or status to update.');
  }
  try {
    return await request<CompanyMember>(`/api/company/members/${membershipId}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    });
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not update the member.');
  }
}

export async function revokeCompanyMember(
  membershipId: number,
  request: AuthorizedRequest,
): Promise<CompanyMember> {
  try {
    return await request<CompanyMember>(`/api/company/members/${membershipId}`, {
      method: 'DELETE',
    });
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not revoke the member.');
  }
}

/** Pending invitations addressed to the authenticated user (any company). */
export async function listMyInvitations(
  request: AuthorizedRequest,
): Promise<CompanyInvitation[]> {
  try {
    const data = await request<CompanyInvitationListResponse>('/api/company/invitations', {
      method: 'GET',
    });
    return Array.isArray(data?.invitations) ? data.invitations : [];
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not load invitations.');
  }
}

export async function acceptInvitation(
  membershipId: number,
  request: AuthorizedRequest,
): Promise<CompanyInvitation> {
  try {
    return await request<CompanyInvitation>(
      `/api/company/invitations/${membershipId}/accept`,
      { method: 'POST' },
    );
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not accept the invitation.');
  }
}

export async function declineInvitation(
  membershipId: number,
  request: AuthorizedRequest,
): Promise<CompanyInvitation> {
  try {
    return await request<CompanyInvitation>(
      `/api/company/invitations/${membershipId}/decline`,
      { method: 'POST' },
    );
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not decline the invitation.');
  }
}
