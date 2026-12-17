import React from 'react';

/** Shared status badge styling for dashboard/team/activity surfaces. */
export function statusPillClass(status?: string | null): string {
  const value = (status || '').toLowerCase();
  if (['active', 'completed', 'connected', 'approved', 'accepted', 'ok'].includes(value)) {
    return 'border-emerald-500/25 bg-emerald-500/10 text-emerald-300';
  }
  if (['failed', 'timed_out', 'rejected', 'expired', 'error', 'revoked', 'suspended'].includes(value)) {
    return 'border-rose-500/25 bg-rose-500/10 text-rose-300';
  }
  if (['pending', 'pending_invite', 'requires_approval', 'running', 'needs_configuration'].includes(value)) {
    return 'border-amber-500/25 bg-amber-500/10 text-amber-300';
  }
  return 'border-ink-700 bg-ink-900 text-ink-300';
}

export const StatusPill: React.FC<{ status?: string | null; label?: string }> = ({
  status,
  label,
}) => {
  if (!status) return null;
  return (
    <span
      className={`rounded-full border px-2 py-0.5 text-[10px] font-medium ${statusPillClass(status)}`}
    >
      {label ?? status}
    </span>
  );
};
