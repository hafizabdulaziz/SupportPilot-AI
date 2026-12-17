import React from 'react';
import { ChevronLeft, ChevronRight, ShieldCheck, X } from 'lucide-react';
import type { MeResponse } from '../../auth/types.ts';
import {
  NAV_GROUP_LABELS,
  type NavGroup,
  type NavItemDefinition,
  type ViewId,
} from '../../navigation.ts';
import { initialsFromEmail, displayNameFromEmail } from '../../utils/format.ts';
import { SupportPilotLogo } from '../ui/Logo.tsx';

interface AppSidebarProps {
  items: NavItemDefinition[];
  activeView: ViewId;
  onNavigate: (view: ViewId) => void;
  user: MeResponse;
  collapsed: boolean;
  onToggleCollapsed: () => void;
  mobileOpen: boolean;
  onCloseMobile: () => void;
}

const GROUP_ORDER: NavGroup[] = ['workspace', 'operations', 'administration'];

export const AppSidebar: React.FC<AppSidebarProps> = ({
  items,
  activeView,
  onNavigate,
  user,
  collapsed,
  onToggleCollapsed,
  mobileOpen,
  onCloseMobile,
}) => {
  const name = displayNameFromEmail(user.email);
  const initials = initialsFromEmail(user.email);

  const handleNavigate = (view: ViewId) => {
    onNavigate(view);
    onCloseMobile();
  };

  return (
    <>
      {mobileOpen && (
        <div
          className="fixed inset-0 z-40 bg-ink-950/75 backdrop-blur-sm lg:hidden"
          onClick={onCloseMobile}
          aria-hidden="true"
        />
      )}

      <aside
        aria-label="Primary navigation"
        className={`fixed inset-y-0 left-0 z-50 flex w-[272px] flex-col border-r border-ink-800/80 bg-ink-850 transition-transform duration-300 ease-out lg:static lg:z-auto lg:translate-x-0 ${
          mobileOpen ? 'translate-x-0' : '-translate-x-full'
        } ${collapsed ? 'lg:w-[80px]' : 'lg:w-[272px]'}`}
      >
        <div
          className={`flex h-16 shrink-0 items-center border-b border-ink-800/70 px-3.5 ${
            collapsed ? 'lg:justify-center' : 'justify-between'
          }`}
        >
          <button
            type="button"
            onClick={() => handleNavigate('dashboard')}
            className="min-w-0 rounded-xl text-left"
            title="SupportPilot dashboard"
          >
            {collapsed ? (
              <span className="hidden lg:block">
                <SupportPilotLogo size={38} showText={false} />
              </span>
            ) : null}
            <span className={collapsed ? 'lg:hidden' : ''}>
              <SupportPilotLogo size={38} />
            </span>
          </button>

          <button
            type="button"
            onClick={onCloseMobile}
            className="rounded-lg p-1.5 text-ink-400 hover:bg-ink-800 hover:text-ink-100 lg:hidden"
            aria-label="Close navigation"
          >
            <X className="h-4 w-4" />
          </button>

          {!collapsed && (
            <button
              type="button"
              onClick={onToggleCollapsed}
              className="hidden rounded-lg p-1.5 text-ink-500 hover:bg-ink-800 hover:text-ink-200 lg:inline-flex"
              aria-label="Collapse navigation"
              title="Collapse navigation"
            >
              <ChevronLeft className="h-4 w-4" />
            </button>
          )}
        </div>

        {collapsed && (
          <button
            type="button"
            onClick={onToggleCollapsed}
            className="mx-auto mt-3 hidden rounded-lg p-1.5 text-ink-500 hover:bg-ink-800 hover:text-ink-200 lg:inline-flex"
            aria-label="Expand navigation"
            title="Expand navigation"
          >
            <ChevronRight className="h-4 w-4" />
          </button>
        )}

        <nav className="min-h-0 flex-1 overflow-y-auto px-2.5 py-4 sp-scroll">
          {GROUP_ORDER.map((group) => {
            const groupItems = items.filter((item) => item.group === group);
            if (groupItems.length === 0) return null;
            return (
              <div key={group} className="mb-5 last:mb-0">
                <div
                  className={`mb-1.5 px-2.5 text-[9px] font-semibold uppercase tracking-[0.18em] text-ink-500 ${
                    collapsed ? 'lg:sr-only' : ''
                  }`}
                >
                  {NAV_GROUP_LABELS[group]}
                </div>
                <ul className="space-y-0.5">
                  {groupItems.map((item) => {
                    const Icon = item.icon;
                    const active = activeView === item.id;
                    return (
                      <li key={item.id}>
                        <button
                          type="button"
                          onClick={() => handleNavigate(item.id)}
                          aria-current={active ? 'page' : undefined}
                          title={collapsed ? item.label : item.description}
                          className={`group relative flex w-full items-center gap-2.5 rounded-xl px-2.5 py-2 text-left text-xs transition-colors ${
                            active
                              ? 'bg-brand-500/12 font-medium text-brand-200'
                              : 'text-ink-400 hover:bg-ink-800/60 hover:text-ink-100'
                          } ${collapsed ? 'lg:justify-center' : ''}`}
                        >
                          {active && (
                            <span
                              className="absolute inset-y-1.5 left-0 w-0.5 rounded-full bg-brand-400"
                              aria-hidden="true"
                            />
                          )}
                          <span
                            className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border transition-colors ${
                              active
                                ? 'border-brand-500/30 bg-brand-500/10 text-brand-300'
                                : 'border-transparent text-ink-500 group-hover:text-ink-300'
                            }`}
                          >
                            <Icon className="h-4 w-4" />
                          </span>
                          <span className={`min-w-0 truncate ${collapsed ? 'lg:hidden' : ''}`}>
                            {item.label}
                          </span>
                          {active && !collapsed && (
                            <span className="ml-auto h-1.5 w-1.5 shrink-0 rounded-full bg-brand-400 shadow-glow" />
                          )}
                        </button>
                      </li>
                    );
                  })}
                </ul>
              </div>
            );
          })}
        </nav>

        <div className="shrink-0 border-t border-ink-800/70 p-2.5">
          <div
            className={`mb-2 rounded-xl border border-ink-800 bg-ink-900/70 p-2.5 ${
              collapsed ? 'lg:hidden' : ''
            }`}
          >
            <div className="flex items-center gap-2 text-[10px] font-medium text-ink-300">
              <ShieldCheck className="h-3.5 w-3.5 shrink-0 text-brand-400" />
              <span className="truncate">Company-scoped session</span>
            </div>
            <p className="mt-1 truncate text-[10px] text-ink-500" title={user.company_name}>
              {user.company_name}
            </p>
          </div>

          <div
            className={`flex items-center gap-2.5 rounded-xl px-1.5 py-1.5 ${
              collapsed ? 'lg:justify-center' : ''
            }`}
          >
            <span
              className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-brand-500/25 bg-brand-500/10 text-[11px] font-semibold text-brand-200"
              aria-hidden="true"
            >
              {initials}
            </span>
            <div className={`min-w-0 flex-1 ${collapsed ? 'lg:hidden' : ''}`}>
              <div className="truncate text-[11px] font-medium text-ink-200" title={user.email}>
                {name}
              </div>
              <div className="truncate text-[10px] capitalize text-ink-500">
                {user.role} · {user.company_name}
              </div>
            </div>
          </div>
        </div>
      </aside>
    </>
  );
};
