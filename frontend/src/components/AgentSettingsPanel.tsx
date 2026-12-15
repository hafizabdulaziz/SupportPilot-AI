import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  Loader2,
  RefreshCw,
  Save,
  ShieldCheck,
  Wrench,
  X,
} from 'lucide-react';
import type { AgentOut } from '../types';
import type { AuthorizedRequest } from '../services/n8nService';
import { AgentServiceError, updateAgentConfig } from '../services/agentService';

interface AgentSettingsPanelProps {
  open: boolean;
  agents: AgentOut[];
  isLoading: boolean;
  loadError: string | null;
  request: AuthorizedRequest;
  onClose: () => void;
  onAgentUpdated: (agent: AgentOut) => void;
  onReload: () => void;
}

interface AgentSettingsRowProps {
  agent: AgentOut;
  request: AuthorizedRequest;
  onUpdated: (agent: AgentOut) => void;
}

const AgentSettingsRow: React.FC<AgentSettingsRowProps> = ({ agent, request, onUpdated }) => {
  const [enabled, setEnabled] = useState(agent.enabled);
  const [handoffEnabled, setHandoffEnabled] = useState(agent.settings?.handoff_enabled ?? true);
  const [knowledgeEnabled, setKnowledgeEnabled] = useState(
    agent.settings?.knowledge_enabled ?? true,
  );
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    setEnabled(agent.enabled);
    setHandoffEnabled(agent.settings?.handoff_enabled ?? true);
    setKnowledgeEnabled(agent.settings?.knowledge_enabled ?? true);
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
    setIsSaving(true);
    setError(null);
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
    } catch (err: unknown) {
      setError(
        err instanceof AgentServiceError
          ? err.message
          : 'Could not update agent configuration.',
      );
    } finally {
      setIsSaving(false);
    }
  };

  return (
    <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 items-start gap-3">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-indigo-500/30 bg-indigo-600/20 text-indigo-400">
            <Bot className="h-4 w-4" />
          </div>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-sm font-semibold text-slate-100">{agent.name}</h3>
              <span className="rounded-md bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] text-slate-400">
                {agent.id} · v{agent.version}
              </span>
            </div>
            <p className="mt-1 text-xs leading-relaxed text-slate-400">{agent.description}</p>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {agent.tools.map((tool) => (
                <span
                  key={tool.name}
                  title={tool.description}
                  className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-950/60 px-2 py-0.5 text-[10px] text-slate-300"
                >
                  <Wrench className="h-2.5 w-2.5 text-indigo-400" />
                  {tool.name}
                </span>
              ))}
            </div>
          </div>
        </div>
        <span
          className={`inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[10px] font-medium ${
            agent.available
              ? 'border border-emerald-500/25 bg-emerald-500/10 text-emerald-400'
              : 'border border-slate-700 bg-slate-800/70 text-slate-400'
          }`}
        >
          <ShieldCheck className="h-3 w-3" />
          {agent.available ? 'Available' : 'Disabled'}
        </span>
      </div>

      <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
        <label className="flex cursor-pointer items-center justify-between gap-3 rounded-xl border border-slate-800 bg-slate-950/50 px-3 py-2.5">
          <span className="text-xs text-slate-300">
            Enable for this company
            <span className="block text-[10px] text-slate-500">
              Only affects the currently selected company.
            </span>
          </span>
          <input
            type="checkbox"
            checked={enabled}
            disabled={isSaving}
            onChange={(event) => {
              setEnabled(event.target.checked);
              setSaved(false);
            }}
            className="h-4 w-4 accent-indigo-600"
            aria-label={`Enable ${agent.name}`}
          />
        </label>
        <label className="flex cursor-pointer items-center justify-between gap-3 rounded-xl border border-slate-800 bg-slate-950/50 px-3 py-2.5">
          <span className="text-xs text-slate-300">
            Allow controlled fallback
            <span className="block text-[10px] text-slate-500">
              Hand off to Customer Support if this agent fails.
            </span>
          </span>
          <input
            type="checkbox"
            checked={handoffEnabled}
            disabled={isSaving}
            onChange={(event) => {
              setHandoffEnabled(event.target.checked);
              setSaved(false);
            }}
            className="h-4 w-4 accent-indigo-600"
            aria-label={`Allow fallback for ${agent.name}`}
          />
        </label>
        <label className="flex cursor-pointer items-center justify-between gap-3 rounded-xl border border-slate-800 bg-slate-950/50 px-3 py-2.5">
          <span className="text-xs text-slate-300">
            Use company knowledge base
            <span className="block text-[10px] text-slate-500">
              Append cited guidance from tenant documents; live tools stay authoritative.
            </span>
          </span>
          <input
            type="checkbox"
            checked={knowledgeEnabled}
            disabled={isSaving}
            onChange={(event) => {
              setKnowledgeEnabled(event.target.checked);
              setSaved(false);
            }}
            className="h-4 w-4 accent-indigo-600"
            aria-label={`Use knowledge base for ${agent.name}`}
          />
        </label>
      </div>

      <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
        <div className="min-h-4 text-[11px]">
          {error && (
            <span role="alert" className="inline-flex items-center gap-1 text-rose-300">
              <AlertTriangle className="h-3 w-3" />
              {error}
            </span>
          )}
          {!error && saved && (
            <span className="inline-flex items-center gap-1 text-emerald-400">
              <CheckCircle2 className="h-3 w-3" />
              Configuration saved.
            </span>
          )}
        </div>
        <button
          type="button"
          onClick={() => void handleSave()}
          disabled={isSaving || !dirty}
          className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-500/40 bg-indigo-600/20 px-3 py-1.5 text-xs font-medium text-indigo-200 transition-colors hover:bg-indigo-600/30 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {isSaving ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
          ) : (
            <Save className="h-3.5 w-3.5" />
          )}
          Save changes
        </button>
      </div>
    </div>
  );
};

export const AgentSettingsPanel: React.FC<AgentSettingsPanelProps> = ({
  open,
  agents,
  isLoading,
  loadError,
  request,
  onClose,
  onAgentUpdated,
  onReload,
}) => {
  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/80 p-4 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-label="Agent configuration"
    >
      <div className="flex max-h-[88vh] w-full max-w-3xl flex-col overflow-hidden rounded-2xl border border-slate-800 bg-slate-950 shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-800 bg-slate-900/80 px-5 py-4">
          <div>
            <h2 className="text-sm font-semibold text-slate-100">Agent Configuration</h2>
            <p className="mt-0.5 text-[11px] text-slate-400">
              Enable or disable agents for the current company. Changes are audited and tenant-scoped.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-2 text-slate-400 transition-colors hover:bg-slate-800 hover:text-slate-200"
            title="Close agent configuration"
            aria-label="Close agent configuration"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex-1 space-y-3 overflow-y-auto p-5">
          {isLoading && (
            <div className="flex flex-col items-center justify-center gap-2 py-12 text-slate-400">
              <Loader2 className="h-5 w-5 animate-spin text-indigo-400" />
              <span className="text-xs">Loading agents...</span>
            </div>
          )}

          {!isLoading && loadError && (
            <div className="flex flex-col items-center justify-center gap-3 rounded-xl border border-rose-500/30 bg-rose-500/10 p-6 text-center">
              <AlertTriangle className="h-5 w-5 text-rose-400" />
              <p className="text-xs text-rose-200">{loadError}</p>
              <button
                type="button"
                onClick={onReload}
                className="inline-flex items-center gap-1.5 rounded-lg border border-rose-500/40 bg-rose-600/20 px-3 py-1.5 text-xs font-medium text-rose-200 hover:bg-rose-600/30"
              >
                <RefreshCw className="h-3.5 w-3.5" />
                Try again
              </button>
            </div>
          )}

          {!isLoading && !loadError && agents.length === 0 && (
            <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-8 text-center">
              <Bot className="mx-auto mb-2 h-6 w-6 text-slate-500" />
              <p className="text-xs text-slate-400">No agents are registered yet.</p>
            </div>
          )}

          {!isLoading &&
            !loadError &&
            agents.map((agent) => (
              <AgentSettingsRow
                key={agent.id}
                agent={agent}
                request={request}
                onUpdated={onAgentUpdated}
              />
            ))}
        </div>
      </div>
    </div>
  );
};
