import React from 'react';
import {
  Activity,
  Bot,
  BookOpen,
  Building2,
  Send,
  Settings,
  ShieldCheck,
  Users,
  Wrench,
} from 'lucide-react';
import type { ActivityEvent } from '../types';
import { formatDateTime } from '../utils/format';
import { StatusPill } from './StatusPill';

const TYPE_ICONS: Record<string, React.ComponentType<{ className?: string }>> = {
  company: Building2,
  membership: Users,
  agent: Bot,
  knowledge: BookOpen,
  automation: Wrench,
  integration: Settings,
  webhook: Send,
  approval: ShieldCheck,
};

export const ActivityFeed: React.FC<{
  events: ActivityEvent[];
  emptyLabel?: string;
  compact?: boolean;
}> = ({ events, emptyLabel, compact = false }) => {
  if (events.length === 0) {
    return (
      <p className="rounded-xl border border-slate-800 bg-slate-900/40 px-3 py-4 text-xs text-slate-400">
        {emptyLabel ?? 'No activity recorded yet.'}
      </p>
    );
  }
  return (
    <ul className="space-y-1.5">
      {events.map((event) => {
        const Icon = TYPE_ICONS[event.type] ?? Activity;
        return (
          <li
            key={event.id}
            className="flex items-start gap-2.5 rounded-xl border border-slate-800 bg-slate-900/40 px-3 py-2"
          >
            <span className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-lg border border-slate-700 bg-slate-950/60 text-slate-400">
              <Icon className="h-3.5 w-3.5" />
            </span>
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-xs font-medium text-slate-200">{event.summary}</span>
                <StatusPill status={event.status} />
                {!compact && (
                  <span className="rounded-full border border-slate-700 bg-slate-950/60 px-1.5 py-0.5 font-mono text-[9px] text-slate-500">
                    {event.type}
                  </span>
                )}
              </div>
              <div className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[10px] text-slate-500">
                <span>{formatDateTime(event.created_at)}</span>
                {event.actor_email && <span>· {event.actor_email}</span>}
                {event.resource_id && !compact && (
                  <span className="truncate font-mono">· {event.resource_id}</span>
                )}
              </div>
            </div>
          </li>
        );
      })}
    </ul>
  );
};
