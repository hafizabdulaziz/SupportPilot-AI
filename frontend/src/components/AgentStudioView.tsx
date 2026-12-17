import React, { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  Bot,
  BookOpen,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock3,
  History,
  Loader2,
  Play,
  RefreshCw,
  Search,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  Wrench,
} from 'lucide-react';
import type { AgentExecuteResponse, AgentExecutionOut, AgentOut } from '../types';
import type { AuthorizedRequest } from '../services/n8nService';
import {
  AgentServiceError,
  executeAgent,
  listAgentExecutions,
  updateAgentConfig,
} from '../services/agentService';
import { formatDateTime, formatDurationMs } from '../utils/format';
import { StatusPill } from './StatusPill';
import {
  EmptyState,
  ErrorBanner,
  PageHeader,
  SectionCard,
  SkeletonBlock,
  Toggle,
} from './ui/primitives';

interface AgentStudioViewProps {
  agents: AgentOut[];
  isLoading: boolean;
  loadError: string | null;
  request: AuthorizedRequest;
  canConfigure: boolean;
  canExecute: boolean;
  onReload: () => void;
  onAgentUpdated: (agent: AgentOut) => void;
}

type AgentFilter = 'all' | 'available' | 'disabled';

function agentStatus(agent: AgentOut): string {
  if (agent.available) return 'available';
  return agent.enabled ? 'unavailable' : 'disabled';
}

function errorText(error: unknown, fallback: string): string {
  if (error instanceof AgentServiceError) return error.message;
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

const ExecutionRow: React.FC<{ execution: AgentExecutionOut }> = ({ execution }) => (
  <li className="flex flex-wrap items-center gap-x-2 gap-y-1 rounded-lg border border-ink-800 bg-ink-950/50 px-2.5 py-1.5 text-[10px]">
    <StatusPill status={execution.status} />
    <span className="min-w-0 truncate text-ink-300">
      {execution.agent_id ?? execution.requested_agent_id ?? 'auto routing'}
    </span>
    <span className="text-ink-500">{formatDateTime(execution.created_at)}</span>
    <span className="ml-auto font-mono text-ink-500">
      {formatDurationMs(execution.duration_ms)}
    </span>
  </li>
);

const AgentCard: React.FC<{
  agent: AgentOut;
  expanded: boolean;
  onToggle: () => void;
  request: AuthorizedRequest;
  canConfigure: boolean;
  canExecute: boolean;
  executions: AgentExecutionOut[];
  executionsLoading: boolean;
  onUpdated: (agent: AgentOut) => void;
  onExecutionRecorded: () => void;
}> = ({
  agent,
  expanded,
  onToggle,
  request,
  canConfigure,
  canExecute,
  executions,
  executionsLoading,
  onUpdated,
  onExecutionRecorded,
}) => {
  const [enabled, setEnabled] = useState(agent.enabled);
  const [handoffEnabled, setHandoffEnabled] = useState(
    agent.settings?.handoff_enabled ?? true,
  );
  const [knowledgeEnabled, setKnowledgeEnabled] = useState(
    agent.settings?.knowledge_enabled ?? true,
  );
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  const [testMessage, setTestMessage] = useState('');
  const [testRunning, setTestRunning] = useState(false);
  const [testError, setTestError] = useState<string | null>(null);
  const [testResult, setTestResult] = useState<AgentExecuteResponse | null>(null);

  useEffect(() => {
    setEnabled(agent.enabled);
    setHandoffEnabled(agent.settings?.handoff_enabled ?? true);
    setKnowledgeEnabled(agent.settings?.knowledge_enabled ?? true);
    setSaved(false);
  }, [
    agent.enabled,
    agent.settings?.handoff_enabled,
    agent.settings?.knowledge_enabled,
  ]);

  const dirty =
    enabled !== agent.enabled ||
    handoffEnabled !== (agent.settings?.handoff_enabled ?? true) ||
    knowledgeEnabled !== (agent.settings?.knowledge_enabled ?? true);

  const handleSave = async () => {
    setSaving(true);
    setSaveError(null);
    setSaved(false);
    try {
      const updated = await updateAgentConfig(
        agent.id,
        {
          enabled,
          settings: {
            handoff_enabled: handoffEnabled,
            knowledge_enabled: knowledgeEnabled,
          },
        },
        request,
      );
      onUpdated(updated);
      setSaved(true);
    } catch (error: unknown) {
      setSaveError(errorText(error, 'Could not update agent configuration.'));
    } finally {
      setSaving(false);
    }
  };

  const handleTest = async (event: React.FormEvent) => {
    event.preventDefault();
    const message = testMessage.trim();
    if (!message) {
      setTestError('Enter a message to test this agent.');
      return;
    }
    setTestRunning(true);
    setTestError(null);
    setTestResult(null);
    try {
      const result = await executeAgent({ message, agent_id: agent.id }, request);
      setTestResult(result);
      onExecutionRecorded();
    } catch (error: unknown) {
      setTestError(errorText(error, 'Agent test execution failed.'));
    } finally {
      setTestRunning(false);
    }
  };

  const recent = executions.slice(0, 3);
  const inputFields = Object.keys(agent.input_contract ?? {});

  return (
    <article
      className={`sp-card overflow-hidden transition-colors ${
        expanded ? 'border-brand-500/30' : ''
      }`}
    >
      <div className="p-4">
        <div className="flex items-start gap-3">
          <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-2xl border border-brand-500/25 bg-brand-500/10 text-brand-300">
            <Bot className="h-5 w-5" />
          </span>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-1.5">
              <h3 className="text-sm font-semibold text-ink-100">{agent.name}</h3>
              <span className="font-mono text-[9px] text-ink-500">
                {agent.id} · v{agent.version}
              </span>
              <StatusPill status={agentStatus(agent)} />
            </div>
            <p className="mt-1 text-[11px] leading-relaxed text-ink-400">{agent.description}</p>
          </div>
          <button
            type="button"
            onClick={onToggle}
            aria-expanded={expanded}
            className="rounded-lg p-1.5 text-ink-400 hover:bg-ink-800 hover:text-ink-100"
            aria-label={expanded ? `Collapse ${agent.name}` : `Expand ${agent.name}`}
          >
            {expanded ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
          </button>
        </div>

        <div className="mt-3 flex flex-wrap gap-1.5 text-[9px]">
          <span className="rounded-md border border-ink-800 bg-ink-900 px-1.5 py-0.5 text-ink-400">
            {agent.tools.length} tool(s)
          </span>
          {agent.capabilities.slice(0, 4).map((capability) => (
            <span
              key={capability}
              className="rounded-md border border-ink-800 bg-ink-900 px-1.5 py-0.5 text-ink-400"
            >
              {capability}
            </span>
          ))}
          {agent.settings?.knowledge_enabled && (
            <span className="rounded-md border border-cyan-400/20 bg-cyan-400/5 px-1.5 py-0.5 text-cyan-300">
              knowledge
            </span>
          )}
          {agent.settings?.handoff_enabled && (
            <span className="rounded-md border border-violet-500/20 bg-violet-500/5 px-1.5 py-0.5 text-violet-300">
              fallback handoff
            </span>
          )}
        </div>

        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-[10px] text-ink-500">
          <span className="truncate">
            {agent.supported_categories.length > 0
              ? `Categories: ${agent.supported_categories.join(', ')}`
              : 'No category restriction reported.'}
          </span>
          <button
            type="button"
            onClick={onToggle}
            className="inline-flex items-center gap-1 font-medium text-brand-300 hover:text-brand-200"
          >
            {expanded ? 'Hide details' : 'Configure & test'}
            {expanded ? <ChevronUp className="h-3 w-3" /> : <ChevronDown className="h-3 w-3" />}
          </button>
        </div>
      </div>

      {expanded && (
        <div className="space-y-3 border-t border-ink-800 bg-ink-950/40 p-4">
          <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.12em] text-ink-500">
            <SlidersHorizontal className="h-3 w-3" /> Company configuration
          </div>

          <div className="space-y-2">
            <Toggle
              checked={enabled}
              onChange={(value) => {
                setEnabled(value);
                setSaved(false);
              }}
              disabled={!canConfigure || saving}
              label="Enable for this company"
              description="Company-scoped; never changes another tenant's configuration."
            />
            <Toggle
              checked={handoffEnabled}
              onChange={(value) => {
                setHandoffEnabled(value);
                setSaved(false);
              }}
              disabled={!canConfigure || saving}
              label="Allow controlled fallback"
              description="Hand off to Customer Support when this agent fails."
            />
            <Toggle
              checked={knowledgeEnabled}
              onChange={(value) => {
                setKnowledgeEnabled(value);
                setSaved(false);
              }}
              disabled={!canConfigure || saving}
              label="Use company knowledge base"
              description="Append cited tenant guidance; live tools stay authoritative."
            />
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="min-h-4 text-[10px]">
              {saveError && (
                <span role="alert" className="inline-flex items-center gap-1 text-rose-300">
                  <AlertTriangle className="h-3 w-3" /> {saveError}
                </span>
              )}
              {!saveError && saved && (
                <span className="inline-flex items-center gap-1 text-brand-300">
                  <CheckCircle2 className="h-3 w-3" /> Configuration saved.
                </span>
              )}
              {!canConfigure && !saveError && (
                <span className="inline-flex items-center gap-1 text-ink-500">
                  <ShieldCheck className="h-3 w-3" /> Read-only role.
                </span>
              )}
            </div>
            {canConfigure && (
              <button
                type="button"
                onClick={() => void handleSave()}
                disabled={saving || !dirty}
                className="sp-btn-primary px-3 py-1.5 text-[11px]"
              >
                {saving ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <ShieldCheck className="h-3.5 w-3.5" />
                )}
                Save configuration
              </button>
            )}
          </div>

          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            <div className="rounded-xl border border-ink-800 bg-ink-900/50 p-3">
              <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.12em] text-ink-500">
                <Wrench className="h-3 w-3" /> Tools
              </div>
              {agent.tools.length === 0 ? (
                <p className="mt-2 text-[10px] text-ink-500">No tools registered.</p>
              ) : (
                <ul className="mt-2 space-y-1.5">
                  {agent.tools.map((tool) => (
                    <li key={tool.name} className="text-[10px]">
                      <span className="font-mono text-ink-200">{tool.name}</span>
                      <span className="ml-1 text-ink-500">v{tool.version}</span>
                      <p className="mt-0.5 leading-relaxed text-ink-500">{tool.description}</p>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div className="rounded-xl border border-ink-800 bg-ink-900/50 p-3">
              <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.12em] text-ink-500">
                <History className="h-3 w-3" /> Recent executions
              </div>
              {executionsLoading ? (
                <p className="mt-2 flex items-center gap-1.5 text-[10px] text-ink-500">
                  <Loader2 className="h-3 w-3 animate-spin" /> Loading…
                </p>
              ) : recent.length === 0 ? (
                <p className="mt-2 text-[10px] text-ink-500">No recorded executions.</p>
              ) : (
                <ul className="mt-2 space-y-1.5">
                  {recent.map((execution) => (
                    <ExecutionRow key={execution.execution_id} execution={execution} />
                  ))}
                </ul>
              )}
              {inputFields.length > 0 && (
                <p className="mt-2 text-[9px] text-ink-500">
                  Input fields: <span className="font-mono">{inputFields.join(', ')}</span>
                </p>
              )}
            </div>
          </div>

          {canExecute ? (
            <form
              onSubmit={(event) => void handleTest(event)}
              className="rounded-xl border border-ink-800 bg-ink-900/50 p-3"
            >
              <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.12em] text-ink-500">
                <Play className="h-3 w-3" /> Test this agent
              </div>
              <p className="mt-1 text-[10px] leading-relaxed text-ink-500">
                Runs through the same tenant-scoped orchestrator as Support Workspace and records
                an execution entry.
              </p>
              <textarea
                value={testMessage}
                onChange={(event) => setTestMessage(event.target.value)}
                rows={2}
                maxLength={2000}
                placeholder="e.g. Where is order #ORD-1042?"
                className="sp-input mt-2 resize-y"
              />
              <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
                <div className="min-h-4 text-[10px]">
                  {testError && (
                    <span role="alert" className="inline-flex items-center gap-1 text-rose-300">
                      <AlertTriangle className="h-3 w-3" /> {testError}
                    </span>
                  )}
                </div>
                <button
                  type="submit"
                  disabled={testRunning || !testMessage.trim()}
                  className="sp-btn-primary px-3 py-1.5 text-[11px]"
                >
                  {testRunning ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <Sparkles className="h-3.5 w-3.5" />
                  )}
                  {testRunning ? 'Running…' : 'Run test'}
                </button>
              </div>

              {testResult && (
                <div className="mt-2 rounded-xl border border-brand-500/20 bg-brand-500/5 p-3">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <StatusPill status={testResult.status} />
                    <span className="font-mono text-[9px] text-ink-500">
                      {testResult.agent_id} · {formatDurationMs(testResult.duration_ms)}
                    </span>
                    {testResult.requires_human_review && (
                      <span className="rounded-full border border-gold-400/25 bg-gold-400/10 px-2 py-0.5 text-[9px] text-gold-300">
                        needs human review
                      </span>
                    )}
                  </div>
                  <p className="mt-2 whitespace-pre-wrap text-[11px] leading-relaxed text-ink-200">
                    {testResult.response}
                  </p>
                  {testResult.tools_used.length > 0 && (
                    <p className="mt-1.5 text-[9px] text-ink-500">
                      Tools used:{' '}
                      <span className="font-mono">{testResult.tools_used.join(', ')}</span>
                    </p>
                  )}
                  {testResult.sources && testResult.sources.length > 0 && (
                    <p className="mt-1 flex items-center gap-1 text-[9px] text-cyan-300">
                      <BookOpen className="h-3 w-3" />
                      {testResult.sources.length} knowledge source(s) cited
                    </p>
                  )}
                </div>
              )}
            </form>
          ) : (
            <p className="rounded-xl border border-ink-800 bg-ink-900/40 px-3 py-2 text-[10px] text-ink-500">
              Your role can inspect agents but cannot execute them.
            </p>
          )}
        </div>
      )}
    </article>
  );
};

export const AgentStudioView: React.FC<AgentStudioViewProps> = ({
  agents,
  isLoading,
  loadError,
  request,
  canConfigure,
  canExecute,
  onReload,
  onAgentUpdated,
}) => {
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState<AgentFilter>('all');
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [executions, setExecutions] = useState<AgentExecutionOut[]>([]);
  const [executionsLoading, setExecutionsLoading] = useState(false);
  const [executionsError, setExecutionsError] = useState<string | null>(null);

  const loadExecutions = async () => {
    setExecutionsLoading(true);
    setExecutionsError(null);
    try {
      setExecutions(await listAgentExecutions(request, 50));
    } catch (error: unknown) {
      setExecutionsError(errorText(error, 'Could not load execution history.'));
    } finally {
      setExecutionsLoading(false);
    }
  };

  useEffect(() => {
    void loadExecutions();
    // Session-scoped request; the workspace is remounted per company.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const filtered = useMemo(() => {
    const value = query.trim().toLowerCase();
    return agents.filter((agent) => {
      if (filter === 'available' && !agent.available) return false;
      if (filter === 'disabled' && agent.enabled) return false;
      if (!value) return true;
      return `${agent.name} ${agent.id} ${agent.description} ${agent.capabilities.join(' ')} ${agent.supported_categories.join(' ')}`
        .toLowerCase()
        .includes(value);
    });
  }, [agents, filter, query]);

  const availableCount = agents.filter((agent) => agent.available).length;

  return (
    <div className="mx-auto w-full max-w-[1500px] space-y-4 p-4 sm:p-5 lg:p-6">
      <PageHeader
        eyebrow="Operations"
        title="Agent Studio"
        description="Inspect the registered agent ecosystem, tune company-scoped settings, review execution history and run controlled tests through the real orchestrator."
        actions={
          <button
            type="button"
            onClick={() => {
              onReload();
              void loadExecutions();
            }}
            disabled={isLoading}
            className="sp-btn-secondary px-2.5 py-1.5 text-[10px]"
          >
            {isLoading ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <RefreshCw className="h-3.5 w-3.5" />
            )}
            Refresh
          </button>
        }
      />

      <div className="flex flex-wrap items-center gap-2">
        <div className="relative min-w-0 flex-1 sm:max-w-xs">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ink-500" />
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search agents, capabilities or categories…"
            aria-label="Search agents"
            className="sp-input py-2 pl-9 text-xs"
          />
        </div>
        <div className="flex items-center gap-0.5 rounded-xl border border-ink-700 bg-ink-950/70 p-0.5">
          {(
            [
              ['all', `All (${agents.length})`],
              ['available', `Available (${availableCount})`],
              ['disabled', 'Disabled'],
            ] as [AgentFilter, string][]
          ).map(([value, label]) => (
            <button
              key={value}
              type="button"
              onClick={() => setFilter(value)}
              aria-pressed={filter === value}
              className={`rounded-lg px-2.5 py-1 text-[10px] font-medium transition-colors ${
                filter === value
                  ? 'bg-brand-500/15 text-brand-200'
                  : 'text-ink-400 hover:text-ink-100'
              }`}
            >
              {label}
            </button>
          ))}
        </div>
        <span className="ml-auto hidden items-center gap-1 text-[10px] text-ink-500 sm:inline-flex">
          <ShieldCheck className="h-3 w-3 text-brand-400" />
          {canConfigure ? 'Configuration enabled for your role' : 'Read-only agent view'}
        </span>
      </div>

      {loadError && <ErrorBanner message={loadError} onRetry={onReload} />}
      {executionsError && (
        <ErrorBanner message={executionsError} onRetry={() => void loadExecutions()} />
      )}

      {isLoading && agents.length === 0 ? (
        <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
          {[0, 1, 2, 3].map((index) => (
            <SkeletonBlock key={index} className="h-40" />
          ))}
        </div>
      ) : agents.length === 0 ? (
        <EmptyState
          icon={Bot}
          title="No agents are registered"
          description="The backend agent registry returned no agents for this environment. Nothing has been simulated to fill the page."
          action={
            <button type="button" onClick={onReload} className="sp-btn-secondary text-xs">
              <RefreshCw className="h-3.5 w-3.5" /> Reload registry
            </button>
          }
        />
      ) : filtered.length === 0 ? (
        <EmptyState
          icon={Search}
          title="No agents match these filters"
          description="Try a different search term or status filter."
          action={
            <button
              type="button"
              onClick={() => {
                setQuery('');
                setFilter('all');
              }}
              className="sp-btn-secondary text-xs"
            >
              Reset filters
            </button>
          }
        />
      ) : (
        <div className="grid grid-cols-1 items-start gap-3 lg:grid-cols-2">
          {filtered.map((agent) => (
            <AgentCard
              key={agent.id}
              agent={agent}
              expanded={expandedId === agent.id}
              onToggle={() =>
                setExpandedId((current) => (current === agent.id ? null : agent.id))
              }
              request={request}
              canConfigure={canConfigure}
              canExecute={canExecute}
              executions={executions.filter(
                (execution) =>
                  execution.agent_id === agent.id || execution.requested_agent_id === agent.id,
              )}
              executionsLoading={executionsLoading}
              onUpdated={onAgentUpdated}
              onExecutionRecorded={() => void loadExecutions()}
            />
          ))}
        </div>
      )}

      <SectionCard
        title={
          <>
            <History className="h-4 w-4 text-brand-400" /> Execution history
          </>
        }
        description="Tenant-scoped execution metadata returned by the backend. No prompts or secrets are shown."
        actions={
          <button
            type="button"
            onClick={() => void loadExecutions()}
            disabled={executionsLoading}
            className="inline-flex items-center gap-1 text-[10px] font-medium text-brand-300 hover:text-brand-200 disabled:opacity-50"
          >
            {executionsLoading ? (
              <Loader2 className="h-3 w-3 animate-spin" />
            ) : (
              <RefreshCw className="h-3 w-3" />
            )}
            Reload
          </button>
        }
      >
        {executions.length === 0 ? (
          <p className="rounded-xl border border-dashed border-ink-700 px-3 py-6 text-center text-[11px] text-ink-500">
            {executionsLoading ? 'Loading execution history…' : 'No agent executions recorded yet.'}
          </p>
        ) : (
          <ul className="space-y-1.5">
            {executions.map((execution) => (
              <ExecutionRow key={execution.execution_id} execution={execution} />
            ))}
          </ul>
        )}
      </SectionCard>
    </div>
  );
};
