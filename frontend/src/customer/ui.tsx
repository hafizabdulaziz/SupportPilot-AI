import React, { useEffect, useState } from 'react';
import { Loader2 } from 'lucide-react';

export interface AsyncData<T> {
  status: 'loading' | 'success' | 'error';
  data?: T;
  error?: string;
}

export function useAsyncData<T>(
  loader: () => Promise<T>,
  key: string,
): AsyncData<T> & { reload: () => void } {
  const [state, setState] = useState<AsyncData<T>>({ status: 'loading' });
  const [nonce, setNonce] = useState(0);
  useEffect(() => {
    let active = true;
    setState({ status: 'loading' });
    loader()
      .then((data) => {
        if (active) setState({ status: 'success', data });
      })
      .catch((error: unknown) => {
        if (active) setState({ status: 'error', error: errorText(error, 'Could not load data.') });
      });
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, nonce]);
  return { ...state, reload: () => setNonce((value) => value + 1) };
}

export const panelClass = 'rounded-2xl border border-ink-800 bg-surface/60';

export function errorText(error: unknown, fallback: string): string {
  return error instanceof Error && error.message ? error.message : fallback;
}

export function money(cents: number, currency: string): string {
  const code = (currency || 'USD').trim().toUpperCase() || 'USD';
  const amount = (cents / 100).toLocaleString('en-US', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  return `${code} ${amount}`;
}

export function formatDateTime(value?: string | null): string {
  if (!value) return '';
  const date = new Date(value.endsWith('Z') || value.includes('+') ? value : `${value}Z`);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function statusLabel(status: string): string {
  const labels: Record<string, string> = {
    draft: 'Draft (not submitted)',
    quotation_requested: 'Quotation requested',
    quotation_sent: 'Quotation sent',
    pending_payment: 'Awaiting manual/offline payment',
    in_progress: 'In progress',
    completed: 'Completed',
    cancelled: 'Cancelled',
  };
  return labels[status] ?? status.replace(/_/g, ' ');
}

export function statusClass(status: string): string {
  switch (status) {
    case 'completed':
      return 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300';
    case 'cancelled':
      return 'border-rose-500/30 bg-rose-500/10 text-rose-300';
    case 'pending_payment':
    case 'quotation_sent':
    case 'quotation_requested':
      return 'border-amber-500/30 bg-amber-500/10 text-amber-200';
    case 'in_progress':
      return 'border-sky-500/30 bg-sky-500/10 text-sky-200';
    default:
      return 'border-ink-700 bg-ink-900 text-ink-300';
  }
}

export function paymentLabel(status: string): string {
  const labels: Record<string, string> = {
    not_applicable: 'No payment requested yet',
    manual_payment_pending: 'Manual/offline payment pending — nothing charged online',
    manual_or_offline: 'Manual/offline payment arranged with the company',
  };
  return labels[status] ?? status.replace(/_/g, ' ');
}

export function eventLabel(eventType: string): string {
  const labels: Record<string, string> = {
    draft_created: 'Draft prepared',
    confirmed: 'Customer confirmed',
    requirements_updated: 'Requirements updated',
    quotation_requested: 'Quotation requested',
    quotation_prepared: 'Quotation draft prepared',
    quotation_sent: 'Manual quotation sent',
    quotation_accepted: 'Quotation accepted',
    status_changed: 'Status updated',
    cancelled: 'Order cancelled',
  };
  if (labels[eventType]) return labels[eventType];
  const fallback = eventType.replace(/[_-]+/g, ' ').trim();
  return fallback ? fallback.charAt(0).toUpperCase() + fallback.slice(1) : eventType;
}

export function LoadingPanel({ label }: { label: string }) {
  return (
    <div className={`${panelClass} flex items-center justify-center gap-2 p-8 text-[11px] text-ink-400`}>
      <Loader2 className="h-4 w-4 animate-spin text-brand-300" /> {label}
    </div>
  );
}

export function ErrorPanel({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div className={`${panelClass} flex flex-col items-center gap-2 p-6 text-center`}>
      <p role="alert" className="text-[11px] text-rose-300">{message}</p>
      <button type="button" onClick={onRetry} className="sp-btn-secondary px-3 py-1.5 text-[10px]">
        Try again
      </button>
    </div>
  );
}
