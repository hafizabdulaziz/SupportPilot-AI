import React, { useEffect, useRef, useState } from 'react';
import {
  ArrowRight,
  Building2,
  Compass,
  Eye,
  EyeOff,
  Loader2,
  Mail,
  ShieldCheck,
  UserPlus,
} from 'lucide-react';
import { useCustomerAuth, useCustomerAuthState } from './CustomerAuthContext.tsx';
import { CustomerAuthError } from './session.ts';
import { LogoMark } from '../components/ui/Logo.tsx';

type Mode = 'login' | 'register' | 'verify';
type PendingAction = 'login' | 'register' | 'verify' | 'resend';

const DEMO_NOTE =
  'The five companies inside are fictional demonstration businesses with fictional prices.';

export function CustomerEntry({ onStaffLogin }: { onStaffLogin: () => void }) {
  const session = useCustomerAuth();
  const state = useCustomerAuthState();
  const [mode, setMode] = useState<Mode>('login');
  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [code, setCode] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [pendingAction, setPendingAction] = useState<PendingAction | null>(null);
  const [resendAvailableAt, setResendAvailableAt] = useState<number | null>(null);
  const [clockNow, setClockNow] = useState(() => Date.now());
  const actionRef = useRef(false);

  const busy = state.isBusy || pendingAction !== null;
  const error = localError ?? state.error;
  const cooldownSeconds =
    resendAvailableAt === null
      ? 0
      : Math.max(0, Math.ceil((resendAvailableAt - clockNow) / 1000));

  useEffect(() => {
    if (resendAvailableAt === null || cooldownSeconds <= 0) return;
    const timer = setInterval(() => setClockNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [resendAvailableAt, cooldownSeconds]);

  const beginAction = (kind: PendingAction): boolean => {
    if (actionRef.current || busy) return false;
    actionRef.current = true;
    setPendingAction(kind);
    setLocalError(null);
    setNotice(null);
    session.clearError();
    return true;
  };

  const finishAction = () => {
    actionRef.current = false;
    setPendingAction(null);
  };

  const startCooldown = (seconds?: number | null) => {
    const value = typeof seconds === 'number' && Number.isFinite(seconds) ? seconds : 60;
    if (value <= 0) {
      setResendAvailableAt(null);
      return;
    }
    const now = Date.now();
    setClockNow(now);
    setResendAvailableAt(now + value * 1000);
  };

  const clearMessages = () => {
    setLocalError(null);
    setNotice(null);
    session.clearError();
  };

  const switchMode = (next: Mode) => {
    setMode(next);
    clearMessages();
    if (next !== 'verify') setCode('');
    if (next !== 'register') setConfirm('');
  };

  const updateEmail = (value: string) => {
    setEmail(value);
    setResendAvailableAt(null);
  };

  const submitLogin = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!beginAction('login')) return;
    try {
      await session.login(email, password);
    } catch (error: unknown) {
      if (error instanceof CustomerAuthError && error.code === 'verification_required') {
        session.clearError();
        setCode('');
        setPassword('');
        if (typeof error.retryAfterSeconds === 'number' && error.retryAfterSeconds > 0) {
          startCooldown(error.retryAfterSeconds);
        }
        setNotice(
          'This email is awaiting verification. Enter the code sent to your email or request a new one.',
        );
        setMode('verify');
        return;
      }
      setLocalError(
        error instanceof Error ? error.message : 'Sign in failed. Please try again.',
      );
    } finally {
      finishAction();
    }
  };

  const submitRegister = async (event: React.FormEvent) => {
    event.preventDefault();
    if (actionRef.current || busy) return;
    if (password !== confirm) {
      setLocalError('Passwords do not match.');
      return;
    }
    if (!beginAction('register')) return;
    try {
      const result = await session.register(fullName, email, password);
      setCode('');
      setPassword('');
      setConfirm('');
      setNotice(`Verification code sent to ${email.trim().toLowerCase()}.`);
      startCooldown(result.resend_cooldown_seconds);
      setMode('verify');
    } catch (error: unknown) {
      if (error instanceof CustomerAuthError && error.code === 'verification_pending') {
        session.clearError();
        setCode('');
        setPassword('');
        setConfirm('');
        if (typeof error.retryAfterSeconds === 'number' && error.retryAfterSeconds > 0) {
          startCooldown(error.retryAfterSeconds);
        }
        setNotice(
          'This email is awaiting verification. Enter the code sent to it or request a new one.',
        );
        setMode('verify');
        return;
      }
      if (error instanceof CustomerAuthError && error.code === 'account_exists') {
        session.clearError();
        setPassword('');
        setConfirm('');
        setNotice('An account with this email already exists. Sign in instead.');
        setMode('login');
        return;
      }
      setLocalError(
        error instanceof Error ? error.message : 'Registration failed. Please try again.',
      );
    } finally {
      finishAction();
    }
  };

  const submitVerify = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!beginAction('verify')) return;
    try {
      await session.verifyEmail(email, code);
    } catch (error: unknown) {
      if (error instanceof CustomerAuthError && error.code === 'account_exists') {
        session.clearError();
        setCode('');
        setNotice('This email is already verified. Sign in instead.');
        setMode('login');
        return;
      }
      if (
        error instanceof CustomerAuthError &&
        (error.code === 'otp_expired' ||
          error.code === 'otp_attempts_exceeded' ||
          error.code === 'otp_invalid')
      ) {
        setCode('');
      }
      setLocalError(
        error instanceof Error ? error.message : 'Verification failed. Please try again.',
      );
    } finally {
      finishAction();
    }
  };

  const resend = async () => {
    if (!beginAction('resend')) return;
    try {
      const result = await session.resendCode(email);
      setNotice(result.message);
      startCooldown(result.resend_cooldown_seconds);
    } catch (error: unknown) {
      if (error instanceof CustomerAuthError) {
        if (
          error.code === 'resend_cooldown' ||
          error.code === 'resend_limit' ||
          error.retryAfterSeconds !== undefined
        ) {
          startCooldown(error.retryAfterSeconds ?? 60);
        }
      }
      setLocalError(
        error instanceof Error ? error.message : 'Could not resend the code.',
      );
    } finally {
      finishAction();
    }
  };

  const inputClass =
    'w-full rounded-xl border border-ink-700 bg-ink-950/70 py-2.5 pl-10 pr-3 text-sm text-ink-100 placeholder-ink-500 outline-none transition-colors focus:border-brand-400/60 focus:ring-2 focus:ring-brand-500/20';

  return (
    <div className="relative flex min-h-screen w-full items-center justify-center overflow-hidden bg-ink-950 px-4 py-8 text-ink-100">
      <div className="pointer-events-none absolute inset-0 sp-bg-ambient" aria-hidden="true" />
      <div className="pointer-events-none absolute inset-0 bg-grid-fade bg-grid opacity-30 [mask-image:radial-gradient(ellipse_at_center,black,transparent_75%)]" aria-hidden="true" />

      <div className="relative w-full max-w-md">
        <div className="mb-6 flex items-center justify-center gap-3">
          <LogoMark className="h-10 w-10" />
          <div>
            <div className="text-base font-semibold tracking-tight">
              Support<span className="text-brand-400">Pilot</span>
            </div>
            <div className="text-[10px] uppercase tracking-[0.18em] text-ink-500">
              AI Support Operations Platform
            </div>
          </div>
        </div>

        <div className="relative overflow-hidden rounded-3xl border border-ink-800 bg-surface/85 p-6 shadow-2xl shadow-black/40 backdrop-blur-xl sm:p-8">
          <div className="absolute inset-x-0 top-0 h-px bg-gradient-to-r from-transparent via-brand-400/60 to-transparent" aria-hidden="true" />

          {mode !== 'verify' && (
            <div className="mb-5 flex rounded-xl border border-ink-800 bg-ink-950/60 p-1">
              {(['login', 'register'] as const).map((value) => (
                <button
                  key={value}
                  type="button"
                  onClick={() => switchMode(value)}
                  aria-pressed={mode === value}
                  className={`flex-1 rounded-lg px-3 py-1.5 text-xs font-medium transition-colors ${
                    mode === value
                      ? 'bg-brand-500/15 text-brand-200'
                      : 'text-ink-400 hover:text-ink-100'
                  }`}
                >
                  {value === 'login' ? 'Login' : 'Create Account'}
                </button>
              ))}
            </div>
          )}

          {mode === 'login' && (
            <form onSubmit={submitLogin} className="space-y-3">
              <div>
                <h1 className="text-lg font-semibold">Sign in to your account</h1>
                <p className="mt-0.5 text-xs text-ink-400">
                  Sign in to discover companies and reach their support assistants.
                </p>
              </div>
              <label className="block text-[10px] font-medium uppercase tracking-wider text-ink-400">
                Email address
                <span className="relative mt-1 block">
                  <Mail className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-500" />
                  <input
                    type="email"
                    required
                    autoComplete="email"
                    value={email}
                    onChange={(event) => updateEmail(event.target.value)}
                    placeholder="you@example.com"
                    className={inputClass}
                  />
                </span>
              </label>
              <label className="block text-[10px] font-medium uppercase tracking-wider text-ink-400">
                Password
                <span className="relative mt-1 block">
                  <input
                    type={showPassword ? 'text' : 'password'}
                    required
                    autoComplete="current-password"
                    value={password}
                    onChange={(event) => setPassword(event.target.value)}
                    placeholder="Your password"
                    className={`${inputClass} pr-10`}
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((value) => !value)}
                    aria-label={showPassword ? 'Hide password' : 'Show password'}
                    className="absolute right-3 top-1/2 -translate-y-1/2 text-ink-500 hover:text-ink-200"
                  >
                    {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                  </button>
                </span>
              </label>
              <button type="submit" disabled={busy} className="sp-btn-primary w-full disabled:cursor-not-allowed disabled:opacity-60">
                {pendingAction === 'login' ? <Loader2 className="h-4 w-4 animate-spin" /> : <ArrowRight className="h-4 w-4" />}
                {pendingAction === 'login' ? 'Signing in...' : 'Sign in'}
              </button>
            </form>
          )}

          {mode === 'register' && (
            <form onSubmit={submitRegister} className="space-y-3">
              <div>
                <h1 className="text-lg font-semibold">Create your account</h1>
                <p className="mt-0.5 text-xs text-ink-400">
                  We email a one-time code before the account is activated.
                </p>
              </div>
              <label className="block text-[10px] font-medium uppercase tracking-wider text-ink-400">
                Full name
                <input
                  type="text"
                  required
                  minLength={2}
                  maxLength={120}
                  autoComplete="name"
                  value={fullName}
                  onChange={(event) => setFullName(event.target.value)}
                  placeholder="Your full name"
                  className={`${inputClass} mt-1 pl-3`}
                />
              </label>
              <label className="block text-[10px] font-medium uppercase tracking-wider text-ink-400">
                Email address
                <span className="relative mt-1 block">
                  <Mail className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-500" />
                  <input
                    type="email"
                    required
                    autoComplete="email"
                    value={email}
                    onChange={(event) => updateEmail(event.target.value)}
                    placeholder="you@example.com"
                    className={inputClass}
                  />
                </span>
              </label>
              <label className="block text-[10px] font-medium uppercase tracking-wider text-ink-400">
                Password
                <input
                  type={showPassword ? 'text' : 'password'}
                  required
                  minLength={8}
                  autoComplete="new-password"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  placeholder="At least 8 characters"
                  className={`${inputClass} mt-1 pl-3`}
                />
              </label>
              <label className="block text-[10px] font-medium uppercase tracking-wider text-ink-400">
                Confirm password
                <input
                  type={showPassword ? 'text' : 'password'}
                  required
                  autoComplete="new-password"
                  value={confirm}
                  onChange={(event) => setConfirm(event.target.value)}
                  placeholder="Repeat the password"
                  className={`${inputClass} mt-1 pl-3`}
                />
              </label>
              <button type="submit" disabled={busy} className="sp-btn-primary w-full disabled:cursor-not-allowed disabled:opacity-60">
                {pendingAction === 'register' ? <Loader2 className="h-4 w-4 animate-spin" /> : <UserPlus className="h-4 w-4" />}
                {pendingAction === 'register' ? 'Creating account...' : 'Create account'}
              </button>
            </form>
          )}

          {mode === 'verify' && (
            <form onSubmit={submitVerify} className="space-y-3">
              <div>
                <h1 className="text-lg font-semibold">Verify your email</h1>
                <p className="mt-0.5 text-xs text-ink-400">
                  Enter the six-digit code sent to{' '}
                  <span className="text-ink-200">{email.trim().toLowerCase()}</span>.
                </p>
              </div>
              <label className="block text-[10px] font-medium uppercase tracking-wider text-ink-400">
                Verification code
                <input
                  type="text"
                  inputMode="numeric"
                  pattern="\d{6}"
                  maxLength={6}
                  required
                  value={code}
                  onChange={(event) => setCode(event.target.value.replace(/\D/g, ''))}
                  placeholder="000000"
                  className={`${inputClass} mt-1 pl-3 text-center text-lg tracking-[0.5em]`}
                />
              </label>
              <button type="submit" disabled={busy} className="sp-btn-primary w-full disabled:cursor-not-allowed disabled:opacity-60">
                {pendingAction === 'verify' ? <Loader2 className="h-4 w-4 animate-spin" /> : <ShieldCheck className="h-4 w-4" />}
                {pendingAction === 'verify' ? 'Verifying...' : 'Verify and continue'}
              </button>
              <div className="flex items-center justify-between text-[10px]">
                <button
                  type="button"
                  onClick={() => void resend()}
                  disabled={busy || cooldownSeconds > 0}
                  className="text-brand-300 hover:underline disabled:cursor-not-allowed disabled:text-ink-500 disabled:no-underline"
                >
                  {pendingAction === 'resend'
                    ? 'Sending...'
                    : cooldownSeconds > 0
                      ? `Resend code in ${cooldownSeconds}s`
                      : 'Resend code'}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setCode('');
                    switchMode('login');
                  }}
                  className="text-ink-400 hover:text-ink-100"
                >
                  Back to sign in
                </button>
              </div>
            </form>
          )}

          {notice && (
            <p className="mt-3 rounded-lg border border-brand-500/25 bg-brand-500/10 px-3 py-2 text-[10px] text-brand-200">
              {notice}
            </p>
          )}
          {error && (
            <p role="alert" className="mt-3 rounded-lg border border-rose-500/25 bg-rose-500/10 px-3 py-2 text-[10px] text-rose-200">
              {error}
            </p>
          )}

          <div className="mt-5 flex items-start gap-2 rounded-xl border border-ink-800 bg-ink-950/50 px-3 py-2 text-[10px] leading-relaxed text-ink-500">
            <Compass className="mt-0.5 h-3.5 w-3.5 shrink-0 text-brand-400" />
            <span>
              Discover five companies, compare their services and prices, and open
              company-specific support. {DEMO_NOTE}
            </span>
          </div>
        </div>

        <p className="mt-4 text-center text-[10px] text-ink-500">
          <button
            type="button"
            onClick={onStaffLogin}
            className="inline-flex items-center gap-1 font-medium text-ink-400 hover:text-brand-300"
          >
            <Building2 className="h-3 w-3" /> Company staff sign in
          </button>
        </p>
      </div>
    </div>
  );
}
