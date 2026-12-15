import React from 'react';
import { User, Bot, AlertTriangle, RotateCw, Clock, Wrench, FileText } from 'lucide-react';
import { Message } from '../types';

interface MessageBubbleProps {
  message: Message;
  onRetry?: (messageId: string) => void;
}

export const MessageBubble: React.FC<MessageBubbleProps> = ({ message, onRetry }) => {
  const isUser = message.sender === 'user';

  return (
    <div className={`flex w-full gap-4 px-4 py-6 ${isUser ? 'bg-slate-900/40' : 'bg-slate-900/80'} border-b border-slate-800/60`}>
      <div className="mx-auto flex max-w-4xl w-full gap-4 items-start">
        {/* Avatar */}
        <div
          className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-xl shadow-md ${
            isUser
              ? 'bg-gradient-to-br from-indigo-500 to-indigo-700 text-white'
              : 'bg-gradient-to-br from-slate-800 to-slate-900 border border-indigo-500/30 text-indigo-400'
          }`}
        >
          {isUser ? <User className="h-4 w-4" /> : <Bot className="h-5 w-5" />}
        </div>

        {/* Message Content */}
        <div className="flex-1 space-y-2 overflow-hidden">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-300">
              {isUser ? 'You' : 'SupportPilot AI'}
            </span>
            <span className="text-[11px] text-slate-400">
              {new Date(message.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
            </span>
          </div>

          {/* Text Bubble */}
          <div
            className={`text-sm leading-relaxed rounded-2xl p-4 ${
              isUser
                ? 'bg-indigo-600 text-white shadow-lg shadow-indigo-600/10'
                : 'bg-slate-800/80 border border-slate-700/60 text-slate-100 shadow-sm'
            }`}
          >
            <div className="whitespace-pre-wrap break-words">{message.text}</div>
          </div>

          {/* Metadata / Agent / Category / Human Review Badges */}
          {!isUser &&
            (message.category ||
              message.requiresHumanReview ||
              message.agentId ||
              (message.toolsUsed && message.toolsUsed.length > 0) ||
              message.fallbackUsed) && (
              <div className="flex flex-wrap items-center gap-2 pt-1">
                {message.agentId && (
                  <span
                    className="inline-flex items-center gap-1.5 rounded-lg bg-slate-800/80 border border-slate-700/70 px-2.5 py-1 text-[11px] font-medium text-slate-300"
                    title={message.executionId ? `Execution ${message.executionId}` : undefined}
                  >
                    <Bot className="h-3.5 w-3.5 text-indigo-400" />
                    Agent: {message.agentName || message.agentId}
                  </span>
                )}
                {message.category && (
                  <span className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-500/10 border border-indigo-500/20 px-2.5 py-1 text-[11px] font-medium text-indigo-300">
                    <span className="h-1.5 w-1.5 rounded-full bg-indigo-400" />
                    Category: {message.category}
                  </span>
                )}
                {message.toolsUsed && message.toolsUsed.length > 0 && (
                  <span className="inline-flex items-center gap-1.5 rounded-lg bg-slate-800/80 border border-slate-700/70 px-2.5 py-1 text-[11px] font-medium text-slate-400">
                    <Wrench className="h-3 w-3 text-indigo-400" />
                    Tools: {message.toolsUsed.join(', ')}
                  </span>
                )}
                {message.fallbackUsed && (
                  <span className="inline-flex items-center gap-1.5 rounded-lg bg-slate-800/80 border border-slate-700/70 px-2.5 py-1 text-[11px] font-medium text-slate-400">
                    Fallback routing used
                  </span>
                )}
                {message.requiresHumanReview && (
                  <span className="inline-flex items-center gap-1.5 rounded-lg bg-amber-500/10 border border-amber-500/20 px-2.5 py-1 text-[11px] font-medium text-amber-300">
                    <AlertTriangle className="h-3.5 w-3.5 text-amber-400" />
                    Forwarded to Human Support Team
                  </span>
                )}
              </div>
            )}

          {/* Cited knowledge sources (untrusted reference guidance) */}
          {!isUser && message.sources && message.sources.length > 0 && (
            <div className="rounded-xl border border-indigo-500/20 bg-indigo-500/5 p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-indigo-200">
                  <FileText className="h-3.5 w-3.5" />
                  Knowledge sources
                </span>
                <span className="text-[10px] text-slate-400">
                  Company guidance, not live order or account data
                </span>
              </div>
              <div className="mt-2 space-y-2">
                {message.sources.map((source, index) => (
                  <div
                    key={`${source.document_id}-${source.chunk_index}-${index}`}
                    className="rounded-lg border border-slate-700/60 bg-slate-900/60 px-2.5 py-2"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-[11px] font-medium text-slate-200">
                        Source {index + 1}: {source.filename}
                      </span>
                      <span className="rounded-full border border-slate-700 bg-slate-950/60 px-1.5 py-0.5 font-mono text-[9px] text-slate-400">
                        score {Number(source.score).toFixed(3)}
                      </span>
                    </div>
                    <p className="mt-0.5 text-[10px] text-slate-500">
                      {source.knowledge_base_name}
                      {source.page_number ? ` · page ${source.page_number}` : ''}
                      {source.section ? ` · section ${source.section}` : ''}
                      {` · chunk ${source.chunk_index}`}
                    </p>
                    <p className="mt-1 text-[11px] leading-relaxed text-slate-300">
                      {source.snippet}
                    </p>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Status & Error Handling */}
          {message.status === 'sending' && (
            <div className="flex items-center gap-1.5 text-xs text-slate-400 pt-1">
              <Clock className="h-3.5 w-3.5 animate-spin text-indigo-400" />
              <span>Processing with support agent...</span>
            </div>
          )}

          {message.status === 'error' && (
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 rounded-xl border border-rose-500/30 bg-rose-500/10 p-3 mt-2 text-xs text-rose-300">
              <div className="flex items-center gap-2">
                <AlertTriangle className="h-4 w-4 shrink-0 text-rose-400" />
                <span>{message.text}</span>
              </div>
              {onRetry && (
                <button
                  onClick={() => onRetry(message.id)}
                  className="flex items-center gap-1.5 self-start sm:self-auto rounded-lg bg-rose-600 px-3 py-1.5 font-medium text-white shadow hover:bg-rose-500 transition-all"
                >
                  <RotateCw className="h-3.5 w-3.5" />
                  <span>Retry Request</span>
                </button>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
