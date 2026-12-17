import React, { useRef, useEffect } from 'react';
import { BookOpen, Bot, Menu, Settings, ShieldCheck, Wrench } from 'lucide-react';
import { AgentOut, Conversation } from '../types';
import { WelcomeScreen } from './WelcomeScreen';
import { MessageBubble } from './MessageBubble';
import { ChatInput } from './ChatInput';
import { TypingIndicator } from './TypingIndicator';

interface ChatAreaProps {
  activeConversation: Conversation | null;
  onSendMessage: (text: string) => void;
  onSelectPrompt: (promptText: string) => void;
  onRetryMessage: (messageId: string) => void;
  isLoading: boolean;
  onOpenSidebar: () => void;
  agents: AgentOut[];
  agentsLoading: boolean;
  agentsError: string | null;
  selectedAgentId: string | null;
  onSelectAgent: (agentId: string | null) => void;
  canConfigureAgents: boolean;
  onOpenAgentSettings: () => void;
  canExecute: boolean;
  canOpenKnowledge: boolean;
  onOpenKnowledgeBase: () => void;
  canManageKnowledge: boolean;
  canOpenAutomation: boolean;
  onOpenAutomation: () => void;
}

export const ChatArea: React.FC<ChatAreaProps> = ({
  activeConversation,
  onSendMessage,
  onSelectPrompt,
  onRetryMessage,
  isLoading,
  onOpenSidebar,
  agents,
  agentsLoading,
  agentsError,
  selectedAgentId,
  onSelectAgent,
  canConfigureAgents,
  onOpenAgentSettings,
  canExecute,
  canOpenKnowledge,
  onOpenKnowledgeBase,
  canManageKnowledge,
  canOpenAutomation,
  onOpenAutomation,
}) => {
  const messagesEndRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [activeConversation?.messages]);

  const messages = activeConversation?.messages || [];
  const availableAgents = agents.filter((agent) => agent.available);

  return (
    <div className="relative flex h-full min-w-0 flex-1 flex-col overflow-hidden bg-ink-950/40">
      {/* Module toolbar */}
      <header className="z-10 flex min-h-14 shrink-0 flex-wrap items-center justify-between gap-2 border-b border-ink-800/80 bg-ink-900/50 px-3 py-2 backdrop-blur-md sm:px-4">
        <div className="flex min-w-0 items-center gap-2">
          <button
            onClick={onOpenSidebar}
            className="rounded-lg p-2 text-ink-400 hover:bg-ink-800 hover:text-ink-100 xl:hidden"
            title="Open conversations"
            aria-label="Open conversations"
          >
            <Menu className="h-5 w-5" />
          </button>
          <div className="min-w-0">
            <h2 className="truncate text-sm font-semibold text-ink-100">
              {activeConversation ? activeConversation.title : 'New Support Chat'}
            </h2>
            <p className="truncate text-[10px] text-ink-500">
              Support Workspace · authenticated agent runtime
            </p>
          </div>
        </div>

        {/* Agent selector, configuration and connection status */}
        <div className="flex flex-wrap items-center justify-end gap-2">
          <label className="flex items-center gap-1.5 text-[11px] text-ink-400">
            <Bot className="hidden h-3.5 w-3.5 text-brand-300 sm:block" />
            <span className="sr-only">Support agent</span>
            <select
              value={selectedAgentId ?? ''}
              onChange={(event) => onSelectAgent(event.target.value || null)}
              disabled={agentsLoading || availableAgents.length === 0}
              aria-label="Select support agent"
              title={agentsError || 'Choose automatic routing or a specific agent'}
              className="max-w-44 rounded-lg border border-ink-700 bg-ink-950/70 px-2 py-1.5 text-xs text-ink-100 outline-none focus:border-brand-400 disabled:opacity-60"
            >
              <option value="">
                {agentsLoading ? 'Loading agents...' : 'Auto routing'}
              </option>
              {availableAgents.map((agent) => (
                <option key={agent.id} value={agent.id}>
                  {agent.name}
                </option>
              ))}
            </select>
          </label>

          {canOpenKnowledge && (
            <button
              type="button"
              onClick={onOpenKnowledgeBase}
              className="inline-flex items-center gap-1.5 rounded-lg border border-ink-700 bg-ink-800/40 px-2.5 py-1.5 text-xs font-medium text-ink-300 transition-colors hover:border-emerald-500/40 hover:text-emerald-300"
              title={
                canManageKnowledge
                  ? 'Manage knowledge bases and test retrieval'
                  : 'Browse knowledge bases and test retrieval (read-only)'
              }
            >
              <BookOpen className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">Knowledge</span>
            </button>
          )}

          {canOpenAutomation && (
            <button
              type="button"
              onClick={onOpenAutomation}
              className="inline-flex items-center gap-1.5 rounded-lg border border-ink-700 bg-ink-800/40 px-2.5 py-1.5 text-xs font-medium text-ink-300 transition-colors hover:border-amber-500/40 hover:text-amber-300"
              title="Manage integrations, workflows, approvals and execution history"
            >
              <Wrench className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">Automation</span>
            </button>
          )}

          {canConfigureAgents && (
            <button
              type="button"
              onClick={onOpenAgentSettings}
              className="inline-flex items-center gap-1.5 rounded-lg border border-ink-700 bg-ink-800/40 px-2.5 py-1.5 text-xs font-medium text-ink-300 transition-colors hover:border-brand-400/40 hover:text-brand-200"
              title="Configure agents for this company"
            >
              <Settings className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">Agents</span>
            </button>
          )}

          <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-500/10 border border-emerald-500/25 px-3 py-1 text-xs font-medium text-emerald-400 shadow-sm">
            <ShieldCheck className="h-3 w-3" />
            <span className="hidden sm:inline">Secure Gateway</span>
          </span>
        </div>
      </header>

      {/* Main Chat Content Area */}
      <div className="flex-1 overflow-y-auto flex flex-col">
        {messages.length === 0 ? (
          <WelcomeScreen onSelectPrompt={onSelectPrompt} />
        ) : (
          <div className="flex-1 pb-4">
            {messages.map((message) => (
              <MessageBubble
                key={message.id}
                message={message}
                onRetry={onRetryMessage}
              />
            ))}
            {isLoading && <TypingIndicator />}
            <div ref={messagesEndRef} />
          </div>
        )}
      </div>

      {!canExecute && (
        <div className="border-t border-amber-500/20 bg-amber-500/10 px-4 py-2 text-center text-[11px] text-amber-200">
          Your role has read-only access. Agent execution is disabled for this account.
        </div>
      )}

      {/* Chat Input Bar */}
      <ChatInput onSendMessage={onSendMessage} isLoading={isLoading} disabled={!canExecute} />
    </div>
  );
};
