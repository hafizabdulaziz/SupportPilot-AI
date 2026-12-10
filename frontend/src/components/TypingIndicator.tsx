import React from 'react';
import { Bot } from 'lucide-react';

export const TypingIndicator: React.FC = () => {
  return (
    <div className="flex w-full gap-4 px-4 py-6 bg-slate-900/80 border-b border-slate-800/60">
      <div className="mx-auto flex max-w-4xl w-full gap-4 items-start">
        {/* Avatar */}
        <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl shadow-md bg-gradient-to-br from-slate-800 to-slate-900 border border-indigo-500/30 text-indigo-400">
          <Bot className="h-5 w-5" />
        </div>

        {/* Message Content */}
        <div className="flex-1 space-y-2 overflow-hidden">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-300">
              NexusSupport AI
            </span>
            <span className="text-[11px] text-slate-400">
              Thinking...
            </span>
          </div>

          {/* Text Bubble with Animated Dots */}
          <div className="inline-flex items-center gap-3 text-sm leading-relaxed rounded-2xl px-4 py-3 bg-slate-800/80 border border-slate-700/60 text-slate-100 shadow-sm">
            <span className="text-slate-300 text-xs font-medium">NexusSupport AI is thinking</span>
            <div className="flex items-center gap-1.5 motion-reduce:animate-none">
              <div className="h-2 w-2 rounded-full bg-indigo-400 animate-bounce [animation-delay:-0.3s]"></div>
              <div className="h-2 w-2 rounded-full bg-indigo-400 animate-bounce [animation-delay:-0.15s]"></div>
              <div className="h-2 w-2 rounded-full bg-indigo-400 animate-bounce"></div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
