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
    <div className="border-t border-ink-800 bg-ink-950/80 backdrop-blur-md p-4">
      <div className="mx-auto max-w-4xl space-y-3">
        {/* Input Form Box */}
        <div className="relative flex items-end rounded-2xl border border-ink-700/80 bg-ink-900/90 shadow-lg focus-within:border-brand-400/80 focus-within:ring-2 focus-within:ring-brand-400/20 transition-all">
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
            className="w-full resize-none bg-transparent px-4 py-3.5 text-sm text-ink-100 placeholder-ink-400 focus:outline-none max-h-40 disabled:cursor-not-allowed disabled:opacity-60"
            disabled={disabled}
          />
          <div className="p-2 shrink-0">
            <button
              onClick={handleSend}
              disabled={!input.trim() || isLoading || disabled}
              className={`flex h-10 w-10 items-center justify-center rounded-xl transition-all ${
                input.trim() && !isLoading && !disabled
                  ? 'bg-brand-500 text-white shadow-md shadow-brand-500/30 hover:bg-brand-400 active:scale-95'
                  : 'bg-ink-800 text-ink-600 cursor-not-allowed'
              }`}
              title="Send message (Enter)"
            >
              <Send className="h-4 w-4" />
            </button>
          </div>
        </div>

        <div className="flex items-center justify-between px-1 text-[11px] text-ink-400">
          <span>Press <kbd className="rounded bg-ink-800 px-1.5 py-0.5 font-mono text-ink-300">Enter</kbd> to send, <kbd className="rounded bg-ink-800 px-1.5 py-0.5 font-mono text-ink-300">Shift + Enter</kbd> for new line.</span>
          <span>SupportPilot AI Agent Platform</span>
        </div>
      </div>
    </div>
  );
};
