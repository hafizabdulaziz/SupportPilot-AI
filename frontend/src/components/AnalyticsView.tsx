import React, { useEffect, useMemo, useReducer, useState } from 'react';
import {
  BarChart3,
  Bot,
  CheckCircle2,
  Download,
  Gauge,
  Loader2,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  Workflow,
  BookOpen,
} from 'lucide-react';
import type { DashboardAnalytics } from '../types';
import type { AuthorizedRequest } from '../services/n8nService';
import { getDashboardAnalytics } from '../services/dashboardService';
import { asyncReducer, initialAsyncState } from '../services/asyncState';
import { formatNumber } from '../utils/format';
import {
  EmptyState,
  ErrorBanner,
  PageHeader,
  SectionCard,
  SkeletonBlock,
  StatCard,
} from './ui/primitives';

interface AnalyticsViewProps {
  request: AuthorizedRequest;
}

const WINDOWS = [7, 30, 90] as const;

function errorText(error: unknown, fallback: string): string {
  return error instanceof Error && error.message ? error.message : fallback;
}

function downloadCsv(filename: string, rows: (string | number)[][]): void {
  const escape = (value: string | number) => {
    const text = String(value);
    return /[",\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
  };
  const csv = rows.map((row) => row.map(escape).join(',')).join('\r\n');
  const blob = new Blob([`\uFEFF${csv}`], { type: 'text/csv;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

export const AnalyticsView: React.FC<AnalyticsViewProps> = ({ request }) => {
  const [days, setDays] = useState<number>(30);
  const [state, dispatch] = useReducer(
    asyncReducer<DashboardAnalytics>,
    initialAsyncState<DashboardAnalytics>(),
  );

  const load = async (windowDays: number) => {
    dispatch({ type: 'loading' });
    try {
      dispatch({ type: 'success', data: await getDashboardAnalytics(request, windowDays) });
    } catch (error: unknown) {
      dispatch({ type: 'error', error: errorText(error, 'Could not load analytics.') });
    }
  };

  useEffect(() => {
    void load(days);
    // Session-scoped request; the view is remounted per company.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [days]);

  const analytics = state.data;
  const points = analytics?.points ?? [];

  const totals = useMemo(
    () =>
      points.reduce(
        (acc, point) => ({
          agent: acc.agent + point.agent_executions,
          agentFailures: acc.agentFailures + point.agent_failures,
          workflow: acc.workflow + point.workflow_executions,
          workflowFailures: acc.workflowFailures + point.workflow_failures,
          knowledge: acc.knowledge + point.knowledge_retrievals,
          approvals: acc.approvals + point.approvals_requested,
        }),
        {
          agent: 0,
          agentFailures: 0,
          workflow: 0,
          workflowFailures: 0,
          knowledge: 0,
          approvals: 0,
        },
      ),
    [points],
  );

  const executions = totals.agent + totals.workflow;
  const failures = totals.agentFailures + totals.workflowFailures;
  const failureRate = executions > 0 ? (failures / executions) * 100 : null;
  const activeDays = points.filter(
    (point) =>
      point.agent_executions +
        point.workflow_executions +
        point.knowledge_retrievals +
        point.approvals_requested >
      0,
  ).length;

  const breakdown = [
    {
      key: 'agent',
      label: 'Agent executions',
      value: totals.agent,
      failures: totals.agentFailures,
      icon: Bot,
      className: 'bg-brand-400',
      textClass: 'text-brand-300',
    },
    {
      key: 'workflow',
      label: 'Workflow executions',
      value: totals.workflow,
      failures: totals.workflowFailures,
      icon: Workflow,
      className: 'bg-violet-400',
      textClass: 'text-violet-300',
    },
    {
      key: 'knowledge',
      label: 'Knowledge retrievals',
      value: totals.knowledge,
      failures: 0,
      icon: BookOpen,
      className: 'bg-cyan-400',
      textClass: 'text-cyan-300',
    },
    {
      key: 'approvals',
      label: 'Approvals requested',
      value: totals.approvals,
      failures: 0,
      icon: ShieldAlert,
      className: 'bg-gold-400',
      textClass: 'text-gold-300',
    },
  ];

  const maxBreakdown = Math.max(1, ...breakdown.map((entry) => entry.value));

  const handleExport = () => {
    if (points.length === 0) return;
    downloadCsv(`supportpilot-analytics-${days}d.csv`, [
      [
        'date',
        'agent_executions',
        'agent_failures',
        'workflow_executions',
        'workflow_failures',
        'knowledge_retrievals',
        'approvals_requested',
      ],
      ...points.map((point) => [
        point.date,
        point.agent_executions,
        point.agent_failures,
        point.workflow_executions,
        point.workflow_failures,
        point.knowledge_retrievals,
        point.approvals_requested,
      ]),
    ]);
  };

  const loading = state.status === 'loading' && !analytics;

  return (
    <div className="mx-auto w-full max-w-[1500px] space-y-4 p-4 sm:p-5 lg:p-6">
      <PageHeader
        eyebrow="Insights"
        title="Analytics"
        description="Tenant-scoped execution volume from persisted agent, workflow, knowledge-retrieval and approval records. No synthetic history."
        actions={
          <>
            <div className="flex items-center gap-0.5 rounded-xl border border-ink-700 bg-ink-950/70 p-0.5">
              {WINDOWS.map((window) => (
                <button
                  key={window}
                  type="button"
                  onClick={() => setDays(window)}
                  aria-pressed={days === window}
                  className={`rounded-lg px-2.5 py-1 text-[10px] font-medium transition-colors ${
                    days === window
                      ? 'bg-brand-500/15 text-brand-200'
                      : 'text-ink-400 hover:text-ink-100'
                  }`}
                >
                  {window}d
                </button>
              ))}
            </div>
            <button
              type="button"
              onClick={() => void load(days)}
              disabled={state.status === 'loading'}
              className="sp-btn-secondary px-2.5 py-1.5 text-[10px]"
            >
              {state.status === 'loading' ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <RefreshCw className="h-3.5 w-3.5" />
              )}
              Refresh
            </button>
            <button
              type="button"
              onClick={handleExport}
              disabled={points.length === 0}
              className="sp-btn-secondary px-2.5 py-1.5 text-[10px]"
            >
              <Download className="h-3.5 w-3.5" /> Export CSV
            </button>
          </>
        }
      />

      {state.status === 'error' && (
        <ErrorBanner
          message={state.error ?? 'Could not load analytics.'}
          onRetry={() => void load(days)}
        />
      )}

      {loading ? (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {[0, 1, 2, 3].map((index) => (
            <SkeletonBlock key={index} className="h-32" />
          ))}
        </div>
      ) : analytics ? (
        <>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <StatCard
              label="Agent executions"
              value={formatNumber(totals.agent)}
              hint={`${formatNumber(totals.agentFailures)} failed or timed out · all statuses`}
              icon={Bot}
              accent="emerald"
            />
            <StatCard
              label="Workflow executions"
              value={formatNumber(totals.workflow)}
              hint={`${formatNumber(totals.workflowFailures)} failed or timed out`}
              icon={Workflow}
              accent="violet"
            />
            <StatCard
              label="Knowledge retrievals"
              value={formatNumber(totals.knowledge)}
              hint="Tenant-scoped retrieval log entries"
              icon={BookOpen}
              accent="cyan"
            />
            <StatCard
              label="Failure rate"
              value={failureRate === null ? 'n/a' : `${failureRate.toFixed(1)}%`}
              hint={
                failureRate === null
                  ? 'No agent or workflow executions in this window.'
                  : `${formatNumber(failures)} failure(s) of ${formatNumber(executions)} executions`
              }
              icon={Gauge}
              accent="gold"
            />
          </div>

          <div className="grid grid-cols-1 gap-3 xl:grid-cols-[1fr_1.6fr]">
            <SectionCard
              title={
                <>
                  <Sparkles className="h-4 w-4 text-brand-400" /> Volume breakdown
                </>
              }
              description={`Window: ${analytics.window_days} days · ${activeDays} day(s) with recorded activity.`}
            >
              <div className="space-y-3">
                {breakdown.map((entry) => {
                  const Icon = entry.icon;
                  return (
                    <div key={entry.key}>
                      <div className="flex items-center justify-between gap-2 text-[10px]">
                        <span className="inline-flex items-center gap-1.5 text-ink-300">
                          <Icon className={`h-3.5 w-3.5 ${entry.textClass}`} />
                          {entry.label}
                        </span>
                        <span className="font-mono text-ink-200">
                          {formatNumber(entry.value)}
                          {entry.failures > 0 && (
                            <span className="ml-1 text-rose-300">
                              ({formatNumber(entry.failures)} failed)
                            </span>
                          )}
                        </span>
                      </div>
                      <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-ink-800">
                        <div
                          className={`h-full rounded-full ${entry.className}`}
                          style={{ width: `${Math.round((entry.value / maxBreakdown) * 100)}%` }}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
              <div className="mt-4 flex items-center gap-2 rounded-xl border border-ink-800 bg-ink-950/50 px-3 py-2 text-[10px] text-ink-500">
                <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-brand-400" />
                Averages: {formatNumber(executions ? Math.round(executions / Math.max(1, analytics.window_days)) : 0)}{' '}
                execution(s) per day across agent and workflow runs.
              </div>
            </SectionCard>

            <SectionCard
              title={
                <>
                  <BarChart3 className="h-4 w-4 text-brand-400" /> Daily records
                </>
              }
              description="Every value is a persisted record count for the authenticated company. Newest first; every day in the window is shown, including zeros."
              actions={
                <span className="text-[10px] text-ink-500">{points.length} row(s)</span>
              }
              bodyClassName="p-0"
            >
              {points.length === 0 ? (
                <div className="p-4">
                  <EmptyState
                    icon={BarChart3}
                    title="No analytics rows"
                    description="The backend returned no daily points for this window."
                  />
                </div>
              ) : (
                <div className="max-h-[360px] overflow-auto sp-scroll">
                  <table className="w-full min-w-[640px] border-collapse text-left text-[10px]">
                    <thead className="sticky top-0 z-10 bg-ink-900 text-ink-400">
                      <tr>
                        {[
                          'Date',
                          'Agent runs',
                          'Agent fails',
                          'Workflow runs',
                          'Workflow fails',
                          'Knowledge',
                          'Approvals',
                        ].map((header) => (
                          <th
                            key={header}
                            scope="col"
                            className="whitespace-nowrap border-b border-ink-800 px-3 py-2 font-medium"
                          >
                            {header}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {[...points].reverse().map((point) => (
                        <tr key={point.date} className="hover:bg-ink-900/50">
                          <td className="whitespace-nowrap border-b border-ink-800/60 px-3 py-1.5 font-mono text-ink-300">
                            {point.date}
                          </td>
                          <td className="border-b border-ink-800/60 px-3 py-1.5 text-ink-200">
                            {formatNumber(point.agent_executions)}
                          </td>
                          <td className="border-b border-ink-800/60 px-3 py-1.5 text-rose-300/90">
                            {formatNumber(point.agent_failures)}
                          </td>
                          <td className="border-b border-ink-800/60 px-3 py-1.5 text-ink-200">
                            {formatNumber(point.workflow_executions)}
                          </td>
                          <td className="border-b border-ink-800/60 px-3 py-1.5 text-rose-300/90">
                            {formatNumber(point.workflow_failures)}
                          </td>
                          <td className="border-b border-ink-800/60 px-3 py-1.5 text-ink-200">
                            {formatNumber(point.knowledge_retrievals)}
                          </td>
                          <td className="border-b border-ink-800/60 px-3 py-1.5 text-ink-200">
                            {formatNumber(point.approvals_requested)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </SectionCard>
          </div>
        </>
      ) : null}
    </div>
  );
};
