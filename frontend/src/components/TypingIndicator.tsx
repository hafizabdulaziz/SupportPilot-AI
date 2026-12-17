import React from 'react';
import { Bot } from 'lucide-react';

export const TypingIndicator: React.FC = () => {
  return (
    <div className="flex w-full gap-4 px-4 py-6 bg-ink-900/80 border-b border-ink-800/60">
      <div className="mx-auto flex max-w-4xl w-full gap-4 items-start">
        {/* Avatar */}
        <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl shadow-md bg-gradient-to-br from-ink-800 to-ink-900 border border-brand-400/30 text-brand-300">
          <Bot className="h-5 w-5" />
        </div>

        {/* Message Content */}
        <div className="flex-1 space-y-2 overflow-hidden">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-ink-300">
              SupportPilot Agent
            </span>
            <span className="text-[11px] text-ink-400">
              Thinking...
            </span>
          </div>

          {/* Text Bubble with Animated Dots */}
          <div className="inline-flex items-center gap-3 text-sm leading-relaxed rounded-2xl px-4 py-3 bg-ink-800/80 border border-ink-700/60 text-ink-100 shadow-sm">
            <span className="text-ink-300 text-xs font-medium">SupportPilot Agent is thinking</span>
            <div className="flex items-center gap-1.5">
              <div className="h-2 w-2 rounded-full bg-brand-300 animate-bounce [animation-delay:-0.3s] motion-reduce:animate-none"></div>
              <div className="h-2 w-2 rounded-full bg-brand-300 animate-bounce [animation-delay:-0.15s] motion-reduce:animate-none"></div>
              <div className="h-2 w-2 rounded-full bg-brand-300 animate-bounce motion-reduce:animate-none"></div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
