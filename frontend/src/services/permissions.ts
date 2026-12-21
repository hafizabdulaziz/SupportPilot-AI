/**
 * Canonical frontend role capabilities for company administration.
 *
 * These helpers only shape the UI: every permission is enforced again by the
 * backend from the verified membership. Components must reuse these helpers
 * instead of hardcoding role strings.
 */

export type KnownRole = 'owner' | 'admin' | 'agent' | 'analyst';

const ALL_ROLES: readonly string[] = ['owner', 'admin', 'agent', 'analyst'];

export function isKnownRole(role: string | undefined | null): boolean {
  return !!role && ALL_ROLES.includes(role);
}

export function isOwner(role: string | undefined | null): boolean {
  return role === 'owner';
}

/** Owner or admin: company settings, team administration, sensitive activity. */
export function isOwnerOrAdmin(role: string | undefined | null): boolean {
  return role === 'owner' || role === 'admin';
}

/** Any authenticated company role can read the company profile and team list. */
export function canViewCompanyAdministration(role: string | undefined | null): boolean {
  return isKnownRole(role);
}

export function canManageCompany(role: string | undefined | null): boolean {
  return isOwnerOrAdmin(role);
}

export function canViewTeam(role: string | undefined | null): boolean {
  return isKnownRole(role);
}

export function canManageTeam(role: string | undefined | null): boolean {
  return isOwnerOrAdmin(role);
}

export function canViewActivity(role: string | undefined | null): boolean {
  return isKnownRole(role);
}

/** All company roles can read customer orders; owner/admin/agent can manage them. */
export function canReadOrders(role: string | undefined | null): boolean {
  return isKnownRole(role);
}

export function canManageOrders(role: string | undefined | null): boolean {
  return role === 'owner' || role === 'admin' || role === 'agent';
}

/** Company/membership audit events are visible to owner/admin only. */
export function canViewSensitiveActivity(role: string | undefined | null): boolean {
  return isOwnerOrAdmin(role);
}

/** Roles a member manager may assign, mirroring the backend matrix. */
export function assignableRoles(role: string | undefined | null): KnownRole[] {
  if (role === 'owner') return ['owner', 'admin', 'agent', 'analyst'];
  // Admins cannot mint other admins/owners; only an owner can.
  if (role === 'admin') return ['agent', 'analyst'];
  return [];
}

/** Whether ``actorRole`` may modify a member that currently has ``targetRole``. */
export function canManageMemberRole(
  actorRole: string | undefined | null,
  targetRole: string | undefined | null,
): boolean {
  if (actorRole === 'owner') return isKnownRole(targetRole);
  if (actorRole === 'admin') return targetRole === 'agent' || targetRole === 'analyst';
  return false;
}
