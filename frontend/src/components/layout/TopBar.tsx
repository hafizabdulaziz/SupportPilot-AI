import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  Building2,
  Check,
  ChevronDown,
  CircleUserRound,
  Expand,
  KeyRound,
  Loader2,
  LogOut,
  Menu,
  Minimize,
  Search,
  Settings,
  ShieldCheck,
} from 'lucide-react';
import type { AgentOut } from '../../types.ts';
import type { MeResponse } from '../../auth/types.ts';
import type { NavItemDefinition, ViewId } from '../../navigation.ts';
import { useSystemHealth } from '../../hooks/useSystemHealth.ts';
import { CommandPalette, type CommandItem } from './CommandPalette.tsx';
import { UserAvatar } from '../ui/UserAvatar.tsx';
import { ThemeQuickToggle } from '../ui/ThemeToggle.tsx';

interface TopBarProps {
  user: MeResponse;
  navItems: NavItemDefinition[];
  agents: AgentOut[];
  activeView: ViewId;
  onOpenMobileNav: () => void;
  onNavigate: (view: ViewId) => void;
  onLogout: () => void;
  onSwitchCompany: (companyId: number, companyAccessCode?: string) => Promise<void>;
  isBusy: boolean;
}

const HEALTH_STYLES: Record<string, { dot: string; text: string; ring: string }> = {
  checking: { dot: 'bg-gold-400 animate-pulse-soft', text: 'text-gold-300', ring: 'border-gold-400/20 bg-gold-400/5' },
  operational: { dot: 'bg-brand-400', text: 'text-brand-300', ring: 'border-brand-500/20 bg-brand-500/5' },
  degraded: { dot: 'bg-gold-400', text: 'text-gold-300', ring: 'border-gold-400/20 bg-gold-400/5' },
  unreachable: { dot: 'bg-danger', text: 'text-rose-300', ring: 'border-danger/20 bg-danger/5' },
};

export const TopBar: React.FC<TopBarProps> = ({
  user,
  navItems,
  agents,
  activeView,
  onOpenMobileNav,
  onNavigate,
  onLogout,
  onSwitchCompany,
  isBusy,
}) => {
  const health = useSystemHealth();
  const healthStyle = HEALTH_STYLES[health.status];
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [userMenuOpen, setUserMenuOpen] = useState(false);
  const [switchingTo, setSwitchingTo] = useState<number | null>(null);
  const [switchCode, setSwitchCode] = useState('');
  const [switchError, setSwitchError] = useState<string | null>(null);
  const menuRef = useRef<HTMLDivElement>(null);

  const [isFullscreen, setIsFullscreen] = useState<boolean>(
    () => typeof document !== 'undefined' && Boolean(document.fullscreenElement),
  );
  const fullscreenSupported =
    typeof document !== 'undefined' && Boolean(document.fullscreenEnabled);

  useEffect(() => {
    const onChange = () => setIsFullscreen(Boolean(document.fullscreenElement));
    document.addEventListener('fullscreenchange', onChange);
    return () => document.removeEventListener('fullscreenchange', onChange);
  }, []);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        setPaletteOpen((open) => !open);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  useEffect(() => {
    if (!userMenuOpen) return;
    const onPointerDown = (event: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(event.target as Node)) {
        setUserMenuOpen(false);
      }
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setUserMenuOpen(false);
    };
    document.addEventListener('mousedown', onPointerDown);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onPointerDown);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [userMenuOpen]);

  const commandItems = useMemo<CommandItem[]>(() => {
    const navigation: CommandItem[] = navItems.map((item) => ({
      id: `nav:${item.id}`,
      label: item.label,
      group: 'Navigation',
      hint: item.description,
      icon: item.icon,
      onSelect: () => onNavigate(item.id),
    }));
    const agentItems: CommandItem[] = agents.map((agent) => ({
      id: `agent:${agent.id}`,
      label: agent.name,
      group: 'Agents',
      hint: `${agent.available ? 'Available' : 'Disabled'} · ${agent.tools.length} tool${
        agent.tools.length === 1 ? '' : 's'
      }`,
      onSelect: () => onNavigate('agents'),
    }));
    return [...navigation, ...agentItems];
  }, [agents, navItems, onNavigate]);

  const memberships = user.memberships.filter((membership) => membership.status === 'active');

  const toggleFullscreen = async () => {
    try {
      if (document.fullscreenElement) {
        await document.exitFullscreen();
      } else {
        await document.documentElement.requestFullscreen();
      }
    } catch {
      // Browsers may reject fullscreen without a direct user gesture; the
      // fullscreenchange listener keeps the icon truthful either way.
    }
  };

  const handleSwitch = async (companyId: number) => {
    setSwitchError(null);
    setSwitchingTo(companyId);
    try {
      await onSwitchCompany(companyId, switchCode);
      setSwitchCode('');
      setUserMenuOpen(false);
    } catch (error: unknown) {
      setSwitchError(error instanceof Error ? error.message : 'Could not switch company.');
    } finally {
      setSwitchingTo(null);
    }
  };

  return (
    <>
      <header className="relative z-30 flex h-16 shrink-0 items-center gap-2 border-b border-ink-800/80 bg-ink-950/85 px-3 backdrop-blur-md sm:px-4 lg:px-5">
        <button
          type="button"
          onClick={onOpenMobileNav}
          className="rounded-xl p-2 text-ink-400 hover:bg-ink-800 hover:text-ink-100 lg:hidden"
          aria-label="Open navigation"
        >
          <Menu className="h-5 w-5" />
        </button>

        <button
          type="button"
          onClick={() => setPaletteOpen(true)}
          aria-haspopup="dialog"
          className="group hidden h-9 min-w-0 max-w-md flex-1 items-center gap-2 rounded-xl border border-ink-800 bg-ink-900/60 px-3 text-left text-xs text-ink-500 transition-colors hover:border-ink-700 hover:text-ink-300 sm:flex"
        >
          <Search className="h-3.5 w-3.5 shrink-0" />
          <span className="min-w-0 flex-1 truncate">Search pages, agents and actions…</span>
          <span className="sp-kbd">Ctrl K</span>
        </button>

        <button
          type="button"
          onClick={() => setPaletteOpen(true)}
          className="rounded-xl p-2 text-ink-400 hover:bg-ink-800 hover:text-ink-100 sm:hidden"
          aria-label="Open search"
        >
          <Search className="h-5 w-5" />
        </button>

        <div className="ml-auto flex items-center gap-1 sm:gap-1.5">
          <button
            type="button"
            onClick={health.refresh}
            title={`${health.detail}${health.checkedAt ? ` Checked ${health.checkedAt.toLocaleTimeString()}.` : ''}`}
            className={`hidden items-center gap-1.5 rounded-full border px-2.5 py-1 text-[10px] font-medium transition-colors hover:brightness-110 sm:inline-flex ${healthStyle.ring} ${healthStyle.text}`}
            aria-label={`System status: ${health.label}. Refresh.`}
          >
            <span className={`h-1.5 w-1.5 rounded-full ${healthStyle.dot}`} aria-hidden="true" />
            <span>{health.label}</span>
          </button>

          <span
            className={`inline-flex h-2 w-2 rounded-full sm:hidden ${healthStyle.dot}`}
            title={health.label}
            aria-label={`System status: ${health.label}`}
          />

          {fullscreenSupported && (
            <button
              type="button"
              onClick={() => void toggleFullscreen()}
              className="hidden rounded-xl p-2 text-ink-400 hover:bg-ink-800 hover:text-ink-100 md:inline-flex"
              aria-label={isFullscreen ? 'Exit fullscreen' : 'Enter fullscreen'}
              title={isFullscreen ? 'Exit fullscreen' : 'Enter fullscreen'}
            >
              {isFullscreen ? <Minimize className="h-4 w-4" /> : <Expand className="h-4 w-4" />}
            </button>
          )}

          <ThemeQuickToggle />

          <button
            type="button"
            onClick={() => onNavigate('settings')}
            className={`inline-flex h-10 w-10 items-center justify-center rounded-xl transition-colors ${
              activeView === 'settings'
                ? 'bg-brand-500/12 text-brand-300'
                : 'text-ink-400 hover:bg-ink-800 hover:text-ink-100'
            }`}
            aria-label="Open settings"
            title="Settings"
          >
            <Settings className="h-4 w-4" />
          </button>

          <div className="relative" ref={menuRef}>
            <button
              type="button"
              onClick={() => setUserMenuOpen((open) => !open)}
              aria-haspopup="menu"
              aria-expanded={userMenuOpen}
              className="flex items-center gap-2 rounded-xl border border-ink-800 bg-ink-900/60 py-1 pl-1 pr-1.5 transition-colors hover:border-ink-700 sm:pr-2"
            >
              <UserAvatar size="sm" />
              <span className="hidden max-w-28 min-w-0 text-left md:block">
                <span className="block truncate text-[11px] font-medium text-ink-200">
                  {user.display_name?.trim() || 'Account'}
                </span>
                <span className="block truncate text-[9px] capitalize text-ink-500">
                  {user.role}
                </span>
              </span>
              <ChevronDown className="hidden h-3 w-3 text-ink-500 sm:block" />
            </button>

            {userMenuOpen && (
              <div
                role="menu"
                aria-label="Account menu"
                className="absolute right-0 top-[calc(100%+8px)] z-[60] w-72 overflow-hidden rounded-2xl border border-ink-700 bg-surface shadow-2xl shadow-black/60 animate-fade-in"
              >
                <div className="border-b border-ink-800 p-3">
                  <div className="flex items-center gap-2.5">
                    <UserAvatar size="md" />
                    <div className="min-w-0">
                      <div className="truncate text-xs font-medium text-ink-100">
                        {user.email}
                      </div>
                      <div className="truncate text-[10px] capitalize text-ink-500">
                        {user.display_name?.trim()
                          ? `${user.display_name} · ${user.role}`
                          : `${user.role} account`}
                      </div>
                    </div>
                  </div>
                  <div className="mt-2 flex items-center gap-1.5 text-[10px] text-ink-500">
                    <ShieldCheck className="h-3 w-3 text-brand-400" />
                    <span className="capitalize">{user.role}</span>
                    <span>·</span>
                    <span className="truncate">{user.company_name}</span>
                  </div>
                </div>

                {memberships.length > 1 && (
                  <div className="border-b border-ink-800 p-2">
                    <div className="px-1.5 pb-1 text-[9px] font-semibold uppercase tracking-[0.16em] text-ink-500">
                      Switch company
                    </div>
                    <label className="mb-1 flex items-center gap-1.5 rounded-lg border border-ink-700 bg-ink-950/60 px-1.5 py-1">
                      <KeyRound className="h-3 w-3 shrink-0 text-ink-500" />
                      <input
                        type="password"
                        autoComplete="off"
                        value={switchCode}
                        onChange={(event) => setSwitchCode(event.target.value)}
                        placeholder="Company access code"
                        aria-label="Company access code for switching"
                        className="min-w-0 flex-1 bg-transparent text-[10px] text-ink-200 outline-none placeholder:text-ink-500"
                      />
                    </label>
                    {memberships.map((membership) => {
                      const current = membership.company_id === user.company_id;
                      return (
                        <button
                          key={membership.id}
                          type="button"
                          role="menuitem"
                          disabled={current || isBusy || switchingTo !== null}
                          onClick={() => void handleSwitch(membership.company_id)}
                          className="flex w-full items-center gap-2 rounded-lg px-1.5 py-1.5 text-left text-[11px] text-ink-300 hover:bg-ink-800 disabled:opacity-70"
                        >
                          <Building2 className="h-3.5 w-3.5 shrink-0 text-ink-500" />
                          <span className="min-w-0 flex-1 truncate">
                            {current
                              ? user.company_name
                              : membership.company_name || `Workspace #${membership.company_id}`}
                            <span className="ml-1 text-ink-500">· {membership.role}</span>
                          </span>
                          {switchingTo === membership.company_id ? (
                            <Loader2 className="h-3 w-3 animate-spin" />
                          ) : current ? (
                            <Check className="h-3 w-3 text-brand-400" />
                          ) : null}
                        </button>
                      );
                    })}
                    {switchError && (
                      <p role="alert" className="px-1.5 pt-1 text-[10px] text-rose-300">
                        {switchError}
                      </p>
                    )}
                  </div>
                )}

                <div className="p-1.5">
                  <button
                    type="button"
                    role="menuitem"
                    onClick={() => {
                      setUserMenuOpen(false);
                      onNavigate('profile');
                    }}
                    className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-[11px] text-ink-300 hover:bg-ink-800"
                  >
                    <CircleUserRound className="h-3.5 w-3.5 text-ink-500" /> Profile & memory
                  </button>
                  <button
                    type="button"
                    role="menuitem"
                    onClick={onLogout}
                    disabled={isBusy}
                    className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-[11px] text-rose-300 hover:bg-danger/10"
                  >
                    <LogOut className="h-3.5 w-3.5" /> Sign out
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      </header>

      <CommandPalette
        open={paletteOpen}
        items={commandItems}
        onClose={() => setPaletteOpen(false)}
      />
    </>
  );
};
