import React, { useEffect, useReducer, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  Bot,
  BookOpen,
  Building2,
  Clock,
  Database,
  Loader2,
  RefreshCw,
  Send,
  ShieldCheck,
  Users,
  Workflow,
  Wrench,
} from 'lucide-react';
import type { DashboardAnalytics, DashboardSummary } from '../types';
import type { AuthorizedRequest } from '../services/n8nService';
import {
  getDashboardAnalytics,
  getDashboardSummary,
} from '../services/dashboardService';
import {
  asyncReducer,
  initialAsyncState,
  type AsyncState,
} from '../services/asyncState';
import { formatDateTime, formatNumber } from '../utils/format';
import { ActivityFeed } from './ActivityFeed';
import { StatusPill } from './StatusPill';

interface DashboardViewProps {
  request: AuthorizedRequest;
}

const WINDOWS = [7, 30, 90] as const;

function errorText(error: unknown, fallback: string): string {
  return error instanceof Error && error.message ? error.message : fallback;
}

const MetricCard: React.FC<{
  label: string;
  value: number;
  hint: string;
  icon: React.ComponentType<{ className?: string }>;
}> = ({ label, value, hint, icon: Icon }) => (
  <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-3.5">
    <div className="flex items-center justify-between gap-2">
      <span className="text-[11px] font-medium text-slate-400">{label}</span>
      <Icon className="h-3.5 w-3.5 text-indigo-400" />
    </div>
    <div className="mt-1.5 text-2xl font-semibold tracking-tight text-slate-100">
      {formatNumber(value)}
    </div>
    <div className="mt-0.5 text-[10px] text-slate-500">{hint}</div>
  </div>
);

const Breakdown: React.FC<{
  title: string;
  entries: { label: string; value: number; className: string }[];
}> = ({ title, entries }) => {
  const total = entries.reduce((sum, entry) => sum + entry.value, 0);
  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-3">
      <h4 className="text-xs font-semibold text-slate-200">{title}</h4>
      {total === 0 ? (
        <p className="mt-2 text-[11px] text-slate-500">No executions in this window.</p>
      ) : (
        <div className="mt-2 space-y-1.5">
          {entries.map((entry) => (
            <div key={entry.label} className="space-y-0.5">
              <div className="flex items-center justify-between text-[10px] text-slate-400">
                <span>{entry.label}</span>
                <span className="font-mono">{entry.value}</span>
              </div>
              <div className="h-1.5 overflow-hidden rounded-full bg-slate-800">
                <div
                  className={`h-full rounded-full ${entry.className}`}
                  style={{ width: `${Math.round((entry.value / total) * 100)}%` }}
                />
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};

const AnalyticsChart: React.FC<{ analytics: DashboardAnalytics }> = ({ analytics }) => {
  const points = analytics.points;
  const maxValue = Math.max(
    1,
    ...points.map((point) => Math.max(point.agent_executions, point.workflow_executions)),
  );
  const labelEvery = points.length <= 14 ? 1 : 5;
  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 className="text-xs font-semibold text-slate-200">
          Daily activity ({analytics.window_days} days)
        </h4>
        <div className="flex items-center gap-3 text-[10px] text-slate-400">
          <span className="inline-flex items-center gap-1">
            <span className="h-2 w-2 rounded-sm bg-indigo-500/70" /> Agent
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="h-2 w-2 rounded-sm bg-emerald-500/70" /> Workflow
          </span>
        </div>
      </div>
      <div className="mt-2 flex h-28 items-end gap-0.5">
        {points.map((point, index) => (
          <div
            key={point.date}
            className="flex min-w-0 flex-1 flex-col items-center gap-1"
            title={`${point.date}: ${point.agent_executions} agent, ${point.workflow_executions} workflow, ${point.knowledge_retrievals} knowledge retrieval`}
          >
            <div className="flex h-20 w-full items-end justify-center gap-px">
              <div
                className="w-1/2 rounded-t bg-indigo-500/70"
                style={{ height: `${(point.agent_executions / maxValue) * 100}%` }}
              />
              <div
                className="w-1/2 rounded-t bg-emerald-500/70"
                style={{ height: `${(point.workflow_executions / maxValue) * 100}%` }}
              />
            </div>
            <span className="h-3 truncate text-[8px] text-slate-500">
              {index % labelEvery === 0 ? point.date.slice(5) : ''}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
};

export const DashboardView: React.FC<DashboardViewProps> = ({ request }) => {
  const [days, setDays] = useState<number>(30);
  const [summaryState, dispatchSummary] = useReducer(
    asyncReducer<DashboardSummary>,
    initialAsyncState<DashboardSummary>(),
  );
  const [analyticsState, dispatchAnalytics] = useReducer(
    asyncReducer<DashboardAnalytics>,
    initialAsyncState<DashboardAnalytics>(),
  );

  const load = async (windowDays: number) => {
    dispatchSummary({ type: 'loading' });
    dispatchAnalytics({ type: 'loading' });
    try {
      const summary = await getDashboardSummary(request, windowDays);
      dispatchSummary({ type: 'success', data: summary });
    } catch (error: unknown) {
      dispatchSummary({ type: 'error', error: errorText(error, 'Could not load the dashboard.') });
    }
    try {
      const analytics = await getDashboardAnalytics(request, windowDays);
      dispatchAnalytics({ type: 'success', data: analytics });
    } catch (error: unknown) {
      dispatchAnalytics({ type: 'error', error: errorText(error, 'Could not load analytics.') });
    }
  };

  useEffect(() => {
    void load(days);
    // The request function is session-scoped and the view is keyed by company;
    // reloading on window changes is the intended behavior.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [days]);

  const summary = summaryState.data;
  const loading = summaryState.status === 'loading' && summary === null;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h1 className="text-base font-semibold text-slate-100">Operations Dashboard</h1>
          <p className="mt-0.5 text-[11px] text-slate-400">
            Real tenant-scoped metrics from your company&apos;s persisted support data.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-950/70 p-0.5">
            {WINDOWS.map((window) => (
              <button
                key={window}
                type="button"
                onClick={() => setDays(window)}
                className={`rounded-md px-2 py-1 text-[11px] font-medium transition-colors ${
                  days === window
                    ? 'bg-indigo-600/30 text-indigo-200'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                {window}d
              </button>
            ))}
          </div>
          <button
            type="button"
            onClick={() => void load(days)}
            disabled={summaryState.status === 'loading'}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-[11px] font-medium text-slate-300 hover:border-slate-600 hover:text-slate-100 disabled:opacity-50"
          >
            {summaryState.status === 'loading' ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <RefreshCw className="h-3.5 w-3.5" />
            )}
            Refresh
          </button>
        </div>
      </div>

      {summaryState.status === 'error' && (
        <div
          role="alert"
          className="flex items-center gap-2 rounded-xl border border-rose-500/25 bg-rose-500/10 px-3 py-2 text-xs text-rose-200"
        >
          <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
          <span>{summaryState.error}</span>
          <button
            type="button"
            onClick={() => void load(days)}
            className="ml-auto underline underline-offset-2"
          >
            Retry
          </button>
        </div>
      )}

      {loading ? (
        <div className="flex items-center gap-2 rounded-xl border border-slate-800 bg-slate-900/40 px-3 py-6 text-xs text-slate-400">
          <Loader2 className="h-4 w-4 animate-spin" /> Loading dashboard…
        </div>
      ) : summary ? (
        <>
          <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 xl:grid-cols-4">
            <MetricCard
              label="Agent executions"
              value={summary.agents.total_executions}
              hint={`${summary.agents.failed} failed · ${summary.agents.requires_human_review} need review`}
              icon={Bot}
            />
            <MetricCard
              label="Workflow executions"
              value={summary.workflows.total_executions}
              hint={`${summary.workflows.requires_approval} awaiting approval`}
              icon={Workflow}
            />
            <MetricCard
              label="Pending approvals"
              value={summary.workflows.pending_approvals}
              hint="Owner/admin decision required"
              icon={ShieldCheck}
            />
            <MetricCard
              label="Knowledge documents"
              value={summary.knowledge.documents}
              hint={`${summary.knowledge.documents_completed} ready · ${summary.knowledge.documents_failed} failed`}
              icon={BookOpen}
            />
            <MetricCard
              label="Knowledge retrievals"
              value={summary.knowledge.retrievals}
              hint={`${summary.knowledge.chunks} indexed chunks`}
              icon={Database}
            />
            <MetricCard
              label="Team members"
              value={summary.team.total_members}
              hint={`${summary.team.active_members} active · ${summary.team.pending_invites} invited`}
              icon={Users}
            />
            <MetricCard
              label="Webhook deliveries"
              value={summary.webhooks.deliveries_received}
              hint={`${summary.webhooks.active_endpoints} active endpoint(s)`}
              icon={Send}
            />
            <MetricCard
              label="Active owners"
              value={summary.team.active_owners}
              hint="A company always keeps one owner"
              icon={Building2}
            />
          </div>

          <div className="grid gap-2.5 md:grid-cols-2 xl:grid-cols-4">
            <Breakdown
              title="Agent execution status"
              entries={[
                { label: 'Completed', value: summary.agents.completed, className: 'bg-emerald-500/70' },
                { label: 'Failed', value: summary.agents.failed, className: 'bg-rose-500/70' },
                { label: 'Timed out', value: summary.agents.timed_out, className: 'bg-amber-500/70' },
                { label: 'Running', value: summary.agents.running, className: 'bg-indigo-500/70' },
              ]}
            />
            <Breakdown
              title="Workflow execution status"
              entries={[
                { label: 'Completed', value: summary.workflows.completed, className: 'bg-emerald-500/70' },
                { label: 'Requires approval', value: summary.workflows.requires_approval, className: 'bg-amber-500/70' },
                { label: 'Failed', value: summary.workflows.failed, className: 'bg-rose-500/70' },
                { label: 'Timed out', value: summary.workflows.timed_out, className: 'bg-orange-500/70' },
                { label: 'Rejected', value: summary.workflows.rejected, className: 'bg-slate-500/70' },
              ]}
            />
            <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-3">
              <h4 className="text-xs font-semibold text-slate-200">Integration health</h4>
              <ul className="mt-2 space-y-1.5">
                {summary.integrations.map((integration) => (
                  <li
                    key={integration.id}
                    className="flex items-center justify-between gap-2 rounded-lg border border-slate-800 bg-slate-950/50 px-2 py-1.5"
                  >
                    <span className="flex min-w-0 items-center gap-1.5 text-[11px] text-slate-300">
                      <Wrench className="h-3 w-3 shrink-0 text-slate-500" />
                      <span className="truncate">{integration.name}</span>
                    </span>
                    <StatusPill status={integration.status} />
                  </li>
                ))}
              </ul>
              {summary.integrations.some((item) => item.last_test_error_code) && (
                <p className="mt-2 text-[10px] text-slate-500">
                  Last error:{' '}
                  {
                    summary.integrations.find((item) => item.last_test_error_code)
                      ?.last_test_error_code
                  }
                </p>
              )}
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-3">
              <h4 className="text-xs font-semibold text-slate-200">Window</h4>
              <dl className="mt-2 space-y-1.5 text-[11px]">
                <div className="flex justify-between gap-2">
                  <dt className="text-slate-400">Generated</dt>
                  <dd className="text-slate-300">{formatDateTime(summary.generated_at)}</dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-slate-400">Window</dt>
                  <dd className="text-slate-300">{summary.window_days} days</dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-slate-400">Last agent run</dt>
                  <dd className="text-slate-300">
                    {formatDateTime(summary.agents.last_execution_at)}
                  </dd>
                </div>
              </dl>
              <div className="mt-2 space-y-1">
                {summary.unavailable_metrics.map((metric) => (
                  <div
                    key={metric.key}
                    className="rounded-lg border border-slate-800 bg-slate-950/50 px-2 py-1.5"
                  >
                    <div className="flex items-center gap-1.5 text-[10px] font-medium text-slate-400">
                      <Clock className="h-3 w-3" /> {metric.key} · not tracked
                    </div>
                    <p className="mt-0.5 text-[10px] leading-relaxed text-slate-500">
                      {metric.reason}
                    </p>
                  </div>
                ))}
              </div>
            </div>
          </div>

          {analyticsState.data ? (
            <AnalyticsChart analytics={analyticsState.data} />
          ) : analyticsState.status === 'error' ? (
            <p className="text-[11px] text-rose-300">{analyticsState.error}</p>
          ) : null}

          <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-3">
            <div className="flex items-center justify-between gap-2">
              <h4 className="flex items-center gap-1.5 text-xs font-semibold text-slate-200">
                <Activity className="h-3.5 w-3.5 text-indigo-400" /> Recent activity
              </h4>
              <span className="text-[10px] text-slate-500">
                Membership/company events visible to owner/admin only
              </span>
            </div>
            <div className="mt-2">
              <ActivityFeed
                events={summary.recent_activity}
                emptyLabel="No operational activity in this window."
                compact
              />
            </div>
          </div>
        </>
      ) : null}
    </div>
  );
};
