import React, { useEffect, useReducer, useState } from 'react';
import {
  AlertTriangle,
  Building2,
  CheckCircle2,
  KeyRound,
  Loader2,
  RefreshCw,
  Save,
  ShieldCheck,
} from 'lucide-react';
import type { CompanyProfile } from '../types';
import type { AuthorizedRequest } from '../services/n8nService';
import {
  CompanyServiceError,
  getCompanyProfile,
  updateCompanyAccessCode,
  updateCompanyProfile,
} from '../services/companyService';
import {
  asyncReducer,
  initialAsyncState,
} from '../services/asyncState';
import { formatDateTime } from '../utils/format';
import { StatusPill } from './StatusPill';

interface CompanySettingsViewProps {
  request: AuthorizedRequest;
  canManage: boolean;
}

const inputClass =
  'w-full rounded-lg border border-ink-700 bg-ink-950/70 px-3 py-2 text-xs text-ink-100 outline-none placeholder:text-ink-500 focus:border-brand-400 disabled:opacity-60';

function errorText(error: unknown, fallback: string): string {
  if (error instanceof CompanyServiceError) return error.message;
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

export const CompanySettingsView: React.FC<CompanySettingsViewProps> = ({
  request,
  canManage,
}) => {
  const [profileState, dispatchProfile] = useReducer(
    asyncReducer<CompanyProfile>,
    initialAsyncState<CompanyProfile>(),
  );
  const [name, setName] = useState('');
  const [slug, setSlug] = useState('');
  const [saving, setSaving] = useState(false);
  const [accessCode, setAccessCode] = useState('');
  const [rotatingCode, setRotatingCode] = useState(false);
  const [feedback, setFeedback] = useState<{ tone: 'success' | 'error'; text: string } | null>(
    null,
  );

  const applyProfile = (profile: CompanyProfile) => {
    dispatchProfile({ type: 'success', data: profile });
    setName(profile.name);
    setSlug(profile.slug);
  };

  const load = async () => {
    dispatchProfile({ type: 'loading' });
    try {
      applyProfile(await getCompanyProfile(request));
    } catch (error: unknown) {
      dispatchProfile({
        type: 'error',
        error: errorText(error, 'Could not load company profile.'),
      });
    }
  };

  useEffect(() => {
    void load();
    // Session-scoped request; component is keyed by company.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleSave = async (event: React.FormEvent) => {
    event.preventDefault();
    setSaving(true);
    setFeedback(null);
    try {
      const updated = await updateCompanyProfile({ name, slug }, request);
      applyProfile(updated);
      setFeedback({ tone: 'success', text: 'Company settings saved.' });
    } catch (error: unknown) {
      setFeedback({ tone: 'error', text: errorText(error, 'Could not save company settings.') });
    } finally {
      setSaving(false);
    }
  };

  const handleRotateAccessCode = async (event: React.FormEvent) => {
    event.preventDefault();
    setRotatingCode(true);
    setFeedback(null);
    try {
      await updateCompanyAccessCode(accessCode, request);
      setAccessCode('');
      setFeedback({
        tone: 'success',
        text: 'Company access code updated. Employees must use the new code at their next sign-in.',
      });
      applyProfile(await getCompanyProfile(request));
    } catch (error: unknown) {
      setFeedback({
        tone: 'error',
        text: errorText(error, 'Could not update the company access code.'),
      });
    } finally {
      setRotatingCode(false);
    }
  };

  const profile = profileState.data;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h1 className="text-base font-semibold text-ink-100">Company Settings</h1>
          <p className="mt-0.5 text-[11px] text-ink-400">
            Organization profile for the company in your verified session. Company id is never
            accepted from the browser.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          disabled={profileState.status === 'loading'}
          className="inline-flex items-center gap-1.5 rounded-lg border border-ink-700 bg-ink-900 px-2.5 py-1.5 text-[11px] font-medium text-ink-300 hover:border-ink-600 hover:text-ink-100 disabled:opacity-50"
        >
          {profileState.status === 'loading' ? (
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

      {profileState.status === 'error' ? (
        <div
          role="alert"
          className="flex items-center gap-2 rounded-xl border border-rose-500/25 bg-rose-500/10 px-3 py-2 text-xs text-rose-200"
        >
          <AlertTriangle className="h-3.5 w-3.5" />
          <span>{profileState.error}</span>
          <button
            type="button"
            onClick={() => void load()}
            className="ml-auto underline underline-offset-2"
          >
            Retry
          </button>
        </div>
      ) : profileState.status === 'loading' && !profile ? (
        <div className="flex items-center gap-2 rounded-xl border border-ink-800 bg-ink-900/40 px-3 py-6 text-xs text-ink-400">
          <Loader2 className="h-4 w-4 animate-spin" /> Loading company…
        </div>
      ) : profile ? (
        <div className="grid gap-3 lg:grid-cols-[1.2fr_1fr]">
          <form
            onSubmit={(event) => void handleSave(event)}
            className="rounded-xl border border-ink-800 bg-ink-900/50 p-4"
          >
            <h2 className="flex items-center gap-1.5 text-xs font-semibold text-ink-200">
              <Building2 className="h-3.5 w-3.5 text-brand-300" /> Company profile
            </h2>
            <div className="mt-3 space-y-2.5">
              <label className="block space-y-1">
                <span className="text-[11px] text-ink-400">Company name *</span>
                <input
                  type="text"
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                  disabled={!canManage}
                  maxLength={120}
                  required
                  className={inputClass}
                />
              </label>
              <label className="block space-y-1">
                <span className="text-[11px] text-ink-400">Company slug *</span>
                <input
                  type="text"
                  value={slug}
                  onChange={(event) => setSlug(event.target.value)}
                  disabled={!canManage}
                  maxLength={60}
                  required
                  pattern="[a-z0-9][a-z0-9-]*"
                  className={inputClass}
                />
                <span className="block text-[10px] text-ink-500">
                  Lowercase letters, digits and dashes. Must be unique across companies.
                </span>
              </label>
            </div>
            {canManage ? (
              <button
                type="submit"
                disabled={saving}
                className="mt-3 inline-flex items-center gap-1.5 rounded-lg border border-brand-400/40 bg-brand-500/20 px-3 py-2 text-[11px] font-medium text-brand-100 hover:bg-brand-500/30 disabled:opacity-50"
              >
                {saving ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Save className="h-3.5 w-3.5" />
                )}
                Save settings
              </button>
            ) : (
              <p className="mt-3 flex items-center gap-1.5 text-[10px] text-ink-500">
                <ShieldCheck className="h-3 w-3" /> Only owners and admins can edit company
                settings.
              </p>
            )}
          </form>

          <div className="space-y-2">
            <section className="rounded-xl border border-ink-800 bg-ink-900/50 p-4">
              <h2 className="text-xs font-semibold text-ink-200">Organization details</h2>
              <dl className="mt-2 space-y-1.5 text-[11px]">
                <div className="flex justify-between gap-2">
                  <dt className="text-ink-400">Company id</dt>
                  <dd className="font-mono text-ink-300">#{profile.id}</dd>
                </div>
                <div className="flex items-center justify-between gap-2">
                  <dt className="text-ink-400">Status</dt>
                  <dd>
                    <StatusPill status={profile.status} />
                  </dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-ink-400">Created</dt>
                  <dd className="text-ink-300">{formatDateTime(profile.created_at)}</dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-ink-400">Updated</dt>
                  <dd className="text-ink-300">{formatDateTime(profile.updated_at)}</dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-ink-400">Members</dt>
                  <dd className="text-ink-300">{profile.member_count}</dd>
                </div>
              </dl>
            </section>
            <section className="rounded-xl border border-ink-800 bg-ink-900/50 p-4">
              <h2 className="text-xs font-semibold text-ink-200">Your membership</h2>
              <dl className="mt-2 space-y-1.5 text-[11px]">
                <div className="flex justify-between gap-2">
                  <dt className="text-ink-400">Role</dt>
                  <dd className="text-ink-300">{profile.my_role}</dd>
                </div>
                <div className="flex items-center justify-between gap-2">
                  <dt className="text-ink-400">Status</dt>
                  <dd>
                    <StatusPill status={profile.my_membership_status} />
                  </dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-ink-400">Membership id</dt>
                  <dd className="font-mono text-ink-300">#{profile.my_membership_id}</dd>
                </div>
              </dl>
            </section>

            <section className="rounded-xl border border-ink-800 bg-ink-900/50 p-4">
              <h2 className="flex items-center gap-1.5 text-xs font-semibold text-ink-200">
                <KeyRound className="h-3.5 w-3.5 text-brand-300" /> Employee access code
              </h2>
              <p className="mt-1 text-[10px] leading-relaxed text-ink-500">
                {profile.access_code_configured
                  ? 'A company access code is configured. It is stored only as a hash and can never be displayed.'
                  : 'No company access code is configured yet. Employees sign in without one until you set it.'}
              </p>
              {profile.my_role === 'owner' ? (
                <form onSubmit={(event) => void handleRotateAccessCode(event)} className="mt-2 space-y-2">
                  <label className="block space-y-1">
                    <span className="text-[11px] text-ink-400">New access code</span>
                    <input
                      type="password"
                      autoComplete="off"
                      minLength={12}
                      maxLength={128}
                      value={accessCode}
                      onChange={(event) => setAccessCode(event.target.value)}
                      className={inputClass}
                      placeholder="At least 12 characters"
                      required
                    />
                  </label>
                  <button
                    type="submit"
                    disabled={rotatingCode || accessCode.trim().length < 12}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-brand-400/40 bg-brand-500/20 px-3 py-2 text-[11px] font-medium text-brand-100 hover:bg-brand-500/30 disabled:opacity-50"
                  >
                    {rotatingCode ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <KeyRound className="h-3.5 w-3.5" />
                    )}
                    Update access code
                  </button>
                  <p className="text-[10px] text-ink-500">
                    The code is never returned by the API. Share it with employees through a secure
                    channel.
                  </p>
                </form>
              ) : (
                <p className="mt-2 flex items-center gap-1.5 text-[10px] text-ink-500">
                  <ShieldCheck className="h-3 w-3" /> Only an owner can rotate this code.
                </p>
              )}
            </section>
          </div>
        </div>
      ) : null}
    </div>
  );
};
