import React, { useEffect, useReducer, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Loader2,
  Mail,
  Plus,
  RefreshCw,
  Trash2,
  User,
  Users,
} from 'lucide-react';
import type { CompanyInvitation, CompanyMember } from '../types';
import type { AuthorizedRequest } from '../services/n8nService';
import {
  acceptInvitation,
  CompanyServiceError,
  declineInvitation,
  inviteCompanyMember,
  listCompanyMembers,
  listMyInvitations,
  revokeCompanyMember,
  updateCompanyMember,
} from '../services/companyService';
import {
  assignableRoles,
  canManageMemberRole,
  canManageTeam,
  isOwner,
  type KnownRole,
} from '../services/permissions';
import {
  asyncReducer,
  initialAsyncState,
  isAsyncEmpty,
} from '../services/asyncState';
import { formatDateTime } from '../utils/format';
import { StatusPill } from './StatusPill';

interface TeamViewProps {
  request: AuthorizedRequest;
  currentRole: string;
  currentUserId: number;
  /** Called after the caller's own memberships change (invitation accepted). */
  onMembershipChanged?: () => void;
}

function errorText(error: unknown, fallback: string): string {
  if (error instanceof CompanyServiceError) return error.message;
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

export const TeamView: React.FC<TeamViewProps> = ({
  request,
  currentRole,
  currentUserId,
  onMembershipChanged,
}) => {
  const [membersState, dispatchMembers] = useReducer(
    asyncReducer<CompanyMember[]>,
    initialAsyncState<CompanyMember[]>(),
  );
  const [invitations, setInvitations] = useState<CompanyInvitation[]>([]);
  const [invitationsError, setInvitationsError] = useState<string | null>(null);
  const [inviteEmail, setInviteEmail] = useState('');
  const [inviteRole, setInviteRole] = useState<'admin' | 'agent' | 'analyst'>('agent');
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ tone: 'success' | 'error'; text: string } | null>(
    null,
  );

  const canManage = canManageTeam(currentRole);
  const members = membersState.data ?? [];
  const activeOwners = members.filter(
    (member) => member.role === 'owner' && member.status === 'active',
  ).length;

  const loadMembers = async () => {
    dispatchMembers({ type: 'loading' });
    try {
      const loaded = await listCompanyMembers(request);
      dispatchMembers({ type: 'success', data: loaded });
    } catch (error: unknown) {
      dispatchMembers({
        type: 'error',
        error: errorText(error, 'Could not load company members.'),
      });
    }
  };

  const loadInvitations = async () => {
    try {
      setInvitations(await listMyInvitations(request));
      setInvitationsError(null);
    } catch (error: unknown) {
      setInvitationsError(errorText(error, 'Could not load invitations.'));
    }
  };

  useEffect(() => {
    void loadMembers();
    void loadInvitations();
    // Intentionally keyed by company (component remount) rather than request identity.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleInvite = async (event: React.FormEvent) => {
    event.preventDefault();
    if (inviteRole === 'admin' && !isOwner(currentRole)) {
      setFeedback({ tone: 'error', text: 'Only an owner can invite an admin.' });
      return;
    }
    setBusyKey('invite');
    setFeedback(null);
    try {
      const invited = await inviteCompanyMember(
        { email: inviteEmail, role: inviteRole },
        request,
      );
      setInviteEmail('');
      setFeedback({
        tone: 'success',
        text: `Invitation created for ${invited.email} (${invited.role}). The user accepts it from their own Team view.`,
      });
      await loadMembers();
    } catch (error: unknown) {
      setFeedback({ tone: 'error', text: errorText(error, 'Could not invite the member.') });
    } finally {
      setBusyKey(null);
    }
  };

  const handleRoleChange = async (member: CompanyMember, nextRole: string) => {
    if (nextRole === member.role) return;
    if (
      !window.confirm(
        `Change ${member.email}'s role from ${member.role} to ${nextRole}?`,
      )
    ) {
      await loadMembers();
      return;
    }
    setBusyKey(`role-${member.membership_id}`);
    setFeedback(null);
    try {
      const updated = await updateCompanyMember(
        member.membership_id,
        { role: nextRole as KnownRole },
        request,
      );
      setFeedback({
        tone: 'success',
        text: `${updated.email} is now ${updated.role}.`,
      });
      await loadMembers();
    } catch (error: unknown) {
      setFeedback({ tone: 'error', text: errorText(error, 'Could not change the role.') });
      await loadMembers();
    } finally {
      setBusyKey(null);
    }
  };

  const handleStatus = async (
    member: CompanyMember,
    nextStatus: 'active' | 'suspended',
  ) => {
    const label = nextStatus === 'active' ? 'Reactivate' : 'Suspend';
    if (!window.confirm(`${label} ${member.email}?`)) return;
    setBusyKey(`status-${member.membership_id}`);
    setFeedback(null);
    try {
      const updated = await updateCompanyMember(
        member.membership_id,
        { status: nextStatus },
        request,
      );
      setFeedback({
        tone: 'success',
        text: `${updated.email} is now ${updated.status}.`,
      });
      await loadMembers();
    } catch (error: unknown) {
      setFeedback({ tone: 'error', text: errorText(error, 'Could not update the member.') });
    } finally {
      setBusyKey(null);
    }
  };

  const handleRevoke = async (member: CompanyMember) => {
    if (
      !window.confirm(
        `Revoke ${member.email}'s membership? Access ends immediately and the record is kept for audit.`,
      )
    ) {
      return;
    }
    setBusyKey(`revoke-${member.membership_id}`);
    setFeedback(null);
    try {
      await revokeCompanyMember(member.membership_id, request);
      setFeedback({ tone: 'success', text: `${member.email}'s membership was revoked.` });
      await loadMembers();
    } catch (error: unknown) {
      setFeedback({ tone: 'error', text: errorText(error, 'Could not revoke the member.') });
    } finally {
      setBusyKey(null);
    }
  };

  const handleInvitation = async (invitation: CompanyInvitation, accept: boolean) => {
    if (
      !window.confirm(
        accept
          ? `Accept the invitation to join ${invitation.company_name} as ${invitation.role}?`
          : `Decline the invitation to ${invitation.company_name}?`,
      )
    ) {
      return;
    }
    setBusyKey(`invite-${invitation.membership_id}`);
    setFeedback(null);
    try {
      if (accept) {
        await acceptInvitation(invitation.membership_id, request);
        onMembershipChanged?.();
        setFeedback({
          tone: 'success',
          text: `Joined ${invitation.company_name}. Use the company switcher to open it.`,
        });
      } else {
        await declineInvitation(invitation.membership_id, request);
        setFeedback({ tone: 'success', text: `Declined the invitation to ${invitation.company_name}.` });
      }
      await loadInvitations();
    } catch (error: unknown) {
      setFeedback({ tone: 'error', text: errorText(error, 'Could not update the invitation.') });
    } finally {
      setBusyKey(null);
    }
  };

  const roleOptions = assignableRoles(currentRole);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h1 className="text-base font-semibold text-slate-100">Team</h1>
          <p className="mt-0.5 text-[11px] text-slate-400">
            Company memberships, roles and invitation lifecycle. Roles are enforced by the
            backend from your verified session.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void loadMembers()}
          disabled={membersState.status === 'loading'}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-[11px] font-medium text-slate-300 hover:border-slate-600 hover:text-slate-100 disabled:opacity-50"
        >
          {membersState.status === 'loading' ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
          ) : (
            <RefreshCw className="h-3.5 w-3.5" />
          )}
          Refresh
        </button>
      </div>

      {feedback && (
        <div
          role={feedback.tone === 'error' ? 'alert' : 'status'}
          className={`flex items-center gap-2 rounded-xl border px-3 py-2 text-xs ${
            feedback.tone === 'success'
              ? 'border-emerald-500/25 bg-emerald-500/10 text-emerald-200'
              : 'border-rose-500/25 bg-rose-500/10 text-rose-200'
          }`}
        >
          {feedback.tone === 'success' ? (
            <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
          ) : (
            <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
          )}
          <span>{feedback.text}</span>
        </div>
      )}

      {invitations.length > 0 && (
        <section className="rounded-xl border border-indigo-500/30 bg-indigo-500/5 p-3">
          <h2 className="flex items-center gap-1.5 text-xs font-semibold text-indigo-200">
            <Mail className="h-3.5 w-3.5" /> Your pending invitations
          </h2>
          <p className="mt-0.5 text-[10px] text-slate-400">
            No email is sent in this deployment; invitations appear here for the matching
            account.
          </p>
          <ul className="mt-2 space-y-1.5">
            {invitations.map((invitation) => (
              <li
                key={invitation.membership_id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-800 bg-slate-950/60 px-2.5 py-2"
              >
                <div className="min-w-0">
                  <div className="text-xs font-medium text-slate-200">
                    {invitation.company_name}
                  </div>
                  <div className="text-[10px] text-slate-500">
                    {invitation.role} · invited {formatDateTime(invitation.invited_at)}
                  </div>
                </div>
                <div className="flex gap-1.5">
                  <button
                    type="button"
                    onClick={() => void handleInvitation(invitation, true)}
                    disabled={busyKey === `invite-${invitation.membership_id}`}
                    className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-2 py-1 text-[10px] font-medium text-emerald-200 hover:bg-emerald-500/20 disabled:opacity-50"
                  >
                    Accept
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleInvitation(invitation, false)}
                    disabled={busyKey === `invite-${invitation.membership_id}`}
                    className="rounded-lg border border-slate-700 bg-slate-900 px-2 py-1 text-[10px] font-medium text-slate-300 hover:text-slate-100 disabled:opacity-50"
                  >
                    Decline
                  </button>
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}
      {invitationsError && (
        <p role="alert" className="text-[11px] text-rose-300">
          {invitationsError}
        </p>
      )}

      {canManage && (
        <form
          onSubmit={(event) => void handleInvite(event)}
          className="rounded-xl border border-slate-800 bg-slate-900/50 p-3"
        >
          <h2 className="flex items-center gap-1.5 text-xs font-semibold text-slate-200">
            <Plus className="h-3.5 w-3.5" /> Invite an existing SupportPilot user
          </h2>
          <p className="mt-0.5 text-[10px] text-slate-500">
            The user must already have an account. The invitation is pending until the user
            accepts it.
          </p>
          <div className="mt-2 flex flex-wrap gap-2">
            <input
              type="email"
              value={inviteEmail}
              onChange={(event) => setInviteEmail(event.target.value)}
              placeholder="user@example.com"
              required
              className="min-w-48 flex-1 rounded-lg border border-slate-700 bg-slate-950/70 px-3 py-2 text-xs text-slate-100 outline-none placeholder:text-slate-500 focus:border-indigo-500"
            />
            <select
              value={inviteRole}
              onChange={(event) =>
                setInviteRole(event.target.value as 'admin' | 'agent' | 'analyst')
              }
              aria-label="Invitation role"
              className="rounded-lg border border-slate-700 bg-slate-950/70 px-2 py-2 text-xs text-slate-100"
            >
              <option value="agent">agent</option>
              <option value="analyst">analyst</option>
              {isOwner(currentRole) && <option value="admin">admin</option>}
            </select>
            <button
              type="submit"
              disabled={busyKey === 'invite' || !inviteEmail.trim()}
              className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-500/40 bg-indigo-600/20 px-3 py-2 text-[11px] font-medium text-indigo-200 hover:bg-indigo-600/30 disabled:opacity-50"
            >
              {busyKey === 'invite' ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Mail className="h-3.5 w-3.5" />
              )}
              Send invitation
            </button>
          </div>
        </form>
      )}

      {membersState.status === 'error' ? (
        <div
          role="alert"
          className="flex items-center gap-2 rounded-xl border border-rose-500/25 bg-rose-500/10 px-3 py-2 text-xs text-rose-200"
        >
          <AlertTriangle className="h-3.5 w-3.5" />
          <span>{membersState.error}</span>
          <button
            type="button"
            onClick={() => void loadMembers()}
            className="ml-auto underline underline-offset-2"
          >
            Retry
          </button>
        </div>
      ) : membersState.status === 'loading' && members.length === 0 ? (
        <div className="flex items-center gap-2 rounded-xl border border-slate-800 bg-slate-900/40 px-3 py-6 text-xs text-slate-400">
          <Loader2 className="h-4 w-4 animate-spin" /> Loading team…
        </div>
      ) : isAsyncEmpty(membersState) ? (
        <p className="rounded-xl border border-slate-800 bg-slate-900/40 px-3 py-4 text-xs text-slate-400">
          No memberships recorded for this company.
        </p>
      ) : (
        <section className="space-y-2">
          <div className="flex flex-wrap gap-1.5 text-[10px] text-slate-400">
            <span className="rounded-full border border-slate-700 bg-slate-900 px-2 py-0.5">
              {members.length} members
            </span>
            <span className="rounded-full border border-slate-700 bg-slate-900 px-2 py-0.5">
              {activeOwners} active owner(s)
            </span>
            <span className="rounded-full border border-slate-700 bg-slate-900 px-2 py-0.5">
              {members.filter((member) => member.status === 'pending_invite').length} pending
              invite(s)
            </span>
          </div>
          {members.map((member) => {
            const manageable =
              canManage && !member.is_self && canManageMemberRole(currentRole, member.role);
            const lastOwner =
              member.role === 'owner' && member.status === 'active' && activeOwners <= 1;
            const rowBusy =
              busyKey === `role-${member.membership_id}` ||
              busyKey === `status-${member.membership_id}` ||
              busyKey === `revoke-${member.membership_id}`;
            return (
              <article
                key={member.membership_id}
                className="rounded-xl border border-slate-800 bg-slate-900/50 p-3"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="flex min-w-0 items-start gap-2.5">
                    <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-slate-700 bg-slate-950/60 text-slate-400">
                      <User className="h-3.5 w-3.5" />
                    </span>
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="truncate text-xs font-medium text-slate-200">
                          {member.email}
                        </span>
                        {member.is_self && (
                          <span className="rounded-full border border-indigo-500/30 bg-indigo-500/10 px-1.5 py-0.5 text-[9px] text-indigo-300">
                            you
                          </span>
                        )}
                        <StatusPill status={member.status} />
                      </div>
                      <div className="mt-0.5 text-[10px] text-slate-500">
                        user #{member.user_id} · joined {formatDateTime(member.created_at)} ·
                        updated {formatDateTime(member.updated_at)}
                      </div>
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    {manageable && roleOptions.length > 0 ? (
                      <select
                        value={member.role}
                        disabled={rowBusy || lastOwner}
                        title={
                          lastOwner
                            ? 'A company must keep at least one active owner.'
                            : 'Change role'
                        }
                        onChange={(event) =>
                          void handleRoleChange(member, event.target.value)
                        }
                        aria-label={`Role for ${member.email}`}
                        className="rounded-lg border border-slate-700 bg-slate-950/70 px-2 py-1 text-[10px] text-slate-100 disabled:opacity-50"
                      >
                        {[member.role, ...roleOptions.filter((role) => role !== member.role)].map(
                          (role) => (
                            <option key={role} value={role}>
                              {role}
                            </option>
                          ),
                        )}
                      </select>
                    ) : (
                      <span className="rounded-full border border-slate-700 bg-slate-950/60 px-2 py-0.5 text-[10px] text-slate-300">
                        {member.role}
                      </span>
                    )}
                    {manageable && member.status === 'active' && (
                      <button
                        type="button"
                        onClick={() => void handleStatus(member, 'suspended')}
                        disabled={rowBusy || lastOwner}
                        className="rounded-lg border border-amber-500/30 bg-amber-500/10 px-2 py-1 text-[10px] font-medium text-amber-200 hover:bg-amber-500/20 disabled:opacity-50"
                      >
                        Suspend
                      </button>
                    )}
                    {manageable && (member.status === 'suspended' || member.status === 'revoked') && (
                      <button
                        type="button"
                        onClick={() => void handleStatus(member, 'active')}
                        disabled={rowBusy}
                        className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-2 py-1 text-[10px] font-medium text-emerald-200 hover:bg-emerald-500/20 disabled:opacity-50"
                      >
                        Reactivate
                      </button>
                    )}
                    {manageable && member.status !== 'revoked' && (
                      <button
                        type="button"
                        onClick={() => void handleRevoke(member)}
                        disabled={rowBusy || lastOwner}
                        className="inline-flex items-center gap-1 rounded-lg border border-rose-500/30 bg-rose-500/10 px-2 py-1 text-[10px] font-medium text-rose-200 hover:bg-rose-500/20 disabled:opacity-50"
                      >
                        <Trash2 className="h-3 w-3" /> Revoke
                      </button>
                    )}
                    {rowBusy && <Loader2 className="h-3.5 w-3.5 animate-spin text-indigo-400" />}
                  </div>
                </div>
                {member.is_self && currentUserId === member.user_id && (
                  <p className="mt-1.5 text-[10px] text-slate-500">
                    You cannot change your own role or status.
                  </p>
                )}
                {lastOwner && (
                  <p className="mt-1.5 text-[10px] text-amber-300/80">
                    This is the last active owner; demoting, suspending or revoking is blocked.
                  </p>
                )}
              </article>
            );
          })}
        </section>
      )}

      {!canManage && (
        <div className="flex items-center gap-2 rounded-xl border border-slate-800 bg-slate-900/50 px-3 py-2 text-[11px] text-slate-400">
          <Users className="h-3.5 w-3.5" /> Read-only view: only owners and admins can invite or
          change members.
        </div>
      )}
    </div>
  );
};
