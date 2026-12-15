import React, { useEffect, useReducer, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  ChevronLeft,
  ChevronRight,
  Loader2,
  RefreshCw,
} from 'lucide-react';
import type { ActivityListResponse } from '../types';
import type { AuthorizedRequest } from '../services/n8nService';
import {
  ACTIVITY_TYPES,
  listActivity,
  SENSITIVE_ACTIVITY_TYPES,
  type ActivityType,
} from '../services/dashboardService';
import { canViewSensitiveActivity } from '../services/permissions';
import { asyncReducer, initialAsyncState } from '../services/asyncState';
import { ActivityFeed } from './ActivityFeed';

interface ActivityViewProps {
  request: AuthorizedRequest;
  role: string;
}

const PAGE_SIZE = 20;
const WINDOWS = [7, 30, 90] as const;

function errorText(error: unknown, fallback: string): string {
  return error instanceof Error && error.message ? error.message : fallback;
}

export const ActivityView: React.FC<ActivityViewProps> = ({ request, role }) => {
  const [type, setType] = useState<ActivityType>('all');
  const [days, setDays] = useState(30);
  const [offset, setOffset] = useState(0);
  const [state, dispatch] = useReducer(
    asyncReducer<ActivityListResponse>,
    initialAsyncState<ActivityListResponse>(),
  );

  const availableTypes = ACTIVITY_TYPES.filter(
    (value) => !SENSITIVE_ACTIVITY_TYPES.includes(value) || canViewSensitiveActivity(role),
  );

  const load = async () => {
    dispatch({ type: 'loading' });
    try {
      const data = await listActivity(request, {
        limit: PAGE_SIZE,
        offset,
        days,
        type,
      });
      dispatch({ type: 'success', data });
    } catch (error: unknown) {
      dispatch({
        type: 'error',
        error: errorText(error, 'Could not load activity.'),
      });
    }
  };

  useEffect(() => {
    void load();
    // Session-scoped request; component is keyed by company.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [type, days, offset]);

  const data = state.data;
  const events = data?.events ?? [];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h1 className="text-base font-semibold text-slate-100">Activity</h1>
          <p className="mt-0.5 text-[11px] text-slate-400">
            Unified tenant-scoped audit trail from company, agent, knowledge and
            automation records. Secrets and raw payloads are never shown.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          disabled={state.status === 'loading'}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-[11px] font-medium text-slate-300 hover:border-slate-600 hover:text-slate-100 disabled:opacity-50"
        >
          {state.status === 'loading' ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
          ) : (
            <RefreshCw className="h-3.5 w-3.5" />
          )}
          Refresh
        </button>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <label className="flex items-center gap-1.5 text-[11px] text-slate-400">
          Type
          <select
            value={type}
            onChange={(event) => {
              setOffset(0);
              setType(event.target.value as ActivityType);
            }}
            className="rounded-lg border border-slate-700 bg-slate-950/70 px-2 py-1.5 text-xs text-slate-100"
          >
            {availableTypes.map((value) => (
              <option key={value} value={value}>
                {value}
              </option>
            ))}
          </select>
        </label>
        <div className="flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-950/70 p-0.5">
          {WINDOWS.map((window) => (
            <button
              key={window}
              type="button"
              onClick={() => {
                setOffset(0);
                setDays(window);
              }}
              className={`rounded-md px-2 py-1 text-[11px] font-medium ${
                days === window
                  ? 'bg-indigo-600/30 text-indigo-200'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              {window}d
            </button>
          ))}
        </div>
        {!canViewSensitiveActivity(role) && (
          <span className="text-[10px] text-slate-500">
            Company/membership events are restricted to owner/admin.
          </span>
        )}
      </div>

      {state.status === 'error' ? (
        <div
          role="alert"
          className="flex items-center gap-2 rounded-xl border border-rose-500/25 bg-rose-500/10 px-3 py-2 text-xs text-rose-200"
        >
          <AlertTriangle className="h-3.5 w-3.5" />
          <span>{state.error}</span>
          <button
            type="button"
            onClick={() => void load()}
            className="ml-auto underline underline-offset-2"
          >
            Retry
          </button>
        </div>
      ) : state.status === 'loading' && !data ? (
        <div className="flex items-center gap-2 rounded-xl border border-slate-800 bg-slate-900/40 px-3 py-6 text-xs text-slate-400">
          <Loader2 className="h-4 w-4 animate-spin" /> Loading activity…
        </div>
      ) : events.length === 0 ? (
        <p className="rounded-xl border border-slate-800 bg-slate-900/40 px-3 py-6 text-center text-xs text-slate-400">
          <Activity className="mx-auto mb-1 h-4 w-4 text-slate-500" />
          No activity matches these filters.
        </p>
      ) : (
        <ActivityFeed events={events} />
      )}

      <div className="flex items-center justify-between gap-2 text-[11px] text-slate-400">
        <span>
          {events.length === 0
            ? 'No results'
            : `Showing ${offset + 1}–${offset + events.length}`}
        </span>
        <div className="flex gap-1.5">
          <button
            type="button"
            onClick={() => setOffset((value) => Math.max(0, value - PAGE_SIZE))}
            disabled={offset === 0 || state.status === 'loading'}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-900 px-2 py-1 font-medium text-slate-300 hover:text-slate-100 disabled:opacity-40"
          >
            <ChevronLeft className="h-3.5 w-3.5" /> Previous
          </button>
          <button
            type="button"
            onClick={() => setOffset((value) => value + PAGE_SIZE)}
            disabled={!data?.has_more || state.status === 'loading'}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-900 px-2 py-1 font-medium text-slate-300 hover:text-slate-100 disabled:opacity-40"
          >
            Next <ChevronRight className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>
    </div>
  );
};
