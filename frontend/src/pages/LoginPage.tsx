import React, { useState } from 'react';
import {
  ArrowRight,
  Bot,
  Eye,
  EyeOff,
  Fingerprint,
  Loader2,
  Lock,
  Mail,
  ShieldCheck,
  Sparkles,
  Workflow,
} from 'lucide-react';
import { useAuth, useAuthState } from '../auth/AuthContext.tsx';
import { LogoMark } from '../components/ui/Logo.tsx';
import { AiCoreIllustration } from '../components/ui/AiCoreIllustration.tsx';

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

export function LoginPage() {
  const auth = useAuth();
  const state = useAuthState();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    if (!email.trim() || !password) {
      setError('Enter your email and password.');
      return;
    }
    try {
      await auth.login(email, password);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Sign in failed. Please try again.');
    }
  };

  const busy = state.isBusy;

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
            <h1 className="mt-2 max-w-md text-3xl font-semibold leading-tight tracking-tight text-ink-100 xl:text-4xl">
              Support operations,
              <span className="sp-text-gradient"> orchestrated.</span>
            </h1>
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
            <div className="mb-6 flex items-center justify-center gap-3 lg:hidden">
              <LogoMark size={42} />
              <div>
                <div className="text-sm font-semibold tracking-tight">
                  Support<span className="text-brand-400">Pilot</span>
                </div>
                <div className="text-[9px] font-medium uppercase tracking-[0.16em] text-ink-500">
                  AI Support Operations Platform
                </div>
              </div>
            </div>

            <form
              onSubmit={handleSubmit}
              className="relative overflow-hidden rounded-3xl border border-ink-800 bg-surface/85 p-6 shadow-2xl shadow-black/40 backdrop-blur-xl sm:p-8"
            >
              <div
                className="absolute inset-x-0 top-0 h-px bg-gradient-to-r from-transparent via-brand-400/60 to-transparent"
                aria-hidden="true"
              />

              <div className="mb-6">
                <div className="mb-4 hidden h-10 w-10 items-center justify-center rounded-2xl border border-brand-500/25 bg-brand-500/10 text-brand-300 lg:flex">
                  <Fingerprint className="h-5 w-5" />
                </div>
                <h2 className="text-2xl font-semibold tracking-tight text-ink-100">
                  Welcome back
                </h2>
                <p className="mt-1 text-sm text-ink-400">Sign in to your workspace.</p>
              </div>

              <div className="space-y-4">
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

                <div>
                  <label
                    htmlFor="auth-password"
                    className="mb-1.5 block text-[11px] font-medium uppercase tracking-[0.08em] text-ink-400"
                  >
                    Password
                  </label>
                  <div className="relative">
                    <Lock className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-500" />
                    <input
                      id="auth-password"
                      type={showPassword ? 'text' : 'password'}
                      autoComplete="current-password"
                      required
                      value={password}
                      onChange={(event) => setPassword(event.target.value)}
                      aria-invalid={Boolean(error)}
                      aria-describedby={error ? 'auth-error' : undefined}
                      className="sp-input pl-10 pr-11"
                      placeholder="Enter your password"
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
                  disabled={busy || !email.trim() || !password}
                  className="group flex w-full items-center justify-center gap-2 rounded-xl bg-brand-500 px-4 py-2.5 text-sm font-semibold text-ink-950 shadow-glow transition-all hover:bg-brand-400 active:scale-[0.99] disabled:cursor-not-allowed disabled:opacity-60"
                >
                  {busy ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <ShieldCheck className="h-4 w-4" />
                  )}
                  <span>{busy ? 'Signing in…' : 'Sign in'}</span>
                  {!busy && (
                    <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-0.5" />
                  )}
                </button>
              </div>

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
          </div>
        </section>
      </div>
    </div>
  );
}

export default LoginPage;
