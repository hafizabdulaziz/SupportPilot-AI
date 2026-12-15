import React, { useState, useRef, useEffect } from 'react';
import { Send } from 'lucide-react';

interface ChatInputProps {
  onSendMessage: (text: string) => void;
  isLoading: boolean;
  disabled?: boolean;
}

export const ChatInput: React.FC<ChatInputProps> = ({ onSendMessage, isLoading, disabled = false }) => {
  const [input, setInput] = useState('');
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    if (textareaRef.current) {
      textareaRef.current.style.height = 'auto';
      textareaRef.current.style.height = `${Math.min(textareaRef.current.scrollHeight, 160)}px`;
    }
  }, [input]);

  const handleSend = () => {
    if (!input.trim() || isLoading || disabled) return;
    onSendMessage(input.trim());
    setInput('');
    if (textareaRef.current) {
      textareaRef.current.style.height = 'auto';
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  return (
    <div className="border-t border-slate-800 bg-slate-950/80 backdrop-blur-md p-4">
      <div className="mx-auto max-w-4xl space-y-3">
        {/* Input Form Box */}
        <div className="relative flex items-end rounded-2xl border border-slate-700/80 bg-slate-900/90 shadow-lg focus-within:border-indigo-500/80 focus-within:ring-2 focus-within:ring-indigo-500/20 transition-all">
          <textarea
            ref={textareaRef}
            rows={1}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder={
              disabled
                ? 'Read-only access: agent execution is disabled for your role.'
                : 'Type your support inquiry (e.g., Where is my order #ORD-1001?)...'
            }
            className="w-full resize-none bg-transparent px-4 py-3.5 text-sm text-slate-100 placeholder-slate-400 focus:outline-none max-h-40 disabled:cursor-not-allowed disabled:opacity-60"
            disabled={disabled}
          />
          <div className="p-2 shrink-0">
            <button
              onClick={handleSend}
              disabled={!input.trim() || isLoading || disabled}
              className={`flex h-10 w-10 items-center justify-center rounded-xl transition-all ${
                input.trim() && !isLoading && !disabled
                  ? 'bg-indigo-600 text-white shadow-md shadow-indigo-600/30 hover:bg-indigo-500 active:scale-95'
                  : 'bg-slate-800 text-slate-600 cursor-not-allowed'
              }`}
              title="Send message (Enter)"
            >
              <Send className="h-4 w-4" />
            </button>
          </div>
        </div>

        <div className="flex items-center justify-between px-1 text-[11px] text-slate-400">
          <span>Press <kbd className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-slate-300">Enter</kbd> to send, <kbd className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-slate-300">Shift + Enter</kbd> for new line.</span>
          <span>SupportPilot AI Agent Platform</span>
        </div>
      </div>
    </div>
  );
};
