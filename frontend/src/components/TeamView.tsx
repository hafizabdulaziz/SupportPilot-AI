import React, { useEffect, useReducer, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Copy,
  Link2,
  Loader2,
  Mail,
  Plus,
  RefreshCw,
  Trash2,
  User,
  Users,
} from 'lucide-react';
import type { AccessInvitationOut, CompanyInvitation, CompanyMember } from '../types';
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
import {
  createAccessInvitation,
  InvitationServiceError,
  listAccessInvitations,
  revokeAccessInvitation,
} from '../services/invitationService';

interface TeamViewProps {
  request: AuthorizedRequest;
  currentRole: string;
  currentUserId: number;
  /** Called after the caller's own memberships change (invitation accepted). */
  onMembershipChanged?: () => void;
}

function errorText(error: unknown, fallback: string): string {
  if (error instanceof CompanyServiceError || error instanceof InvitationServiceError) {
    return error.message;
  }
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
  const [accessEmail, setAccessEmail] = useState('');
  const [accessRole, setAccessRole] = useState<'admin' | 'agent' | 'analyst'>('agent');
  const [accessInvitations, setAccessInvitations] = useState<AccessInvitationOut[]>([]);
  const [accessInvitationsError, setAccessInvitationsError] = useState<string | null>(null);
  const [accessInvitationsLoading, setAccessInvitationsLoading] = useState(false);
  const [createdInviteLink, setCreatedInviteLink] = useState<string | null>(null);
  const [linkCopied, setLinkCopied] = useState(false);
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

  const loadAccessInvitations = async () => {
    if (!canManage) return;
    setAccessInvitationsLoading(true);
    try {
      setAccessInvitations(await listAccessInvitations(request));
      setAccessInvitationsError(null);
    } catch (error: unknown) {
      setAccessInvitationsError(errorText(error, 'Could not load access links.'));
    } finally {
      setAccessInvitationsLoading(false);
    }
  };

  useEffect(() => {
    void loadMembers();
    void loadInvitations();
    void loadAccessInvitations();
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

  const handleCreateAccessLink = async (event: React.FormEvent) => {
    event.preventDefault();
    if (accessRole === 'admin' && !isOwner(currentRole)) {
      setFeedback({ tone: 'error', text: 'Only an owner can invite an admin.' });
      return;
    }
    setBusyKey('access-create');
    setFeedback(null);
    setCreatedInviteLink(null);
    setLinkCopied(false);
    try {
      const created = await createAccessInvitation(accessEmail, accessRole, request);
      if (created.invite_token) {
        setCreatedInviteLink(
          `${window.location.origin}/?invite=${encodeURIComponent(created.invite_token)}`,
        );
      }
      setAccessEmail('');
      setFeedback({
        tone: 'success',
        text: `Access link created for ${created.email} (${created.role}). Share it only with that person.`,
      });
      await loadAccessInvitations();
    } catch (error: unknown) {
      setFeedback({ tone: 'error', text: errorText(error, 'Could not create the access link.') });
    } finally {
      setBusyKey(null);
    }
  };

  const handleCopyLink = async () => {
    if (!createdInviteLink) return;
    try {
      await navigator.clipboard.writeText(createdInviteLink);
      setLinkCopied(true);
    } catch {
      setFeedback({
        tone: 'error',
        text: 'Clipboard access is unavailable. Select and copy the link manually.',
      });
    }
  };

  const handleRevokeAccessLink = async (invitation: AccessInvitationOut) => {
    if (!window.confirm(`Revoke the access link for ${invitation.email}?`)) return;
    setBusyKey(`access-revoke-${invitation.id}`);
    setFeedback(null);
    try {
      await revokeAccessInvitation(invitation.id, request);
      setFeedback({ tone: 'success', text: `Access link for ${invitation.email} revoked.` });
      await loadAccessInvitations();
    } catch (error: unknown) {
      setFeedback({ tone: 'error', text: errorText(error, 'Could not revoke the access link.') });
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
          <h1 className="text-base font-semibold text-ink-100">Team</h1>
          <p className="mt-0.5 text-[11px] text-ink-400">
            Company memberships, roles and invitation lifecycle. Roles are enforced by the
            backend from your verified session.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void loadMembers()}
          disabled={membersState.status === 'loading'}
          className="inline-flex items-center gap-1.5 rounded-lg border border-ink-700 bg-ink-900 px-2.5 py-1.5 text-[11px] font-medium text-ink-300 hover:border-ink-600 hover:text-ink-100 disabled:opacity-50"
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
        <section className="rounded-xl border border-brand-400/30 bg-brand-400/5 p-3">
          <h2 className="flex items-center gap-1.5 text-xs font-semibold text-brand-100">
            <Mail className="h-3.5 w-3.5" /> Your pending invitations
          </h2>
          <p className="mt-0.5 text-[10px] text-ink-400">
            No email is sent in this deployment; invitations appear here for the matching
            account.
          </p>
          <ul className="mt-2 space-y-1.5">
            {invitations.map((invitation) => (
              <li
                key={invitation.membership_id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-ink-800 bg-ink-950/60 px-2.5 py-2"
              >
                <div className="min-w-0">
                  <div className="text-xs font-medium text-ink-200">
                    {invitation.company_name}
                  </div>
                  <div className="text-[10px] text-ink-500">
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
                    className="rounded-lg border border-ink-700 bg-ink-900 px-2 py-1 text-[10px] font-medium text-ink-300 hover:text-ink-100 disabled:opacity-50"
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
          className="rounded-xl border border-ink-800 bg-ink-900/50 p-3"
        >
          <h2 className="flex items-center gap-1.5 text-xs font-semibold text-ink-200">
            <Plus className="h-3.5 w-3.5" /> Invite an existing SupportPilot user
          </h2>
          <p className="mt-0.5 text-[10px] text-ink-500">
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
              className="min-w-48 flex-1 rounded-lg border border-ink-700 bg-ink-950/70 px-3 py-2 text-xs text-ink-100 outline-none placeholder:text-ink-500 focus:border-brand-400"
            />
            <select
              value={inviteRole}
              onChange={(event) =>
                setInviteRole(event.target.value as 'admin' | 'agent' | 'analyst')
              }
              aria-label="Invitation role"
              className="rounded-lg border border-ink-700 bg-ink-950/70 px-2 py-2 text-xs text-ink-100"
            >
              <option value="agent">agent</option>
              <option value="analyst">analyst</option>
              {isOwner(currentRole) && <option value="admin">admin</option>}
            </select>
            <button
              type="submit"
              disabled={busyKey === 'invite' || !inviteEmail.trim()}
              className="inline-flex items-center gap-1.5 rounded-lg border border-brand-400/40 bg-brand-500/20 px-3 py-2 text-[11px] font-medium text-brand-100 hover:bg-brand-500/30 disabled:opacity-50"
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

      {canManage && (
        <section className="rounded-xl border border-ink-800 bg-ink-900/50 p-3">
          <form onSubmit={(event) => void handleCreateAccessLink(event)}>
            <h2 className="flex items-center gap-1.5 text-xs font-semibold text-ink-200">
              <Link2 className="h-3.5 w-3.5" /> Invite by secure access link
            </h2>
            <p className="mt-0.5 text-[10px] text-ink-500">
              For a new employee who does not have an account yet. The single-use link expires
              and can be revoked; it is shown only once.
            </p>
            <div className="mt-2 flex flex-wrap gap-2">
              <input
                type="email"
                value={accessEmail}
                onChange={(event) => setAccessEmail(event.target.value)}
                placeholder="new.employee@example.com"
                aria-label="Access link email"
                required
                className="min-w-48 flex-1 rounded-lg border border-ink-700 bg-ink-950/70 px-3 py-2 text-xs text-ink-100 outline-none placeholder:text-ink-500 focus:border-brand-400"
              />
              <select
                value={accessRole}
                onChange={(event) =>
                  setAccessRole(event.target.value as 'admin' | 'agent' | 'analyst')
                }
                aria-label="Access link role"
                className="rounded-lg border border-ink-700 bg-ink-950/70 px-2 py-2 text-xs text-ink-100"
              >
                <option value="agent">agent</option>
                <option value="analyst">analyst</option>
                {isOwner(currentRole) && <option value="admin">admin</option>}
              </select>
              <button
                type="submit"
                disabled={busyKey === 'access-create' || !accessEmail.trim()}
                className="inline-flex items-center gap-1.5 rounded-lg border border-brand-400/40 bg-brand-500/20 px-3 py-2 text-[11px] font-medium text-brand-100 hover:bg-brand-500/30 disabled:opacity-50"
              >
                {busyKey === 'access-create' ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Link2 className="h-3.5 w-3.5" />
                )}
                Create link
              </button>
            </div>
          </form>

          {createdInviteLink && (
            <div className="mt-2 rounded-lg border border-brand-500/25 bg-brand-500/5 p-2.5">
              <p className="text-[10px] text-ink-300">
                Share this once with the invited person. It is not stored in readable form.
              </p>
              <div className="mt-1.5 flex flex-wrap items-center gap-2">
                <code className="min-w-0 flex-1 break-all rounded bg-ink-950 px-2 py-1 font-mono text-[9px] text-brand-200">
                  {createdInviteLink}
                </code>
                <button
                  type="button"
                  onClick={() => void handleCopyLink()}
                  className="inline-flex items-center gap-1 rounded-lg border border-ink-700 bg-ink-900 px-2 py-1 text-[10px] text-ink-300 hover:text-ink-100"
                >
                  {linkCopied ? (
                    <CheckCircle2 className="h-3 w-3 text-brand-300" />
                  ) : (
                    <Copy className="h-3 w-3" />
                  )}
                  {linkCopied ? 'Copied' : 'Copy'}
                </button>
              </div>
            </div>
          )}

          {accessInvitationsError && (
            <p role="alert" className="mt-2 text-[10px] text-rose-300">
              {accessInvitationsError}
            </p>
          )}

          {accessInvitations.length > 0 && (
            <div className="mt-2">
              <div className="flex items-center justify-between gap-2 text-[10px] text-ink-500">
                <span>Recent access links</span>
                <button
                  type="button"
                  onClick={() => void loadAccessInvitations()}
                  disabled={accessInvitationsLoading}
                  className="inline-flex items-center gap-1 hover:text-ink-200 disabled:opacity-50"
                >
                  {accessInvitationsLoading ? (
                    <Loader2 className="h-2.5 w-2.5 animate-spin" />
                  ) : (
                    <RefreshCw className="h-2.5 w-2.5" />
                  )}
                  Reload
                </button>
              </div>
              <ul className="mt-1 space-y-1">
                {accessInvitations.slice(0, 8).map((invitation) => (
                  <li
                    key={invitation.id}
                    className="flex flex-wrap items-center gap-2 rounded-lg border border-ink-800 bg-ink-950/50 px-2.5 py-1.5 text-[10px]"
                  >
                    <span className="min-w-0 flex-1 truncate text-ink-300">
                      {invitation.email}
                    </span>
                    <span className="capitalize text-ink-500">{invitation.role}</span>
                    <StatusPill status={invitation.status} />
                    <span className="text-ink-500">
                      {invitation.status === 'pending'
                        ? `expires ${formatDateTime(invitation.expires_at)}`
                        : formatDateTime(invitation.accepted_at ?? invitation.created_at)}
                    </span>
                    {invitation.status === 'pending' && (
                      <button
                        type="button"
                        onClick={() => void handleRevokeAccessLink(invitation)}
                        disabled={busyKey === `access-revoke-${invitation.id}`}
                        className="rounded border border-rose-500/30 px-1.5 py-0.5 text-rose-300 hover:bg-rose-500/10 disabled:opacity-50"
                      >
                        Revoke
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>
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
        <div className="flex items-center gap-2 rounded-xl border border-ink-800 bg-ink-900/40 px-3 py-6 text-xs text-ink-400">
          <Loader2 className="h-4 w-4 animate-spin" /> Loading team…
        </div>
      ) : isAsyncEmpty(membersState) ? (
        <p className="rounded-xl border border-ink-800 bg-ink-900/40 px-3 py-4 text-xs text-ink-400">
          No memberships recorded for this company.
        </p>
      ) : (
        <section className="space-y-2">
          <div className="flex flex-wrap gap-1.5 text-[10px] text-ink-400">
            <span className="rounded-full border border-ink-700 bg-ink-900 px-2 py-0.5">
              {members.length} members
            </span>
            <span className="rounded-full border border-ink-700 bg-ink-900 px-2 py-0.5">
              {activeOwners} active owner(s)
            </span>
            <span className="rounded-full border border-ink-700 bg-ink-900 px-2 py-0.5">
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
                className="rounded-xl border border-ink-800 bg-ink-900/50 p-3"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="flex min-w-0 items-start gap-2.5">
                    <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-ink-700 bg-ink-950/60 text-ink-400">
                      <User className="h-3.5 w-3.5" />
                    </span>
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="truncate text-xs font-medium text-ink-200">
                          {member.email}
                        </span>
                        {member.is_self && (
                          <span className="rounded-full border border-brand-400/30 bg-brand-400/10 px-1.5 py-0.5 text-[9px] text-brand-200">
                            you
                          </span>
                        )}
                        <StatusPill status={member.status} />
                      </div>
                      <div className="mt-0.5 text-[10px] text-ink-500">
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
                        className="rounded-lg border border-ink-700 bg-ink-950/70 px-2 py-1 text-[10px] text-ink-100 disabled:opacity-50"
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
                      <span className="rounded-full border border-ink-700 bg-ink-950/60 px-2 py-0.5 text-[10px] text-ink-300">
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
                    {rowBusy && <Loader2 className="h-3.5 w-3.5 animate-spin text-brand-300" />}
                  </div>
                </div>
                {member.is_self && currentUserId === member.user_id && (
                  <p className="mt-1.5 text-[10px] text-ink-500">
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
        <div className="flex items-center gap-2 rounded-xl border border-ink-800 bg-ink-900/50 px-3 py-2 text-[11px] text-ink-400">
          <Users className="h-3.5 w-3.5" /> Read-only view: only owners and admins can invite or
          change members.
        </div>
      )}
    </div>
  );
};
