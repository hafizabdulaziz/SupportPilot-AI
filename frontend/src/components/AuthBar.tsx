import React, { useState } from 'react';
import { Building2, Loader2, LogOut, ShieldCheck } from 'lucide-react';
import { useAuth, useAuthState } from '../auth/AuthContext.tsx';

/** Minimal authenticated context bar: user, company, role, switcher and logout. */
export function AuthBar() {
  const auth = useAuth();
  const state = useAuthState();
  const [switchError, setSwitchError] = useState<string | null>(null);
  const [isSwitching, setIsSwitching] = useState(false);

  const user = state.user;
  if (!user) return null;

  // Only companies actually returned by /api/auth/me are offered.
  const options = user.memberships.filter((membership) => membership.status === 'active');

  const handleSwitch = async (event: React.ChangeEvent<HTMLSelectElement>) => {
    const companyId = Number(event.target.value);
    if (!Number.isInteger(companyId) || companyId === user.company_id) return;
    setIsSwitching(true);
    setSwitchError(null);
    try {
      await auth.switchCompany(companyId);
    } catch (error: unknown) {
      setSwitchError(error instanceof Error ? error.message : 'Company switch failed.');
    } finally {
      setIsSwitching(false);
    }
  };

  const handleLogout = () => {
    void auth.logout();
  };

  return (
    <header className="flex min-h-14 shrink-0 flex-wrap items-center justify-between gap-x-4 gap-y-2 border-b border-ink-800 bg-ink-900/80 px-4 py-2 backdrop-blur-md lg:px-6">
      <div className="flex min-w-0 items-center gap-3">
        <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-brand-400/30 bg-brand-500/20 text-brand-300">
          <Building2 className="h-4 w-4" />
        </div>
        <div className="min-w-0">
          <div className="truncate text-xs font-semibold text-ink-100">{user.company_name}</div>
          <div className="truncate text-[11px] text-ink-400">
            {user.role} · {user.email}
          </div>
        </div>
      </div>

      <div className="flex items-center gap-2">
        {options.length > 1 && (
          <label className="flex items-center gap-2 text-[11px] text-ink-400">
            <span className="hidden sm:inline">Company</span>
            <select
              value={user.company_id}
              disabled={isSwitching || state.isBusy}
              onChange={handleSwitch}
              aria-label="Switch company"
              className="max-w-44 rounded-lg border border-ink-700 bg-ink-950/70 px-2 py-1.5 text-xs text-ink-100 outline-none focus:border-brand-400 disabled:opacity-60"
            >
              {options.map((membership) => (
                <option key={membership.id} value={membership.company_id}>
                  {membership.company_id === user.company_id
                    ? `${user.company_name} (current)`
                    : `Company #${membership.company_id} · ${membership.role}`}
                </option>
              ))}
            </select>
          </label>
        )}
        {(switchError || state.error) && (
          <span role="alert" className="max-w-48 truncate text-[11px] text-rose-300" title={switchError || state.error || ''}>
            {switchError || state.error}
          </span>
        )}
        {isSwitching && <Loader2 className="h-4 w-4 animate-spin text-brand-300" />}
        <button
          type="button"
          onClick={handleLogout}
          disabled={state.isBusy}
          className="flex items-center gap-1.5 rounded-lg border border-ink-700 bg-ink-800/40 px-2.5 py-1.5 text-xs font-medium text-ink-300 transition-colors hover:border-rose-500/30 hover:text-rose-300 disabled:opacity-60"
        >
          <LogOut className="h-3.5 w-3.5" />
          <span className="hidden sm:inline">Sign out</span>
        </button>
        <span className="hidden items-center gap-1 text-[11px] text-emerald-400 md:flex">
          <ShieldCheck className="h-3.5 w-3.5" />
          Secured
        </span>
      </div>
    </header>
  );
}
