import React from 'react';
import { AlertTriangle, Inbox, Loader2, RefreshCw } from 'lucide-react';

type Accent = 'emerald' | 'violet' | 'cyan' | 'gold' | 'pink';

const ACCENT_STYLES: Record<Accent, { icon: string; bar: string; glow: string }> = {
  emerald: {
    icon: 'border-brand-500/25 bg-brand-500/10 text-brand-300',
    bar: 'bg-brand-500',
    glow: 'from-brand-500/12',
  },
  violet: {
    icon: 'border-violet-500/25 bg-violet-500/10 text-violet-300',
    bar: 'bg-violet-400',
    glow: 'from-violet-500/12',
  },
  cyan: {
    icon: 'border-cyan-400/25 bg-cyan-400/10 text-cyan-300',
    bar: 'bg-cyan-400',
    glow: 'from-cyan-400/12',
  },
  gold: {
    icon: 'border-gold-400/25 bg-gold-400/10 text-gold-300',
    bar: 'bg-gold-400',
    glow: 'from-gold-400/12',
  },
  pink: {
    icon: 'border-pink-400/25 bg-pink-400/10 text-pink-300',
    bar: 'bg-pink-400',
    glow: 'from-pink-400/12',
  },
};

export const PageHeader: React.FC<{
  eyebrow?: string;
  title: string;
  description?: React.ReactNode;
  actions?: React.ReactNode;
}> = ({ eyebrow, title, description, actions }) => (
  <div className="flex flex-wrap items-start justify-between gap-3">
    <div className="min-w-0">
      {eyebrow && (
        <p className="mb-1 text-[10px] font-semibold uppercase tracking-[0.18em] text-brand-400">
          {eyebrow}
        </p>
      )}
      <h1 className="text-xl font-semibold tracking-tight text-ink-100 sm:text-2xl">{title}</h1>
      {description && (
        <p className="mt-1 max-w-3xl text-xs leading-relaxed text-ink-400">{description}</p>
      )}
    </div>
    {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
  </div>
);

export const SectionCard: React.FC<{
  title?: React.ReactNode;
  description?: React.ReactNode;
  actions?: React.ReactNode;
  className?: string;
  bodyClassName?: string;
  children: React.ReactNode;
}> = ({ title, description, actions, className = '', bodyClassName = '', children }) => (
  <section className={`sp-card min-w-0 overflow-hidden ${className}`}>
    {(title || actions) && (
      <div className="flex flex-wrap items-start justify-between gap-2 border-b border-ink-800/80 px-4 py-3">
        <div className="min-w-0">
          {title && (
            <h2 className="flex items-center gap-2 text-[13px] font-semibold text-ink-100">
              {title}
            </h2>
          )}
          {description && <p className="mt-0.5 text-[11px] text-ink-500">{description}</p>}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-1.5">{actions}</div>}
      </div>
    )}
    <div className={`p-4 ${bodyClassName}`}>{children}</div>
  </section>
);

export const StatCard: React.FC<{
  label: string;
  value: React.ReactNode;
  hint?: React.ReactNode;
  icon: React.ComponentType<{ className?: string }>;
  accent?: Accent;
  footer?: React.ReactNode;
}> = ({ label, value, hint, icon: Icon, accent = 'emerald', footer }) => {
  const styles = ACCENT_STYLES[accent];
  return (
    <div className="sp-card group relative overflow-hidden p-4">
      <div
        className={`pointer-events-none absolute inset-x-0 top-0 h-24 bg-gradient-to-b ${styles.glow} to-transparent opacity-70`}
        aria-hidden="true"
      />
      <div className="relative flex items-start justify-between gap-2">
        <span className="text-[11px] font-medium text-ink-400">{label}</span>
        <span className={`flex h-8 w-8 items-center justify-center rounded-xl border ${styles.icon}`}>
          <Icon className="h-4 w-4" />
        </span>
      </div>
      <div className="relative mt-2 text-[26px] font-semibold leading-none tracking-tight text-ink-100">
        {value}
      </div>
      {hint && <div className="relative mt-2 text-[10px] leading-relaxed text-ink-500">{hint}</div>}
      {footer && <div className="relative mt-3">{footer}</div>}
      <div className={`absolute inset-x-4 bottom-0 h-px ${styles.bar} opacity-20`} aria-hidden="true" />
    </div>
  );
};

export const EmptyState: React.FC<{
  icon?: React.ComponentType<{ className?: string }>;
  title: string;
  description?: React.ReactNode;
  action?: React.ReactNode;
  className?: string;
}> = ({ icon: Icon = Inbox, title, description, action, className = '' }) => (
  <div
    className={`flex flex-col items-center justify-center rounded-2xl border border-dashed border-ink-700 bg-ink-900/30 px-6 py-10 text-center ${className}`}
  >
    <span className="mb-3 flex h-11 w-11 items-center justify-center rounded-2xl border border-ink-700 bg-ink-900 text-ink-500">
      <Icon className="h-5 w-5" />
    </span>
    <p className="text-sm font-medium text-ink-200">{title}</p>
    {description && (
      <p className="mt-1 max-w-md text-[11px] leading-relaxed text-ink-500">{description}</p>
    )}
    {action && <div className="mt-4">{action}</div>}
  </div>
);

export const ErrorBanner: React.FC<{
  message: React.ReactNode;
  onRetry?: () => void;
  className?: string;
}> = ({ message, onRetry, className = '' }) => (
  <div
    role="alert"
    className={`flex flex-wrap items-center gap-2 rounded-xl border border-danger/25 bg-danger/10 px-3 py-2 text-xs text-rose-200 ${className}`}
  >
    <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
    <span className="min-w-0 flex-1">{message}</span>
    {onRetry && (
      <button
        type="button"
        onClick={onRetry}
        className="inline-flex items-center gap-1 rounded-lg border border-danger/30 px-2 py-1 text-[11px] font-medium hover:bg-danger/10"
      >
        <RefreshCw className="h-3 w-3" /> Retry
      </button>
    )}
  </div>
);

export const Spinner: React.FC<{ label?: string; className?: string }> = ({
  label = 'Loading…',
  className = '',
}) => (
  <div className={`flex items-center gap-2 text-xs text-ink-400 ${className}`} role="status">
    <Loader2 className="h-4 w-4 animate-spin text-brand-400" />
    <span>{label}</span>
  </div>
);

export const SkeletonBlock: React.FC<{ className?: string }> = ({ className = '' }) => (
  <div
    className={`relative overflow-hidden rounded-xl bg-ink-800/70 ${className}`}
    aria-hidden="true"
  >
    <div className="absolute inset-0 -translate-x-full animate-shimmer bg-gradient-to-r from-transparent via-ink-700/60 to-transparent" />
  </div>
);

export const Badge: React.FC<{
  children: React.ReactNode;
  tone?: 'neutral' | 'success' | 'warning' | 'danger' | 'brand' | 'violet';
  className?: string;
}> = ({ children, tone = 'neutral', className = '' }) => {
  const tones: Record<string, string> = {
    neutral: 'border-ink-700 bg-ink-900 text-ink-300',
    success: 'border-success/25 bg-success/10 text-emerald-300',
    warning: 'border-gold-400/25 bg-gold-400/10 text-gold-300',
    danger: 'border-danger/25 bg-danger/10 text-rose-300',
    brand: 'border-brand-500/25 bg-brand-500/10 text-brand-300',
    violet: 'border-violet-500/25 bg-violet-500/10 text-violet-300',
  };
  return <span className={`sp-badge ${tones[tone]} ${className}`}>{children}</span>;
};

export const Toggle: React.FC<{
  checked: boolean;
  onChange: (checked: boolean) => void;
  disabled?: boolean;
  label: string;
  description?: string;
}> = ({ checked, onChange, disabled, label, description }) => (
  <label
    className={`flex items-center justify-between gap-3 rounded-xl border border-ink-800 bg-ink-950/50 px-3 py-2.5 ${
      disabled ? 'opacity-60' : 'cursor-pointer'
    }`}
  >
    <span className="min-w-0 text-xs text-ink-300">
      {label}
      {description && <span className="mt-0.5 block text-[10px] text-ink-500">{description}</span>}
    </span>
    <input
      type="checkbox"
      checked={checked}
      disabled={disabled}
      onChange={(event) => onChange(event.target.checked)}
      className="h-4 w-4 shrink-0 accent-brand-500"
      aria-label={label}
    />
  </label>
);
