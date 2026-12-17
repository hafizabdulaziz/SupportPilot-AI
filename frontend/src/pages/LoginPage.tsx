import React, { useState } from 'react';
import { Eye, EyeOff, Headphones, Loader2, Lock, Mail, ShieldCheck } from 'lucide-react';
import { useAuth, useAuthState } from '../auth/AuthContext.tsx';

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

  return (
    <div className="flex min-h-screen w-full items-center justify-center bg-ink-950 px-4 py-10 text-ink-100">
      <div className="w-full max-w-md">
        <div className="mb-8 flex flex-col items-center text-center">
          <div className="mb-4 flex h-14 w-14 items-center justify-center rounded-2xl border border-brand-400/30 bg-brand-500/20 text-brand-300 shadow-inner">
            <Headphones className="h-7 w-7" />
          </div>
          <h1 className="text-2xl font-semibold tracking-tight">SupportPilot</h1>
          <p className="mt-1 text-sm text-ink-400">AI Support Operations Platform</p>
        </div>

        <form
          onSubmit={handleSubmit}
          className="space-y-5 rounded-2xl border border-ink-800 bg-ink-900/70 p-6 shadow-2xl shadow-ink-950/50"
        >
          <div>
            <h2 className="text-lg font-semibold text-ink-100">Sign in to your workspace</h2>
            <p className="mt-1 text-xs text-ink-400">Use your company account to continue.</p>
          </div>

          <div>
            <label htmlFor="auth-email" className="mb-1.5 block text-xs font-medium text-ink-300">
              Email address
            </label>
            <div className="relative">
              <Mail className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-500" />
              <input
                id="auth-email"
                type="email"
                autoComplete="email"
                required
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                aria-invalid={Boolean(error)}
                className="w-full rounded-xl border border-ink-700 bg-ink-950/60 py-2.5 pl-10 pr-3 text-sm text-ink-100 outline-none transition-colors placeholder:text-ink-500 focus:border-brand-400"
                placeholder="you@company.com"
              />
            </div>
          </div>

          <div>
            <label htmlFor="auth-password" className="mb-1.5 block text-xs font-medium text-ink-300">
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
                className="w-full rounded-xl border border-ink-700 bg-ink-950/60 py-2.5 pl-10 pr-11 text-sm text-ink-100 outline-none transition-colors placeholder:text-ink-500 focus:border-brand-400"
                placeholder="Enter your password"
              />
              <button
                type="button"
                onClick={() => setShowPassword((visible) => !visible)}
                className="absolute right-2 top-1/2 -translate-y-1/2 rounded-lg p-1.5 text-ink-400 hover:bg-ink-800 hover:text-ink-200"
                aria-label={showPassword ? 'Hide password' : 'Show password'}
              >
                {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
              </button>
            </div>
          </div>

          {error && (
            <p role="alert" className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
              {error}
            </p>
          )}

          <button
            type="submit"
            disabled={state.isBusy || !email.trim() || !password}
            className="flex w-full items-center justify-center gap-2 rounded-xl bg-brand-500 px-4 py-2.5 text-sm font-medium text-white shadow-lg shadow-brand-500/20 transition-all hover:bg-brand-400 active:scale-[0.99] disabled:cursor-not-allowed disabled:opacity-60"
          >
            {state.isBusy && <Loader2 className="h-4 w-4 animate-spin" />}
            <span>{state.isBusy ? 'Signing in…' : 'Sign in'}</span>
          </button>

          <div className="flex items-center justify-center gap-1.5 border-t border-ink-800 pt-4 text-[11px] text-ink-500">
            <ShieldCheck className="h-3.5 w-3.5 text-emerald-500" />
            <span>Secure company-scoped session</span>
          </div>
        </form>
      </div>
    </div>
  );
}

export default LoginPage;
