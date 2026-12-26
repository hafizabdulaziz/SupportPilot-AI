import React, { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  Bot,
  CheckCircle2,
  Eye,
  EyeOff,
  Fingerprint,
  KeyRound,
  Loader2,
  Lock,
  Mail,
  ShieldCheck,
  Sparkles,
  UserPlus,
  Workflow,
} from 'lucide-react';
import { useAuth, useAuthState } from '../auth/AuthContext.tsx';
import { createAuthApi, readJson } from '../auth/api.ts';
import type { AuthorizedRequest } from '../services/n8nService.ts';
import type { AccessInvitationPublicOut } from '../types.ts';
import {
  acceptInvitation,
  inspectInvitation,
  InvitationServiceError,
  registerWithInvitation,
} from '../services/invitationService.ts';
import { LogoMark } from '../components/ui/Logo.tsx';
import { AiCoreIllustration } from '../components/ui/AiCoreIllustration.tsx';
import { parseApiDate } from '../utils/format.ts';

const CAPABILITIES = [
  {
    icon: Bot,
    title: 'Multi-agent operations',
    description: 'Route every support request to the right specialist agent.',
  },
  {
    icon: Sparkles,
    title: 'Tenant-scoped knowledge',
    description: 'Ground answers in your company documents, never another tenant’s.',
  },
  {
    icon: Workflow,
    title: 'Approval-gated automation',
    description: 'Keep sensitive workflow actions behind an owner or admin decision.',
  },
];

const TOKEN_RE = /^[A-Za-z0-9_-]{32,128}$/;

export function LoginPage({ onBackToCustomer }: { onBackToCustomer?: () => void } = {}) {
  const auth = useAuth();
  const state = useAuthState();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [companyCode, setCompanyCode] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [inviteToken, setInviteToken] = useState<string | null>(null);
  const [inviteInput, setInviteInput] = useState('');
  const [showInviteInput, setShowInviteInput] = useState(false);
  const [invite, setInvite] = useState<AccessInvitationPublicOut | null>(null);
  const [inviteLoading, setInviteLoading] = useState(false);
  const [inviteError, setInviteError] = useState<string | null>(null);
  const [displayName, setDisplayName] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);

  // Public endpoints use the same API base/CORS setup without a bearer token.
  const publicRequest = useMemo<AuthorizedRequest>(() => {
    const api = createAuthApi();
    return (async <T,>(path: string, init?: RequestInit): Promise<T> => {
      const response = await api.rawRequest(path, null, init);
      return readJson<T>(response);
    }) as AuthorizedRequest;
  }, []);

  // Invitation links carry the token once; remove it from the address bar so
  // it is not kept in browser history longer than necessary.
  useEffect(() => {
    const url = new URL(window.location.href);
    const token = url.searchParams.get('invite');
    if (token && TOKEN_RE.test(token)) {
      setInviteToken(token);
      url.searchParams.delete('invite');
      window.history.replaceState({}, '', `${url.pathname}${url.search}${url.hash}`);
    }
  }, []);

  useEffect(() => {
    if (!inviteToken) {
      setInvite(null);
      setInviteError(null);
      return;
    }
    let cancelled = false;
    setInviteLoading(true);
    setInviteError(null);
    void inspectInvitation(inviteToken, publicRequest)
      .then((result) => {
        if (!cancelled) setInvite(result);
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setInvite(null);
          setInviteError(
            err instanceof InvitationServiceError
              ? err.message
              : 'Invitation is invalid or has expired.',
          );
        }
      })
      .finally(() => {
        if (!cancelled) setInviteLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [inviteToken, publicRequest]);

  const requiresRegistration = Boolean(invite?.requires_registration);

  const handleInviteLookup = (event: React.FormEvent) => {
    event.preventDefault();
    const token = inviteInput.trim();
    if (!TOKEN_RE.test(token)) {
      setInviteError('Enter the invitation code from your invite link.');
      return;
    }
    setInviteError(null);
    setInviteToken(token);
    setInviteInput('');
  };

  const handleSubmit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);

    if (requiresRegistration) {
      if (!displayName.trim()) {
        setError('Enter your display name.');
        return;
      }
      if (password.length < 12) {
        setError('Password must be at least 12 characters.');
        return;
      }
      if (password !== confirmPassword) {
        setError('Passwords do not match.');
        return;
      }
      if (!inviteToken) return;
      setIsSubmitting(true);
      try {
        const registered = await registerWithInvitation(
          { token: inviteToken, displayName, password },
          publicRequest,
        );
        // Registration consumed the invitation; sign in to establish the
        // normal secure session and refresh the authenticated profile.
        await auth.login(registered.email, password, companyCode);
        await auth.refreshProfile();
      } catch (err: unknown) {
        setError(err instanceof Error ? err.message : 'Could not create your account.');
      } finally {
        setIsSubmitting(false);
      }
      return;
    }

    const trimmedEmail = email.trim();
    if (!trimmedEmail) {
      setError('Enter your email address.');
      return;
    }
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(trimmedEmail)) {
      setError('Enter a valid email address.');
      return;
    }
    if (!password.trim()) {
      setError('Enter your password.');
      return;
    }
    setIsSubmitting(true);
    try {
      await auth.login(email, password, companyCode);
      if (inviteToken && invite) {
        // Best effort after authentication: accept the invitation and move
        // into the inviting company. A failure leaves the existing workspace
        // intact rather than corrupting the session.
        try {
          const accepted = await acceptInvitation(inviteToken, (path, init) =>
            auth.request(path, init),
          );
          await auth.switchCompany(accepted.company_id, companyCode);
        } catch {
          // The user remains signed in to their previous company.
        }
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Sign in failed. Please try again.');
    } finally {
      setIsSubmitting(false);
    }
  };

  const busy = state.isBusy || isSubmitting;

  return (
    <div className="relative flex min-h-screen w-full overflow-hidden bg-ink-950 text-ink-100">
      {/* Ambient background */}
      <div className="pointer-events-none absolute inset-0 sp-bg-ambient" aria-hidden="true" />
      <div
        className="pointer-events-none absolute inset-0 bg-grid-fade bg-grid opacity-40 [mask-image:radial-gradient(ellipse_at_center,black,transparent_75%)]"
        aria-hidden="true"
      />
      <div
        className="pointer-events-none absolute -left-40 top-1/3 h-96 w-96 rounded-full bg-brand-500/10 blur-3xl"
        aria-hidden="true"
      />
      <div
        className="pointer-events-none absolute -right-32 -top-24 h-96 w-96 rounded-full bg-violet-500/10 blur-3xl"
        aria-hidden="true"
      />

      <div className="relative z-10 mx-auto grid w-full max-w-7xl flex-1 items-stretch gap-0 px-4 py-6 sm:px-6 lg:grid-cols-[1.05fr_0.95fr] lg:gap-10 lg:px-10 lg:py-10">
        {/* Brand / story panel */}
        <section className="hidden min-w-0 flex-col justify-between rounded-3xl border border-ink-800/80 bg-surface/40 p-8 backdrop-blur-sm lg:flex xl:p-10">
          <div className="flex items-center gap-3">
            <LogoMark size={44} />
            <div>
              <div className="text-base font-semibold tracking-tight">
                Support<span className="text-brand-400">Pilot</span>
              </div>
              <div className="text-[10px] font-medium uppercase tracking-[0.18em] text-ink-500">
                AI Support Operations Platform
              </div>
            </div>
          </div>

          <div className="my-8">
            <div className="relative mx-auto max-w-sm">
              <AiCoreIllustration className="animate-fade-in" />
            </div>
            <p className="mt-2 max-w-md text-3xl font-semibold leading-tight tracking-tight text-ink-100 xl:text-4xl">
              Support operations,
              <span className="sp-text-gradient"> orchestrated.</span>
            </p>
            <p className="mt-3 max-w-md text-sm leading-relaxed text-ink-400">
              One workspace for agents, workflows, knowledge and the humans who keep them
              accountable.
            </p>
          </div>

          <ul className="space-y-3">
            {CAPABILITIES.map((capability) => {
              const Icon = capability.icon;
              return (
                <li key={capability.title} className="flex items-start gap-3">
                  <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl border border-brand-500/20 bg-brand-500/10 text-brand-300">
                    <Icon className="h-4 w-4" />
                  </span>
                  <span className="min-w-0">
                    <span className="block text-xs font-medium text-ink-200">
                      {capability.title}
                    </span>
                    <span className="block text-[11px] leading-relaxed text-ink-500">
                      {capability.description}
                    </span>
                  </span>
                </li>
              );
            })}
          </ul>
        </section>

        {/* Authentication panel */}
        <section className="flex min-w-0 items-center justify-center">
          <div className="w-full max-w-md animate-fade-in">
            <div className="mb-6 flex min-w-0 items-center justify-center gap-3 lg:hidden">
              <LogoMark size={42} className="shrink-0" />
              <div className="min-w-0">
                <div className="truncate text-sm font-semibold tracking-tight">
                  Support<span className="text-brand-400">Pilot</span>
                </div>
                <div className="truncate text-[9px] font-medium uppercase tracking-[0.16em] text-ink-500">
                  AI Support Operations Platform
                </div>
              </div>
            </div>

            <form
              onSubmit={(event) => void handleSubmit(event)}
              className="relative overflow-hidden rounded-3xl border border-ink-800 bg-surface/85 p-6 shadow-2xl shadow-black/40 backdrop-blur-xl sm:p-8"
            >
              <div
                className="absolute inset-x-0 top-0 h-px bg-gradient-to-r from-transparent via-brand-400/60 to-transparent"
                aria-hidden="true"
              />

              <div className="mb-5">
                <div className="mb-4 hidden h-10 w-10 items-center justify-center rounded-2xl border border-brand-500/25 bg-brand-500/10 text-brand-300 lg:flex">
                  <Fingerprint className="h-5 w-5" />
                </div>
                <h1 className="text-2xl font-semibold tracking-tight text-ink-100">
                  Welcome back
                </h1>
                <p className="mt-1 text-sm text-ink-400">Sign in to your workspace.</p>
              </div>

              {inviteToken && (
                <div className="mb-4 rounded-2xl border border-brand-500/20 bg-brand-500/5 p-3">
                  {inviteLoading ? (
                    <div className="flex items-center gap-2 text-[11px] text-ink-400">
                      <Loader2 className="h-3.5 w-3.5 animate-spin text-brand-400" />
                      Checking invitation…
                    </div>
                  ) : invite ? (
                    <>
                      <div className="flex items-start gap-2">
                        <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-brand-400" />
                        <div className="min-w-0">
                          <div className="text-[11px] font-medium text-ink-200">
                            Invitation to {invite.company_name}
                          </div>
                          <div className="mt-0.5 text-[10px] text-ink-500">
                            {invite.email_hint} · role {invite.role}
                            {invite.expires_at
                              ? ` · expires ${parseApiDate(invite.expires_at)?.toLocaleDateString() ?? 'n/a'}`
                              : ''}
                          </div>
                          <div className="mt-1 text-[10px] leading-relaxed text-ink-400">
                            {invite.requires_registration
                              ? 'Create your account to join this workspace.'
                              : 'Sign in with the invited email address; the invitation is accepted after authentication.'}
                          </div>
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={() => {
                          setInviteToken(null);
                          setInvite(null);
                          setError(null);
                        }}
                        className="mt-2 text-[10px] font-medium text-brand-300 hover:text-brand-200"
                      >
                        Use a different invitation
                      </button>
                    </>
                  ) : (
                    <div className="flex items-start gap-2">
                      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-300" />
                      <div className="min-w-0 flex-1">
                        <p className="text-[11px] text-rose-200">
                          {inviteError ?? 'Invitation is invalid or has expired.'}
                        </p>
                        <button
                          type="button"
                          onClick={() => {
                            setInviteToken(null);
                            setInvite(null);
                          }}
                          className="mt-1 text-[10px] font-medium text-ink-400 underline underline-offset-2"
                        >
                          Clear invitation
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              )}

              <div className="space-y-4">
                {requiresRegistration ? (
                  <div>
                    <label
                      htmlFor="auth-name"
                      className="mb-1.5 block text-[11px] font-medium uppercase tracking-[0.08em] text-ink-400"
                    >
                      Display name
                    </label>
                    <input
                      id="auth-name"
                      value={displayName}
                      onChange={(event) => setDisplayName(event.target.value)}
                      autoComplete="name"
                      required
                      maxLength={120}
                      className="sp-input"
                      placeholder="e.g. Abdul Aziz"
                    />
                  </div>
                ) : (
                  <div>
                    <label
                      htmlFor="auth-email"
                      className="mb-1.5 block text-[11px] font-medium uppercase tracking-[0.08em] text-ink-400"
                    >
                      Email address
                    </label>
                    <div className="relative">
                      <Mail className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-500" />
                      <input
                        id="auth-email"
                        type="email"
                        autoComplete="email"
                        autoFocus
                        required
                        value={email}
                        onChange={(event) => setEmail(event.target.value)}
                        aria-invalid={Boolean(error)}
                        aria-describedby={error ? 'auth-error' : undefined}
                        className="sp-input pl-10"
                        placeholder="you@company.com"
                      />
                    </div>
                  </div>
                )}

                <div>
                  <label
                    htmlFor="auth-password"
                    className="mb-1.5 block text-[11px] font-medium uppercase tracking-[0.08em] text-ink-400"
                  >
                    {requiresRegistration ? 'Create password' : 'Password'}
                  </label>
                  <div className="relative">
                    <Lock className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-500" />
                    <input
                      id="auth-password"
                      type={showPassword ? 'text' : 'password'}
                      autoComplete={requiresRegistration ? 'new-password' : 'current-password'}
                      required
                      value={password}
                      onChange={(event) => setPassword(event.target.value)}
                      aria-invalid={Boolean(error)}
                      aria-describedby={error ? 'auth-error' : undefined}
                      className="sp-input pl-10 pr-11"
                      placeholder={
                        requiresRegistration ? 'At least 12 characters' : 'Enter your password'
                      }
                    />
                    <button
                      type="button"
                      onClick={() => setShowPassword((visible) => !visible)}
                      className="absolute right-2 top-1/2 -translate-y-1/2 rounded-lg p-1.5 text-ink-500 transition-colors hover:bg-ink-800 hover:text-ink-200"
                      aria-label={showPassword ? 'Hide password' : 'Show password'}
                    >
                      {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                    </button>
                  </div>
                </div>

                <div>
                  <label
                    htmlFor="auth-company-code"
                    className="mb-1.5 block text-[11px] font-medium uppercase tracking-[0.08em] text-ink-400"
                  >
                    Company access code
                  </label>
                  <div className="relative">
                    <KeyRound className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-500" />
                    <input
                      id="auth-company-code"
                      type="password"
                      autoComplete="off"
                      value={companyCode}
                      onChange={(event) => setCompanyCode(event.target.value)}
                      aria-describedby="auth-company-code-help"
                      className="sp-input pl-10"
                      placeholder="Your company's access code"
                    />
                  </div>
                  <p
                    id="auth-company-code-help"
                    className="mt-1 text-[10px] leading-relaxed text-ink-500"
                  >
                    Enter the access code for the company you belong to. Required when your
                    company has configured an access code.
                  </p>
                </div>

                {requiresRegistration && (
                  <div>
                    <label
                      htmlFor="auth-confirm"
                      className="mb-1.5 block text-[11px] font-medium uppercase tracking-[0.08em] text-ink-400"
                    >
                      Confirm password
                    </label>
                    <input
                      id="auth-confirm"
                      type={showPassword ? 'text' : 'password'}
                      autoComplete="new-password"
                      required
                      value={confirmPassword}
                      onChange={(event) => setConfirmPassword(event.target.value)}
                      className="sp-input"
                      placeholder="Repeat your password"
                    />
                  </div>
                )}

                {error && (
                  <p
                    id="auth-error"
                    role="alert"
                    className="rounded-xl border border-danger/30 bg-danger/10 px-3 py-2 text-xs leading-relaxed text-rose-200"
                  >
                    {error}
                  </p>
                )}

                <button
                  type="submit"
                  disabled={
                    busy ||
                    (requiresRegistration
                      ? !displayName.trim() || !password || !confirmPassword
                      : !email.trim() || !password.trim())
                  }
                  className="group flex w-full items-center justify-center gap-2 rounded-xl bg-brand-500 px-4 py-2.5 text-sm font-semibold text-onbrand shadow-glow transition-all hover:bg-brand-400 active:scale-[0.99] disabled:cursor-not-allowed disabled:opacity-60"
                >
                  {busy ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : requiresRegistration ? (
                    <UserPlus className="h-4 w-4" />
                  ) : (
                    <ShieldCheck className="h-4 w-4" />
                  )}
                  <span>
                    {busy
                      ? 'Please wait…'
                      : requiresRegistration
                        ? 'Create account & sign in'
                        : invite
                          ? 'Sign in & accept invitation'
                          : 'Sign in'}
                  </span>
                  {!busy && (
                    <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-0.5" />
                  )}
                </button>
              </div>

              {!inviteToken && (
                <div className="mt-4">
                  {showInviteInput ? (
                    <div className="flex items-center gap-1.5">
                      <input
                        value={inviteInput}
                        onChange={(event) => setInviteInput(event.target.value)}
                        placeholder="Paste invitation code"
                        aria-label="Invitation code"
                        className="sp-input py-2 text-[11px]"
                      />
                      <button
                        type="button"
                        onClick={(event) => handleInviteLookup(event)}
                        className="sp-btn-secondary shrink-0 px-2.5 py-2 text-[11px]"
                      >
                        Check
                      </button>
                    </div>
                  ) : (
                    <button
                      type="button"
                      onClick={() => setShowInviteInput(true)}
                      className="text-[11px] font-medium text-brand-300 hover:text-brand-200"
                    >
                      Have an invitation code?
                    </button>
                  )}
                  {inviteError && !inviteToken && (
                    <p role="alert" className="mt-1 text-[10px] text-rose-300">
                      {inviteError}
                    </p>
                  )}
                </div>
              )}

              <div className="mt-6 border-t border-ink-800 pt-4">
                <div className="flex items-start gap-2 text-[11px] leading-relaxed text-ink-500">
                  <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-brand-400" />
                  <span>
                    Secure company-scoped session. Access is managed by your company
                    administrator through team invitations.
                  </span>
                </div>
              </div>
            </form>

            <p className="mt-5 text-center text-[10px] text-ink-500">
              SupportPilot · AI Support Operations Platform
            </p>
            {onBackToCustomer && (
              <p className="mt-2 text-center">
                <button
                  type="button"
                  onClick={onBackToCustomer}
                  className="text-[10px] font-medium text-brand-300 underline-offset-2 hover:underline"
                >
                  Back to the customer portal
                </button>
              </p>
            )}
          </div>
        </section>
      </div>
    </div>
  );
}

export default LoginPage;
