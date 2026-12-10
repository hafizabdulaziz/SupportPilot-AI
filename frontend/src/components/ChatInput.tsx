import React, { useState, useRef, useEffect } from 'react';
import { Send, AlertCircle } from 'lucide-react';

interface ChatInputProps {
  onSendMessage: (text: string) => void;
  isLoading: boolean;
}

export const ChatInput: React.FC<ChatInputProps> = ({ onSendMessage, isLoading }) => {
  const [input, setInput] = useState('');
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  const webhookUrl = import.meta.env.VITE_N8N_WEBHOOK_URL;
  const isWebhookConfigured = webhookUrl && webhookUrl.trim() !== '' && !webhookUrl.includes('your-n8n-webhook-url');

  useEffect(() => {
    if (textareaRef.current) {
      textareaRef.current.style.height = 'auto';
      textareaRef.current.style.height = `${Math.min(textareaRef.current.scrollHeight, 160)}px`;
    }
  }, [input]);

  const handleSend = () => {
    if (!input.trim() || isLoading) return;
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
        {/* Development configuration warning banner if webhook is not configured */}
        {!isWebhookConfigured && (
          <div className="flex items-center gap-2.5 rounded-xl border border-amber-500/30 bg-amber-500/10 px-4 py-2.5 text-xs text-amber-300 shadow-sm">
            <AlertCircle className="h-4 w-4 shrink-0 text-amber-400" />
            <div>
              <span className="font-semibold">Development Notice:</span> Webhook URL (<code className="font-mono bg-amber-500/20 px-1 py-0.5 rounded">VITE_N8N_WEBHOOK_URL</code>) is not configured in <code className="font-mono bg-amber-500/20 px-1 py-0.5 rounded">frontend/.env</code>. Messages will trigger a development notice until connected to your n8n workflow.
            </div>
          </div>
        )}

        {/* Input Form Box */}
        <div className="relative flex items-end rounded-2xl border border-slate-700/80 bg-slate-900/90 shadow-lg focus-within:border-indigo-500/80 focus-within:ring-2 focus-within:ring-indigo-500/20 transition-all">
          <textarea
            ref={textareaRef}
            rows={1}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Type your support inquiry (e.g., Where is my order #ORD-1001?)..."
            className="w-full resize-none bg-transparent px-4 py-3.5 text-sm text-slate-100 placeholder-slate-400 focus:outline-none max-h-40"
            disabled={isLoading && false} // Allow typing or queueing
          />
          <div className="p-2 shrink-0">
            <button
              onClick={handleSend}
              disabled={!input.trim() || isLoading}
              className={`flex h-10 w-10 items-center justify-center rounded-xl transition-all ${
                input.trim() && !isLoading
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
          <span>NexusSupport AI Agent V1</span>
        </div>
      </div>
    </div>
  );
};
