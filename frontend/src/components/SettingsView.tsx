import React, { useEffect, useReducer, useState } from 'react';
import {
  ArrowRight,
  BookOpen,
  Bot,
  Building2,
  CheckCircle2,
  ChevronRight,
  Database,
  LayoutPanelLeft,
  LockKeyhole,
  LogOut,
  MonitorSmartphone,
  Plug,
  Settings2,
  ShieldCheck,
  Trash2,
  Users,
  Workflow,
} from 'lucide-react';
import type { CompanyProfile } from '../types';
import type { MeResponse } from '../auth/types';
import type { ViewId } from '../navigation';
import type { AuthorizedRequest } from '../services/n8nService';
import { getCompanyProfile } from '../services/companyService';
import { clearConversations } from '../services/conversationStorage';
import { asyncReducer, initialAsyncState } from '../services/asyncState';
import { canManageCompany } from '../services/permissions';
import { displayNameFromEmail } from '../utils/format';
import { StatusPill } from './StatusPill';
import {
  ErrorBanner,
  PageHeader,
  SectionCard,
  SkeletonBlock,
  Toggle,
} from './ui/primitives';

interface SettingsViewProps {
  user: MeResponse;
  request: AuthorizedRequest;
  onNavigate: (view: ViewId) => void;
  onLogout: () => void;
  isBusy: boolean;
  sidebarCollapsed: boolean;
  onToggleSidebarCollapsed: () => void;
}

const MODULE_LINKS: {
  view: ViewId;
  title: string;
  description: string;
  icon: React.ComponentType<{ className?: string }>;
}[] = [
  {
    view: 'agents',
    title: 'Agent Studio',
    description: 'Enable agents and tune handoff or knowledge settings.',
    icon: Bot,
  },
  {
    view: 'workflows',
    title: 'Workflow Builder',
    description: 'Configure, validate, execute and approve workflows.',
    icon: Workflow,
  },
  {
    view: 'integrations',
    title: 'Integrations',
    description: 'Provider configuration, credentials and webhooks.',
    icon: Plug,
  },
  {
    view: 'knowledge',
    title: 'Knowledge Base',
    description: 'Documents, indexing status and retrieval testing.',
    icon: BookOpen,
  },
  {
    view: 'team',
    title: 'Team Management',
    description: 'Members, roles and pending invitations.',
    icon: Users,
  },
  {
    view: 'activity',
    title: 'Activity & Logs',
    description: 'The unified tenant-scoped audit trail.',
    icon: Database,
  },
];

export const SettingsView: React.FC<SettingsViewProps> = ({
  user,
  request,
  onNavigate,
  onLogout,
  isBusy,
  sidebarCollapsed,
  onToggleSidebarCollapsed,
}) => {
  const [profileState, dispatchProfile] = useReducer(
    asyncReducer<CompanyProfile>,
    initialAsyncState<CompanyProfile>(),
  );
  const [localMessage, setLocalMessage] = useState<string | null>(null);
  const canManage = canManageCompany(user.role);

  useEffect(() => {
    let cancelled = false;
    dispatchProfile({ type: 'loading' });
    void getCompanyProfile(request)
      .then((profile) => {
        if (!cancelled) dispatchProfile({ type: 'success', data: profile });
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          dispatchProfile({
            type: 'error',
            error: error instanceof Error ? error.message : 'Could not load company profile.',
          });
        }
      });
    return () => {
      cancelled = true;
    };
    // Session-scoped request; the workspace is remounted per company.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const profile = profileState.data;

  const handleClearLocalChats = () => {
    if (
      !window.confirm(
        `Clear locally stored support conversations for ${user.company_name}? This only affects this browser and cannot be undone.`,
      )
    ) {
      return;
    }
    clearConversations(user.company_id);
    setLocalMessage('Local support conversations for this company were cleared.');
  };

  return (
    <div className="mx-auto w-full max-w-[1500px] space-y-4 p-4 sm:p-5 lg:p-6">
      <PageHeader
        eyebrow="Preferences"
        title="Settings"
        description="Profile, workspace, session and interface preferences. Only settings the product actually supports are shown."
      />

      <div className="grid grid-cols-1 gap-3 xl:grid-cols-[1.15fr_1fr]">
        <div className="space-y-3">
          <SectionCard
            title={
              <>
                <ShieldCheck className="h-4 w-4 text-brand-400" /> Personal profile
              </>
            }
            description="Read-only identity from your authenticated session."
          >
            <div className="flex items-center gap-3">
              <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl border border-brand-500/25 bg-brand-500/10 text-sm font-semibold text-brand-200">
                {displayNameFromEmail(user.email)
                  .split(' ')
                  .slice(0, 2)
                  .map((part) => part.charAt(0).toUpperCase())
                  .join('')}
              </span>
              <div className="min-w-0">
                <div className="truncate text-sm font-medium text-ink-100">
                  {displayNameFromEmail(user.email)}
                </div>
                <div className="truncate text-[11px] text-ink-500">{user.email}</div>
                <div className="mt-1 flex flex-wrap items-center gap-1.5">
                  <StatusPill status={user.role} />
                  <span className="text-[10px] text-ink-500">{user.company_name}</span>
                </div>
              </div>
            </div>
            <dl className="mt-3 grid grid-cols-2 gap-2 text-[10px]">
              <div className="rounded-xl border border-ink-800 bg-ink-950/50 px-2.5 py-2">
                <dt className="text-ink-500">User id</dt>
                <dd className="mt-0.5 font-mono text-ink-300">#{user.user_id}</dd>
              </div>
              <div className="rounded-xl border border-ink-800 bg-ink-950/50 px-2.5 py-2">
                <dt className="text-ink-500">Company id</dt>
                <dd className="mt-0.5 font-mono text-ink-300">#{user.company_id}</dd>
              </div>
            </dl>
            <p className="mt-3 rounded-xl border border-ink-800 bg-ink-950/40 px-3 py-2 text-[10px] leading-relaxed text-ink-500">
              Email and identity changes are not available in this workspace release; there is no
              profile-edit endpoint to connect them to.
            </p>
          </SectionCard>

          <SectionCard
            title={
              <>
                <Building2 className="h-4 w-4 text-brand-400" /> Workspace
              </>
            }
            description="The company in your verified session."
            actions={
              <button
                type="button"
                onClick={() => onNavigate('company')}
                className="inline-flex items-center gap-1 text-[10px] font-medium text-brand-300 hover:text-brand-200"
              >
                Company settings <ArrowRight className="h-3 w-3" />
              </button>
            }
          >
            {profileState.status === 'error' ? (
              <ErrorBanner
                message={profileState.error ?? 'Could not load the company profile.'}
              />
            ) : profile ? (
              <dl className="space-y-1.5 text-[11px]">
                <div className="flex items-center justify-between gap-2">
                  <dt className="text-ink-500">Name</dt>
                  <dd className="truncate font-medium text-ink-200">{profile.name}</dd>
                </div>
                <div className="flex items-center justify-between gap-2">
                  <dt className="text-ink-500">Slug</dt>
                  <dd className="font-mono text-ink-300">{profile.slug}</dd>
                </div>
                <div className="flex items-center justify-between gap-2">
                  <dt className="text-ink-500">Status</dt>
                  <dd>
                    <StatusPill status={profile.status} />
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-2">
                  <dt className="text-ink-500">Members</dt>
                  <dd className="text-ink-300">{profile.member_count}</dd>
                </div>
                <div className="flex items-center justify-between gap-2">
                  <dt className="text-ink-500">Your role</dt>
                  <dd className="capitalize text-ink-300">{profile.my_role}</dd>
                </div>
              </dl>
            ) : (
              <SkeletonBlock className="h-24" />
            )}
            {!canManage && (
              <p className="mt-3 text-[10px] text-ink-500">
                Only owners and admins can edit company identity settings.
              </p>
            )}
          </SectionCard>

          <SectionCard
            title={
              <>
                <MonitorSmartphone className="h-4 w-4 text-brand-400" /> Appearance & interface
              </>
            }
            description="Preferences stored in this browser."
          >
            <div className="space-y-2">
              <div className="flex items-center justify-between gap-3 rounded-xl border border-ink-800 bg-ink-950/50 px-3 py-2.5">
                <span className="text-xs text-ink-300">
                  Theme
                  <span className="mt-0.5 block text-[10px] text-ink-500">
                    The SupportPilot dark interface is the only supported theme.
                  </span>
                </span>
                <span className="inline-flex items-center gap-1.5 rounded-full border border-ink-700 bg-ink-900 px-2 py-1 text-[10px] text-ink-300">
                  <span className="h-2 w-2 rounded-full bg-ink-950 ring-1 ring-brand-500/60" />
                  Dark
                </span>
              </div>
              <Toggle
                checked={sidebarCollapsed}
                onChange={() => onToggleSidebarCollapsed()}
                label="Collapse navigation sidebar"
                description="Keeps the icon rail on desktop; the mobile drawer stays expanded."
              />
            </div>
          </SectionCard>
        </div>

        <div className="space-y-3">
          <SectionCard
            title={
              <>
                <LockKeyhole className="h-4 w-4 text-brand-400" /> Security & session
              </>
            }
            description="Facts about this authenticated session."
          >
            <ul className="space-y-2 text-[11px]">
              <li className="flex items-start gap-2 rounded-xl border border-ink-800 bg-ink-950/50 px-3 py-2">
                <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-brand-400" />
                <span className="text-ink-300">
                  Access token is held in memory only; the refresh token stays in an HttpOnly
                  cookie.
                </span>
              </li>
              <li className="flex items-start gap-2 rounded-xl border border-ink-800 bg-ink-950/50 px-3 py-2">
                <Building2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-brand-400" />
                <span className="text-ink-300">
                  Tenant scope is resolved server-side from your membership: {' '}
                  <span className="text-ink-100">{user.company_name}</span>.
                </span>
              </li>
              <li className="flex items-start gap-2 rounded-xl border border-ink-800 bg-ink-950/50 px-3 py-2">
                <Settings2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-brand-400" />
                <span className="text-ink-300">
                  Password reset and session/device management are not exposed in this release.
                </span>
              </li>
            </ul>
            <button
              type="button"
              onClick={onLogout}
              disabled={isBusy}
              className="sp-btn-danger mt-3 w-full py-2 text-xs"
            >
              <LogOut className="h-3.5 w-3.5" /> Sign out of this workspace
            </button>
          </SectionCard>

          <SectionCard
            title={
              <>
                <LayoutPanelLeft className="h-4 w-4 text-brand-400" /> Modules
              </>
            }
            description="Where each setting actually lives."
            bodyClassName="p-2"
          >
            <ul>
              {MODULE_LINKS.map((link) => {
                const Icon = link.icon;
                return (
                  <li key={link.view}>
                    <button
                      type="button"
                      onClick={() => onNavigate(link.view)}
                      className="group flex w-full items-center gap-2.5 rounded-xl px-2 py-2 text-left hover:bg-ink-900/60"
                    >
                      <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-ink-800 bg-ink-900 text-ink-400 group-hover:text-brand-300">
                        <Icon className="h-3.5 w-3.5" />
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="block text-[11px] font-medium text-ink-200">
                          {link.title}
                        </span>
                        <span className="block truncate text-[10px] text-ink-500">
                          {link.description}
                        </span>
                      </span>
                      <ChevronRight className="h-3.5 w-3.5 shrink-0 text-ink-600 group-hover:text-ink-300" />
                    </button>
                  </li>
                );
              })}
            </ul>
          </SectionCard>

          <SectionCard
            title={
              <>
                <Trash2 className="h-4 w-4 text-brand-400" /> Local data
              </>
            }
            description="Conversation history in this browser only."
          >
            <p className="text-[11px] leading-relaxed text-ink-400">
              Support conversations are stored per company in this browser and are cleared when
              you sign out. Clearing them now does not touch backend records.
            </p>
            <button
              type="button"
              onClick={handleClearLocalChats}
              className="sp-btn-secondary mt-3 w-full py-2 text-xs"
            >
              <Trash2 className="h-3.5 w-3.5" /> Clear this company&apos;s local chats
            </button>
            {localMessage && (
              <p className="mt-2 flex items-center gap-1.5 text-[10px] text-brand-300">
                <CheckCircle2 className="h-3 w-3" /> {localMessage}
              </p>
            )}
          </SectionCard>
        </div>
      </div>
    </div>
  );
};
