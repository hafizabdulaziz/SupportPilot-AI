import React, { useMemo, useState } from 'react';
import {
  AlertTriangle,
  Loader2,
  MessageSquare,
  Plus,
  RefreshCw,
  Search,
  Trash2,
  X,
} from 'lucide-react';
import { Conversation } from '../types';

interface SidebarProps {
  conversations: Conversation[];
  activeConversationId: string | null;
  onSelectConversation: (id: string) => void;
  onNewConversation: () => void;
  onDeleteConversation: (id: string, e: React.MouseEvent) => void;
  onClearAll: () => void;
  isOpen: boolean;
  onClose: () => void;
  isLoading?: boolean;
  error?: string | null;
  onRetry?: () => void;
}

/** Secondary conversation rail inside the Support Workspace. */
export const Sidebar: React.FC<SidebarProps> = ({
  conversations,
  activeConversationId,
  onSelectConversation,
  onNewConversation,
  onDeleteConversation,
  onClearAll,
  isOpen,
  onClose,
  isLoading = false,
  error = null,
  onRetry,
}) => {
  const [query, setQuery] = useState('');
  const filtered = useMemo(() => {
    const value = query.trim().toLowerCase();
    if (!value) return conversations;
    return conversations.filter((conversation) =>
      conversation.title.toLowerCase().includes(value),
    );
  }, [conversations, query]);

  return (
    <>
      {isOpen && (
        <div
          onClick={onClose}
          className="fixed inset-0 z-40 bg-ink-950/80 backdrop-blur-sm xl:hidden"
          aria-hidden="true"
        />
      )}

      <aside
        aria-label="Conversation history"
        className={`fixed inset-y-0 left-0 z-50 flex w-[290px] flex-col border-r border-ink-800/80 bg-ink-900 transition-transform duration-300 ease-in-out xl:static xl:z-auto xl:translate-x-0 ${
          isOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="flex h-14 shrink-0 items-center justify-between border-b border-ink-800/70 px-3.5">
          <div className="flex items-center gap-2">
            <MessageSquare className="h-4 w-4 text-brand-400" />
            <h2 className="text-xs font-semibold text-ink-100">Conversations</h2>
            <span className="rounded-full border border-ink-700 bg-ink-950 px-1.5 py-0.5 font-mono text-[9px] text-ink-500">
              {conversations.length}
            </span>
          </div>
          <button
            onClick={onClose}
            className="rounded-lg p-1.5 text-ink-400 hover:bg-ink-800 hover:text-ink-100 xl:hidden"
            title="Close conversations"
            aria-label="Close conversations"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="space-y-2 p-3">
          <button
            onClick={() => {
              onNewConversation();
              onClose();
            }}
            className="sp-btn-primary w-full py-2 text-xs"
          >
            <Plus className="h-3.5 w-3.5" />
            New conversation
          </button>
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3 w-3 -translate-y-1/2 text-ink-500" />
            <input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Filter conversations…"
              aria-label="Filter conversations"
              className="sp-input py-1.5 pl-8 text-[11px]"
            />
          </div>
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto px-2 pb-2 sp-scroll">
          {error && (
            <div
              role="alert"
              className="m-1 rounded-xl border border-danger/25 bg-danger/10 px-2.5 py-2 text-[10px] text-rose-200"
            >
              <div className="flex items-start gap-1.5">
                <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0" />
                <span className="min-w-0 flex-1">{error}</span>
              </div>
              {onRetry && (
                <button
                  type="button"
                  onClick={onRetry}
                  className="mt-1.5 inline-flex items-center gap-1 rounded-md border border-danger/30 px-1.5 py-0.5 text-[9px] font-medium hover:bg-danger/10"
                >
                  <RefreshCw className="h-2.5 w-2.5" /> Retry
                </button>
              )}
            </div>
          )}
          {isLoading && conversations.length === 0 ? (
            <div className="flex items-center justify-center gap-2 px-4 py-10 text-[10px] text-ink-500">
              <Loader2 className="h-3.5 w-3.5 animate-spin text-brand-400" />
              Loading conversations…
            </div>
          ) : conversations.length === 0 ? (
            <div className="flex flex-col items-center justify-center px-4 py-10 text-center">
              <div className="mb-2 rounded-full bg-ink-800/60 p-2.5 text-ink-500">
                <MessageSquare className="h-5 w-5" />
              </div>
              <p className="text-xs font-medium text-ink-400">No conversations yet</p>
              <p className="mt-1 text-[10px] leading-relaxed text-ink-500">
                Start a conversation to ask about orders, deliveries, refunds or product questions.
              </p>
            </div>
          ) : filtered.length === 0 ? (
            <p className="px-3 py-6 text-center text-[10px] text-ink-500">
              No conversation matches “{query}”.
            </p>
          ) : (
            <ul className="space-y-0.5">
              {filtered.map((conv) => {
                const isActive = conv.id === activeConversationId;
                return (
                  <li key={conv.id}>
                    <div
                      className={`group relative flex items-center gap-0.5 rounded-xl border px-1 py-1 text-xs transition-colors ${
                        isActive
                          ? 'border-brand-500/25 bg-brand-500/10 font-medium text-ink-100'
                          : 'border-transparent text-ink-300 hover:bg-ink-800/60 hover:text-ink-100'
                      }`}
                    >
                      <button
                        type="button"
                        onClick={() => {
                          onSelectConversation(conv.id);
                          onClose();
                        }}
                        aria-current={isActive ? 'true' : undefined}
                        className="flex min-w-0 flex-1 items-center gap-2 rounded-lg px-1.5 py-1 text-left outline-none focus-visible:ring-2 focus-visible:ring-brand-400/60"
                      >
                        <MessageSquare
                          className={`h-3.5 w-3.5 shrink-0 ${
                            isActive ? 'text-brand-400' : 'text-ink-500'
                          }`}
                        />
                        <span className="min-w-0 flex-1 truncate">{conv.title}</span>
                      </button>
                      <button
                        type="button"
                        onClick={(event) => onDeleteConversation(conv.id, event)}
                        className="shrink-0 rounded-lg p-1 text-ink-500 opacity-0 transition-all hover:bg-ink-700 hover:text-rose-300 focus:opacity-100 focus-visible:ring-2 focus-visible:ring-brand-400/60 group-hover:opacity-100"
                        title="Delete conversation"
                        aria-label={`Delete ${conv.title}`}
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </div>

        {conversations.length > 0 && (
          <div className="shrink-0 border-t border-ink-800/70 p-3">
            <button
              onClick={onClearAll}
              className="flex w-full items-center justify-center gap-1.5 rounded-xl border border-ink-800 bg-ink-950/40 px-3 py-1.5 text-[10px] font-medium text-ink-400 transition-colors hover:border-danger/30 hover:bg-danger/10 hover:text-rose-300"
            >
              <Trash2 className="h-3 w-3" />
              Clear conversation history
            </button>
          </div>
        )}
      </aside>
    </>
  );
};
