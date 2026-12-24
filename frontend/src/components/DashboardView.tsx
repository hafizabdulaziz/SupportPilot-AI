import React, { useEffect, useMemo, useReducer, useState } from 'react';
import {
  Activity,
  ArrowRight,
  Bot,
  BookOpen,
  CheckCircle2,
  Clock3,
  Database,
  Gauge,
  Loader2,
  RefreshCw,
  Server,
  ShieldCheck,
  Sparkles,
  Timer,
  Users,
  Webhook,
  Workflow,
  Wrench,
} from 'lucide-react';
import type {
  AgentExecutionOut,
  AgentOut,
  AIProviderStatus,
  AnalyticsPoint,
  DashboardAnalytics,
  DashboardSummary,
  WorkflowOut,
} from '../types';
import type { MeResponse } from '../auth/types';
import type { ViewId } from '../navigation';
import type { AuthorizedRequest } from '../services/n8nService';
import { getDashboardAnalytics, getDashboardSummary } from '../services/dashboardService';
import { listWorkflows } from '../services/automationService';
import { listAgentExecutions } from '../services/agentService';
import { getAIStatus } from '../services/aiService';
import { asyncReducer, initialAsyncState } from '../services/asyncState';
import { useSystemHealth } from '../hooks/useSystemHealth';
import {
  formatDateTime,
  formatDurationMs,
  formatNumber,
} from '../utils/format';
import { ActivityFeed } from './ActivityFeed';
import { StatusPill } from './StatusPill';
import { AiCoreIllustration } from './ui/AiCoreIllustration';
import {
  ErrorBanner,
  SectionCard,
  SkeletonBlock,
  StatCard,
} from './ui/primitives';

interface DashboardViewProps {
  request: AuthorizedRequest;
  user: MeResponse;
  agents: AgentOut[];
  onNavigate: (view: ViewId) => void;
}

const WINDOWS = [7, 30, 90] as const;

const INTEGRATION_STATUS_LABELS: Record<string, string> = {
  connected: 'Connected',
  configured: 'Configured',
  needs_configuration: 'Needs configuration',
  disabled: 'Disabled',
  error: 'Connection error',
};

type SeriesKey = 'agent_executions' | 'workflow_executions' | 'knowledge_retrievals';

const SERIES: {
  key: SeriesKey;
  label: string;
  color: string;
  dotClass: string;
  textClass: string;
}[] = [
  {
    key: 'agent_executions',
    label: 'Agent executions',
    color: 'var(--sp-series-agent)',
    dotClass: 'bg-brand-400',
    textClass: 'text-brand-300',
  },
  {
    key: 'workflow_executions',
    label: 'Workflow executions',
    color: 'var(--sp-series-violet)',
    dotClass: 'bg-violet-400',
    textClass: 'text-violet-300',
  },
  {
    key: 'knowledge_retrievals',
    label: 'Knowledge retrievals',
    color: 'var(--sp-series-cyan)',
    dotClass: 'bg-cyan-400',
    textClass: 'text-cyan-300',
  },
];

function errorText(error: unknown, fallback: string): string {
  return error instanceof Error && error.message ? error.message : fallback;
}

const QuickStat: React.FC<{
  icon: React.ComponentType<{ className?: string }>;
  label: string;
  value: React.ReactNode;
}> = ({ icon: Icon, label, value }) => (
  <span className="inline-flex items-center gap-2 rounded-xl border border-ink-800/80 bg-ink-950/50 px-2.5 py-1.5 text-[10px] text-ink-400">
    <Icon className="h-3.5 w-3.5 shrink-0 text-brand-400" />
    <span className="min-w-0 truncate">{label}</span>
    <span className="font-mono text-[11px] font-medium text-ink-100">{value}</span>
  </span>
);

const PerformanceChart: React.FC<{ analytics: DashboardAnalytics }> = ({ analytics }) => {
  const [visible, setVisible] = useState<Record<SeriesKey, boolean>>({
    agent_executions: true,
    workflow_executions: true,
    knowledge_retrievals: true,
  });

  const points = analytics.points;
  const width = 760;
  const height = 230;
  const padX = 36;
  const padY = 20;

  const active = SERIES.filter((series) => visible[series.key]);
  const maxValue = Math.max(
    1,
    ...points.flatMap((point) => active.map((series) => point[series.key])),
  );

  const x = (index: number) =>
    points.length <= 1 ? width / 2 : padX + (index / (points.length - 1)) * (width - padX * 2);
  const y = (value: number) => height - padY - (value / maxValue) * (height - padY * 2);

  const linePath = (key: SeriesKey) =>
    points
      .map((point, index) => `${index === 0 ? 'M' : 'L'}${x(index).toFixed(1)},${y(point[key]).toFixed(1)}`)
      .join(' ');

  const areaPath = (key: SeriesKey) =>
    points.length === 0
      ? ''
      : `${linePath(key)} L${x(points.length - 1).toFixed(1)},${height - padY} L${x(0).toFixed(1)},${
          height - padY
        } Z`;

  const totals = useMemo(
    () =>
      points.reduce(
        (acc, point) => ({
          agent: acc.agent + point.agent_executions,
          workflow: acc.workflow + point.workflow_executions,
          knowledge: acc.knowledge + point.knowledge_retrievals,
          agentFailures: acc.agentFailures + point.agent_failures,
          workflowFailures: acc.workflowFailures + point.workflow_failures,
        }),
        { agent: 0, workflow: 0, knowledge: 0, agentFailures: 0, workflowFailures: 0 },
      ),
    [points],
  );

  const executions = totals.agent + totals.workflow;
  const failures = totals.agentFailures + totals.workflowFailures;
  const failureRate = executions > 0 ? (failures / executions) * 100 : null;
  const labelEvery = Math.max(1, Math.ceil(points.length / 6));
  const dailyTotals = points.map((point) =>
    active.reduce((sum, series) => sum + point[series.key], 0),
  );
  const totalActivity = dailyTotals.reduce((sum, value) => sum + value, 0);
  const activeDays = dailyTotals.filter((value) => value > 0).length;
  const peakValue = dailyTotals.length > 0 ? Math.max(...dailyTotals) : 0;
  const peakIndex = dailyTotals.indexOf(peakValue);
  const averagePerDay = points.length > 0 ? totalActivity / points.length : 0;

  return (
    <div className="relative min-w-0">
      <div className="flex flex-wrap items-center gap-2">
        {SERIES.map((series) => (
          <button
            key={series.key}
            type="button"
            onClick={() =>
              setVisible((current) => ({ ...current, [series.key]: !current[series.key] }))
            }
            aria-pressed={visible[series.key]}
            className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[10px] font-medium transition-colors ${
              visible[series.key]
                ? 'border-ink-700 bg-ink-900 text-ink-200'
                : 'border-ink-800 bg-transparent text-ink-500 line-through'
            }`}
          >
            <span className={`h-1.5 w-1.5 rounded-full ${series.dotClass}`} />
            {series.label}
          </button>
        ))}
        <div className="ml-auto flex flex-wrap items-center gap-2 text-[10px] text-ink-500">
          <span>
            Agent <span className="font-mono text-ink-300">{formatNumber(totals.agent)}</span>
          </span>
          <span>
            Workflow <span className="font-mono text-ink-300">{formatNumber(totals.workflow)}</span>
          </span>
          <span>
            Knowledge <span className="font-mono text-ink-300">{formatNumber(totals.knowledge)}</span>
          </span>
          <span className="rounded-full border border-ink-800 px-2 py-0.5">
            Failure rate{' '}
            <span className="font-mono text-ink-300">
              {failureRate === null ? 'n/a' : `${failureRate.toFixed(1)}%`}
            </span>
          </span>
        </div>
      </div>

      <p className="sr-only">
        Daily activity for the last {analytics.window_days} days: {totals.agent} agent executions,
        {' '}{totals.workflow} workflow executions and {totals.knowledge} knowledge retrievals.
      </p>

      {active.length === 0 ? (
        <div className="mt-3 flex h-44 items-center justify-center rounded-xl border border-dashed border-ink-700 text-xs text-ink-500">
          Select at least one series to plot.
        </div>
      ) : totalActivity === 0 ? (
        <div className="mt-3 flex h-44 flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-ink-700 bg-ink-950/40 px-4 text-center">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl border border-ink-700 bg-ink-900 text-ink-500">
            <Activity className="h-4 w-4" />
          </span>
          <p className="text-xs font-medium text-ink-300">No activity in this window</p>
          <p className="max-w-sm text-[10px] leading-relaxed text-ink-500">
            Agent executions, workflow runs and knowledge retrievals are all zero for the last{' '}
            {analytics.window_days} days. Nothing is charted rather than drawing a misleading flat
            line.
          </p>
        </div>
      ) : (
        <svg
          viewBox={`0 0 ${width} ${height}`}
          role="img"
          aria-label={`Daily activity over ${analytics.window_days} days`}
          className="mt-2 h-auto w-full"
        >
          <defs>
            {SERIES.map((series) => (
              <linearGradient
                key={series.key}
                id={`perf-area-${series.key}`}
                x1="0"
                y1="0"
                x2="0"
                y2="1"
              >
                <stop style={{ stopColor: series.color }} stopOpacity="0.28" />
                <stop offset="1" style={{ stopColor: series.color }} stopOpacity="0" />
              </linearGradient>
            ))}
          </defs>

          {[0, 0.5, 1].map((fraction) => {
            const value = maxValue * fraction;
            const lineY = y(value);
            return (
              <g key={fraction}>
                <line
                  x1={padX}
                  x2={width - padX}
                  y1={lineY}
                  y2={lineY}
                  className="stroke-ink-750"
                  strokeDasharray={fraction === 0 ? undefined : '3 5'}
                />
                <text
                  x={padX - 6}
                  y={lineY + 3}
                  textAnchor="end"
                  fontSize="9"
                  className="fill-ink-500"
                >
                  {formatNumber(Math.round(value))}
                </text>
              </g>
            );
          })}

          {active.map((series) => (
            <g key={series.key}>
              <path d={areaPath(series.key)} fill={`url(#perf-area-${series.key})`} />
              <path
                d={linePath(series.key)}
                fill="none"
                style={{ stroke: series.color }}
                strokeWidth="2"
                strokeLinejoin="round"
                strokeLinecap="round"
              />
              {points.map((point, index) => (
                <g key={`${series.key}-${point.date}`}>
                  <title>
                    {point.date} · {series.label}: {point[series.key]}
                  </title>
                  <circle
                    cx={x(index)}
                    cy={y(point[series.key])}
                    r={points.length > 45 ? 1.2 : 2.2}
                    style={{ fill: series.color }}
                    opacity={0.9}
                  />
                </g>
              ))}
            </g>
          ))}

          {points.map((point, index) =>
            index % labelEvery === 0 ? (
              <text
                key={`label-${point.date}`}
                x={x(index)}
                y={height - 4}
                textAnchor="middle"
                fontSize="8.5"
                className="fill-ink-500"
              >
                {point.date.slice(5)}
              </text>
            ) : null,
          )}
        </svg>
      )}

      {totalActivity > 0 && (
        <div className="mt-2 grid grid-cols-2 gap-1.5 text-[9px] sm:grid-cols-4">
          {[
            { label: 'Active days', value: `${activeDays}/${points.length}` },
            { label: 'Total events', value: formatNumber(totalActivity) },
            {
              label: 'Peak day',
              value:
                peakIndex >= 0 && peakValue > 0
                  ? `${points[peakIndex]?.date.slice(5) ?? 'n/a'} · ${formatNumber(peakValue)}`
                  : 'n/a',
            },
            { label: 'Average / day', value: averagePerDay.toFixed(1) },
          ].map((stat) => (
            <div
              key={stat.label}
              className="rounded-lg border border-ink-800 bg-ink-950/40 px-2 py-1.5"
            >
              <div className="text-ink-500">{stat.label}</div>
              <div className="mt-0.5 truncate font-mono text-[10px] text-ink-200" title={stat.value}>
                {stat.value}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};

const OrchestrationMap: React.FC<{
  agents: AgentOut[];
  pendingApprovals: number | null;
  onNavigate: (view: ViewId) => void;
}> = ({ agents, pendingApprovals, onNavigate }) => {
  const available = agents.filter((agent) => agent.available);
  const toolCount = new Set(agents.flatMap((agent) => agent.tools.map((tool) => tool.name))).size;
  const knowledgeAgents = agents.filter((agent) => agent.settings?.knowledge_enabled).length;

  const Node: React.FC<{
    title: string;
    subtitle?: string;
    tone?: 'brand' | 'neutral' | 'violet';
  }> = ({ title, subtitle, tone = 'neutral' }) => (
    <div
      className={`rounded-xl border px-3 py-2 text-center ${
        tone === 'brand'
          ? 'border-brand-500/30 bg-brand-500/10 text-brand-200'
          : tone === 'violet'
            ? 'border-violet-500/25 bg-violet-500/10 text-violet-200'
            : 'border-ink-700 bg-ink-900/80 text-ink-200'
      }`}
    >
      <div className="text-[11px] font-medium">{title}</div>
      {subtitle && <div className="mt-0.5 text-[9px] text-ink-500">{subtitle}</div>}
    </div>
  );

  const Connector: React.FC = () => (
    <div className="h-4 w-px bg-gradient-to-b from-brand-500/50 to-ink-700" aria-hidden="true" />
  );

  return (
    <div className="rounded-2xl border border-ink-800 bg-ink-950/50 p-4">
      <div className="flex flex-col items-center">
        <Node title="Support request" subtitle="Authenticated workspace message" />
        <Connector />
        <Node title="Orchestrator" subtitle="Intent · policy · routing" tone="brand" />
        <Connector />
        {available.length === 0 ? (
          <p className="rounded-xl border border-dashed border-ink-700 px-3 py-2 text-[10px] text-ink-500">
            No agent is currently available for this company.
          </p>
        ) : (
          <div className="flex max-w-2xl flex-wrap justify-center gap-1.5">
            {available.map((agent) => (
              <span
                key={agent.id}
                className="rounded-lg border border-ink-700 bg-ink-900 px-2 py-1 text-[10px] text-ink-300"
                title={agent.description}
              >
                {agent.name}
              </span>
            ))}
          </div>
        )}
        <Connector />
        <div className="grid w-full max-w-lg grid-cols-1 gap-1.5 sm:grid-cols-3">
          <Node title="Tools" subtitle={`${toolCount} registered`} tone="violet" />
          <Node title="Knowledge" subtitle={`${knowledgeAgents} agent(s) grounded`} />
          <Node
            title="Approval gate"
            subtitle={
              pendingApprovals === null
                ? 'pending approvals'
                : `${pendingApprovals} pending`
            }
          />
        </div>
      </div>
      <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-ink-800 pt-3">
        <p className="text-[10px] text-ink-500">
          Routing is automatic unless a specific agent is selected in Support Workspace.
        </p>
        <button
          type="button"
          onClick={() => onNavigate('workflows')}
          className="inline-flex items-center gap-1 text-[10px] font-medium text-brand-300 hover:text-brand-200"
        >
          Open Workflow Builder <ArrowRight className="h-3 w-3" />
        </button>
      </div>
    </div>
  );
};

export const DashboardView: React.FC<DashboardViewProps> = ({
  request,
  user,
  agents,
  onNavigate,
}) => {
  const [days, setDays] = useState<number>(30);
  const [summaryState, dispatchSummary] = useReducer(
    asyncReducer<DashboardSummary>,
    initialAsyncState<DashboardSummary>(),
  );
  const [analyticsState, dispatchAnalytics] = useReducer(
    asyncReducer<DashboardAnalytics>,
    initialAsyncState<DashboardAnalytics>(),
  );
  const [workflows, setWorkflows] = useState<WorkflowOut[]>([]);
  const [workflowsLoaded, setWorkflowsLoaded] = useState(false);
  const [workflowsError, setWorkflowsError] = useState<string | null>(null);
  const [executions, setExecutions] = useState<AgentExecutionOut[] | null>(null);
  const [executionsError, setExecutionsError] = useState<string | null>(null);
  const [aiStatus, setAiStatus] = useState<AIProviderStatus | null>(null);
  const [aiStatusLoaded, setAiStatusLoaded] = useState(false);
  const [aiStatusError, setAiStatusError] = useState(false);
  const health = useSystemHealth();

  const load = async (windowDays: number) => {
    dispatchSummary({ type: 'loading' });
    dispatchAnalytics({ type: 'loading' });
    const [summaryResult, analyticsResult] = await Promise.allSettled([
      getDashboardSummary(request, windowDays),
      getDashboardAnalytics(request, windowDays),
    ]);
    if (summaryResult.status === 'fulfilled') {
      dispatchSummary({ type: 'success', data: summaryResult.value });
    } else {
      dispatchSummary({
        type: 'error',
        error: errorText(summaryResult.reason, 'Could not load the dashboard.'),
      });
    }
    if (analyticsResult.status === 'fulfilled') {
      dispatchAnalytics({ type: 'success', data: analyticsResult.value });
    } else {
      dispatchAnalytics({
        type: 'error',
        error: errorText(analyticsResult.reason, 'Could not load analytics.'),
      });
    }
  };

  useEffect(() => {
    void load(days);
    // Session-scoped request; the dashboard is remounted per company.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [days]);

  useEffect(() => {
    let cancelled = false;
    void listWorkflows(request)
      .then((items) => {
        if (!cancelled) {
          setWorkflows(items);
          setWorkflowsError(null);
        }
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          setWorkflows([]);
          setWorkflowsError(errorText(error, 'Could not load workflows.'));
        }
      })
      .finally(() => {
        if (!cancelled) setWorkflowsLoaded(true);
      });
    void listAgentExecutions(request, 15)
      .then((items) => {
        if (!cancelled) {
          setExecutions(items);
          setExecutionsError(null);
        }
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          setExecutions([]);
          setExecutionsError(errorText(error, 'Could not load execution history.'));
        }
      });
    void getAIStatus(request)
      .then((status) => {
        if (!cancelled) {
          setAiStatus(status);
          setAiStatusError(false);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setAiStatus(null);
          setAiStatusError(true);
        }
      })
      .finally(() => {
        if (!cancelled) setAiStatusLoaded(true);
      });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const summary = summaryState.data;
  const analytics = analyticsState.data;
  const loading = summaryState.status === 'loading' && summary === null;
  const enabledWorkflows = workflows.filter((workflow) => workflow.enabled && workflow.available);
  const availableAgents = agents.filter((agent) => agent.available);

  const lastExecutionFor = (agentId: string): AgentExecutionOut | undefined =>
    executions?.find(
      (execution) => execution.agent_id === agentId || execution.requested_agent_id === agentId,
    );

  return (
    <div className="mx-auto w-full max-w-[1500px] space-y-4 p-4 sm:p-5 lg:p-6">
      {/* Hero */}
      <section className="relative overflow-hidden rounded-3xl border border-ink-800 bg-gradient-to-br from-surface via-ink-900 to-ink-950 p-4 shadow-card sm:p-5">
        <div
          className="pointer-events-none absolute -left-20 -top-24 h-64 w-64 rounded-full bg-brand-500/10 blur-3xl"
          aria-hidden="true"
        />
        <div
          className="pointer-events-none absolute -right-16 bottom-0 h-56 w-56 rounded-full bg-violet-500/10 blur-3xl"
          aria-hidden="true"
        />
        <div
          className="pointer-events-none absolute inset-0 bg-grid-fade bg-grid opacity-25 [mask-image:radial-gradient(ellipse_at_left,black,transparent_70%)]"
          aria-hidden="true"
        />
        <div className="relative grid items-center gap-3 lg:grid-cols-[1.4fr_0.6fr]">
          <div className="min-w-0">
            <p className="inline-flex items-center gap-1.5 rounded-full border border-brand-500/20 bg-brand-500/5 px-2.5 py-1 text-[9px] font-semibold uppercase tracking-[0.18em] text-brand-300">
              <Sparkles className="h-3 w-3" /> Operations overview
            </p>
            <h1 className="mt-2.5 text-[22px] font-semibold tracking-tight text-ink-100 sm:text-[26px]">
              Welcome back!
            </h1>
            <p className="mt-1 max-w-xl text-xs leading-relaxed text-ink-400">
              Your AI support operations at a glance. Every metric below is derived from
              persisted records for {user.company_name}.
            </p>
            <div className="mt-3 flex flex-wrap gap-1.5">
              <QuickStat icon={Bot} label="Agents online" value={availableAgents.length} />
              <QuickStat
                icon={Workflow}
                label="Workflows enabled"
                value={
                  workflowsError ? 'unavailable' : workflowsLoaded ? enabledWorkflows.length : '…'
                }
              />
              <QuickStat
                icon={ShieldCheck}
                label="Pending approvals"
                value={summary ? summary.workflows.pending_approvals : '…'}
              />
              <QuickStat
                icon={BookOpen}
                label="Knowledge ready"
                value={summary ? summary.knowledge.documents_completed : '…'}
              />
            </div>
          </div>
          <div className="relative hidden justify-center sm:flex lg:justify-end">
            <AiCoreIllustration className="max-w-[260px] lg:max-w-[300px]" />
            <div className="absolute bottom-1 left-0 right-4 mx-auto max-w-[210px] rounded-xl border border-ink-700/80 bg-ink-950/85 px-3 py-2 shadow-lg shadow-black/30 backdrop-blur">
              <div className="flex items-center gap-1.5 text-[8px] font-medium uppercase tracking-[0.16em] text-ink-500">
                <ShieldCheck className="h-3 w-3 text-brand-400" /> Verified session
              </div>
              <div className="mt-0.5 truncate text-[10px] font-medium text-ink-200">
                {user.display_name?.trim() || user.email}
              </div>
              <div className="truncate text-[9px] text-ink-400">{user.company_name}</div>
              <div className="text-[9px] capitalize text-ink-500">
                {user.role} · tenant-scoped
              </div>
            </div>
          </div>
        </div>
      </section>

      {summaryState.status === 'error' && (
        <ErrorBanner
          message={summaryState.error ?? 'Could not load the dashboard.'}
          onRetry={() => void load(days)}
        />
      )}

      {/* Window toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-semibold tracking-tight text-ink-100">
            Operations snapshot
          </h2>
          <p className="mt-0.5 text-[10px] text-ink-500">
            {summary
              ? `Generated ${formatDateTime(summary.generated_at)} · ${summary.window_days}-day window`
              : 'Loading tenant-scoped metrics…'}
          </p>
        </div>
        <div className="flex items-center gap-2">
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
            disabled={summaryState.status === 'loading'}
            className="sp-btn-secondary px-2.5 py-1.5 text-[10px]"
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

      {/* Metric cards */}
      {loading ? (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {[0, 1, 2, 3].map((index) => (
            <SkeletonBlock key={index} className="h-32" />
          ))}
        </div>
      ) : summary ? (
        <>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <StatCard
              label="Total agents"
              value={formatNumber(agents.length)}
              hint={`${availableAgents.length} available · ${
                agents.length - availableAgents.length
              } disabled or unavailable`}
              icon={Bot}
              accent="emerald"
            />
            <StatCard
              label="Active workflows"
              value={
                workflowsError
                  ? 'Unavailable'
                  : workflowsLoaded
                    ? formatNumber(enabledWorkflows.length)
                    : '…'
              }
              hint={
                workflowsError
                  ? workflowsError
                  : workflowsLoaded
                    ? `${workflows.length} registered in this company`
                    : 'Loading workflow registry…'
              }
              icon={Workflow}
              accent="violet"
            />
            <StatCard
              label="Completed runs"
              value={formatNumber(summary.agents.completed + summary.workflows.completed)}
              hint={`${formatNumber(
                summary.agents.total_executions + summary.workflows.total_executions,
              )} agent + workflow executions in window (all statuses)`}
              icon={CheckCircle2}
              accent="cyan"
            />
            <StatCard
              label="Avg agent duration"
              value={
                summary.agents.average_duration_ms === null ||
                summary.agents.average_duration_ms === undefined
                  ? 'Not tracked'
                  : formatDurationMs(summary.agents.average_duration_ms)
              }
              hint={
                summary.agents.average_duration_ms === null ||
                summary.agents.average_duration_ms === undefined
                  ? 'No recorded execution durations in this window.'
                  : 'Mean server-recorded agent execution duration, not model generation time.'
              }
              icon={Timer}
              accent="gold"
            />
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
            {[
              {
                label: 'Knowledge documents',
                value: summary.knowledge.documents_completed,
                hint: `${summary.knowledge.chunks} indexed chunks · ${summary.knowledge.retrievals} retrievals`,
                icon: BookOpen,
              },
              {
                label: 'Team members',
                value: summary.team.active_members,
                hint: `${summary.team.pending_invites} pending invite(s) · ${summary.team.active_owners} owner(s)`,
                icon: Users,
              },
              {
                label: 'Approvals waiting',
                value: summary.workflows.pending_approvals,
                hint: `${summary.workflows.requires_approval} workflow run(s) require approval`,
                icon: ShieldCheck,
              },
              {
                label: 'Webhook deliveries',
                value: summary.webhooks.deliveries_received,
                hint: `${summary.webhooks.active_endpoints} active endpoint(s)`,
                icon: Webhook,
              },
            ].map((item) => {
              const Icon = item.icon;
              return (
                <div
                  key={item.label}
                  className="flex items-center gap-3 rounded-2xl border border-ink-800 bg-surface/60 px-3.5 py-3"
                >
                  <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-ink-700 bg-ink-900 text-brand-300">
                    <Icon className="h-4 w-4" />
                  </span>
                  <div className="min-w-0">
                    <div className="text-[10px] text-ink-500">{item.label}</div>
                    <div className="text-lg font-semibold leading-tight text-ink-100">
                      {formatNumber(item.value)}
                    </div>
                    <div className="truncate text-[9px] text-ink-500" title={item.hint}>
                      {item.hint}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        </>
      ) : null}

      {/* Performance + system health */}
      <div className="grid grid-cols-1 gap-3 xl:grid-cols-[1.55fr_1fr]">
        <SectionCard
          title={
            <>
              <Gauge className="h-4 w-4 text-brand-400" /> Performance overview
            </>
          }
          description="Daily persisted execution volume. Toggle a series to focus the chart."
          actions={
            analyticsState.status === 'error' ? (
              <span className="text-[10px] text-rose-300">Analytics unavailable</span>
            ) : analyticsState.status === 'loading' ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin text-ink-500" />
            ) : (
              <span className="text-[10px] text-ink-500">{analytics?.window_days ?? days} days</span>
            )
          }
        >
          {analytics ? (
            <PerformanceChart analytics={analytics} />
          ) : analyticsState.status === 'error' ? (
            <ErrorBanner
              message={analyticsState.error ?? 'Could not load analytics.'}
              onRetry={() => void load(days)}
            />
          ) : (
            <SkeletonBlock className="h-56" />
          )}
        </SectionCard>

        <SectionCard
          title={
            <>
              <Server className="h-4 w-4 text-brand-400" /> System health
            </>
          }
          description="Readiness and provider state, not an invented uptime score."
          actions={
            <button
              type="button"
              onClick={health.refresh}
              className="rounded-lg p-1.5 text-ink-400 hover:bg-ink-800 hover:text-ink-100"
              aria-label="Refresh system health"
              title="Refresh"
            >
              <RefreshCw className="h-3.5 w-3.5" />
            </button>
          }
        >
          <div className="space-y-2">
            <div className="flex items-center justify-between gap-2 rounded-xl border border-ink-800 bg-ink-950/50 px-3 py-2">
              <span className="flex items-center gap-2 text-[11px] text-ink-300">
                <Server className="h-3.5 w-3.5 text-ink-500" /> API readiness
              </span>
              <span
                className={`inline-flex items-center gap-1.5 text-[10px] font-medium ${
                  health.status === 'operational'
                    ? 'text-brand-300'
                    : health.status === 'degraded'
                      ? 'text-gold-300'
                      : health.status === 'unreachable'
                        ? 'text-rose-300'
                        : 'text-ink-400'
                }`}
              >
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    health.status === 'operational'
                      ? 'bg-brand-400'
                      : health.status === 'degraded'
                        ? 'bg-gold-400'
                        : health.status === 'unreachable'
                          ? 'bg-danger'
                          : 'bg-ink-500 animate-pulse'
                  }`}
                />
                {health.label}
              </span>
            </div>

            <div className="flex items-center justify-between gap-2 rounded-xl border border-ink-800 bg-ink-950/50 px-3 py-2">
              <span className="flex items-center gap-2 text-[11px] text-ink-300">
                <Database className="h-3.5 w-3.5 text-ink-500" /> Database readiness
              </span>
              <span className="text-[10px] font-medium text-ink-300">
                {health.status === 'operational'
                  ? 'Connected'
                  : health.status === 'degraded'
                    ? 'Not ready'
                    : health.status === 'unreachable'
                      ? 'Unknown'
                      : 'Checking…'}
              </span>
            </div>

            <div className="flex items-center justify-between gap-2 rounded-xl border border-ink-800 bg-ink-950/50 px-3 py-2">
              <span className="flex items-center gap-2 text-[11px] text-ink-300">
                <Bot className="h-3.5 w-3.5 text-ink-500" /> Agent runtime
              </span>
              <span
                className={`text-[10px] font-medium ${
                  agents.length === 0
                    ? 'text-ink-400'
                    : availableAgents.length > 0
                      ? 'text-brand-300'
                      : 'text-gold-300'
                }`}
              >
                {agents.length === 0
                  ? 'No agents registered'
                  : `${availableAgents.length}/${agents.length} available`}
              </span>
            </div>

            <div
              className="flex items-center justify-between gap-2 rounded-xl border border-ink-800 bg-ink-950/50 px-3 py-2"
              title={
                aiStatus?.detail ??
                (aiStatusError ? 'Could not reach the AI provider status endpoint.' : undefined)
              }
            >
              <span className="flex items-center gap-2 text-[11px] text-ink-300">
                <Sparkles className="h-3.5 w-3.5 text-ink-500" /> AI runtime
              </span>
              <span
                className={`max-w-[55%] truncate text-[10px] font-medium ${
                  !aiStatusLoaded
                    ? 'text-ink-400'
                    : aiStatusError || !aiStatus?.available
                      ? 'text-rose-300'
                      : 'text-brand-300'
                }`}
              >
                {!aiStatusLoaded
                  ? 'Checking…'
                  : aiStatusError
                    ? 'Status unavailable'
                    : aiStatus?.available
                      ? aiStatus.model ?? 'Available'
                      : 'Unavailable'}
              </span>
            </div>

            <div className="rounded-xl border border-ink-800 bg-ink-950/50 p-3">
              <div className="flex items-center justify-between gap-2">
                <span className="flex items-center gap-2 text-[11px] text-ink-300">
                  <Wrench className="h-3.5 w-3.5 text-ink-500" /> Integration providers
                </span>
                <span className="font-mono text-[9px] text-ink-500">
                  {summary ? summary.integrations.length : '…'}
                </span>
              </div>
              <ul className="mt-2 space-y-1.5">
                {summary?.integrations.length ? (
                  summary.integrations.map((integration) => (
                    <li
                      key={integration.id}
                      className="flex items-center justify-between gap-2 rounded-lg border border-ink-800 bg-ink-900/60 px-2 py-1.5"
                    >
                      <span className="min-w-0 truncate text-[10px] text-ink-300">
                        {integration.name}
                      </span>
                      <StatusPill
                        status={integration.status}
                        label={INTEGRATION_STATUS_LABELS[integration.status] ?? integration.status}
                      />
                    </li>
                  ))
                ) : (
                  <li className="text-[10px] text-ink-500">
                    {summary ? 'No integration providers registered.' : 'Loading providers…'}
                  </li>
                )}
              </ul>
              {summary?.integrations.some((item) => item.last_test_error_code) && (
                <p className="mt-2 text-[9px] text-ink-500">
                  Last provider error:{' '}
                  {summary.integrations.find((item) => item.last_test_error_code)
                    ?.last_test_error_code}
                </p>
              )}
            </div>

            {summary && summary.unavailable_metrics.length > 0 && (
              <div className="rounded-xl border border-ink-800 bg-ink-950/50 p-3">
                <div className="flex items-center gap-1.5 text-[10px] font-medium text-ink-400">
                  <Clock3 className="h-3 w-3" /> Not tracked by the backend
                </div>
                <ul className="mt-1.5 space-y-1">
                  {summary.unavailable_metrics.map((metric) => (
                    <li key={metric.key} className="text-[9px] leading-relaxed text-ink-500">
                      <span className="font-mono text-ink-400">{metric.key}</span> · {metric.reason}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            <p className="px-1 text-[9px] leading-relaxed text-ink-500">
              Redis is used only for shared rate limiting when the deployment enables that
              profile and is not exposed to the browser, so no Redis status is invented here.
            </p>
          </div>
        </SectionCard>
      </div>

      {/* Activity + agent ecosystem */}
      <div className="grid grid-cols-1 items-stretch gap-3 xl:grid-cols-[1fr_1.25fr]">
        <SectionCard
          className="h-full"
          bodyClassName="min-h-[220px]"
          title={
            <>
              <Activity className="h-4 w-4 text-brand-400" /> Recent activity
            </>
          }
          description="Membership and company events are owner/admin only."
          actions={
            <button
              type="button"
              onClick={() => onNavigate('activity')}
              className="inline-flex items-center gap-1 text-[10px] font-medium text-brand-300 hover:text-brand-200"
            >
              View all <ArrowRight className="h-3 w-3" />
            </button>
          }
        >
          {summary ? (
            <ActivityFeed
              events={summary.recent_activity}
              emptyLabel="No operational activity in this window."
              compact
            />
          ) : (
            <div className="space-y-2">
              {[0, 1, 2].map((index) => (
                <SkeletonBlock key={index} className="h-12" />
              ))}
            </div>
          )}
        </SectionCard>

        <SectionCard
          className="h-full"
          title={
            <>
              <Bot className="h-4 w-4 text-brand-400" /> Agent ecosystem
            </>
          }
          description={`${agents.length} registered agent(s), scoped to ${user.company_name}.`}
          actions={
            <button
              type="button"
              onClick={() => onNavigate('agents')}
              className="inline-flex items-center gap-1 text-[10px] font-medium text-brand-300 hover:text-brand-200"
            >
              Agent Studio <ArrowRight className="h-3 w-3" />
            </button>
          }
          bodyClassName="max-h-[420px] space-y-2 overflow-y-auto sp-scroll"
        >
          {agents.length === 0 ? (
            <p className="rounded-xl border border-dashed border-ink-700 px-3 py-6 text-center text-[11px] text-ink-500">
              No agents are registered for this company yet.
            </p>
          ) : (
            agents.map((agent) => {
              const last = lastExecutionFor(agent.id);
              return (
                <article
                  key={agent.id}
                  className="rounded-xl border border-ink-800 bg-ink-950/40 p-3 transition-colors hover:border-ink-700"
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="flex min-w-0 items-start gap-2.5">
                      <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl border border-brand-500/20 bg-brand-500/10 text-brand-300">
                        <Bot className="h-4 w-4" />
                      </span>
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <h3 className="text-xs font-semibold text-ink-100">{agent.name}</h3>
                          <span className="font-mono text-[9px] text-ink-500">v{agent.version}</span>
                          <StatusPill
                            status={
                              agent.available
                                ? 'available'
                                : agent.enabled
                                  ? 'unavailable'
                                  : 'disabled'
                            }
                          />
                        </div>
                        <p className="mt-0.5 line-clamp-2 text-[10px] leading-relaxed text-ink-400">
                          {agent.description}
                        </p>
                      </div>
                    </div>
                  </div>
                  <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[9px] text-ink-500">
                    <span className="rounded-md border border-ink-800 bg-ink-900 px-1.5 py-0.5">
                      {agent.tools.length} tool(s)
                    </span>
                    <span className="rounded-md border border-ink-800 bg-ink-900 px-1.5 py-0.5">
                      {agent.capabilities.length} capabilit{agent.capabilities.length === 1 ? 'y' : 'ies'}
                    </span>
                    {agent.settings?.knowledge_enabled && (
                      <span className="rounded-md border border-cyan-400/20 bg-cyan-400/5 px-1.5 py-0.5 text-cyan-300">
                        knowledge grounding
                      </span>
                    )}
                    <span
                      className={`ml-auto truncate ${executionsError ? 'text-rose-300' : ''}`}
                      title={executionsError ?? undefined}
                    >
                      {executionsError
                        ? 'Execution history unavailable'
                        : last
                          ? `Last run ${formatDateTime(last.created_at)}${
                              last.duration_ms ? ` · ${formatDurationMs(last.duration_ms)}` : ''
                            }`
                          : executions === null
                            ? 'Loading execution history…'
                            : 'No recorded executions'}
                    </span>
                  </div>
                </article>
              );
            })
          )}
        </SectionCard>
      </div>

      <SectionCard
        title={
          <>
            <Workflow className="h-4 w-4 text-brand-400" /> Multi-agent orchestration
          </>
        }
        description="A live map of this company's registered routing surface. No simulated traffic."
      >
        <OrchestrationMap
          agents={agents}
          pendingApprovals={summary ? summary.workflows.pending_approvals : null}
          onNavigate={onNavigate}
        />
      </SectionCard>
    </div>
  );
};
