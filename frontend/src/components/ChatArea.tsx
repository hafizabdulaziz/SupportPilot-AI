import React, { useRef, useEffect } from 'react';
import { Menu, Wifi, WifiOff, ShieldAlert } from 'lucide-react';
import { Conversation, Message } from '../types';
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
}

export const ChatArea: React.FC<ChatAreaProps> = ({
  activeConversation,
  onSendMessage,
  onSelectPrompt,
  onRetryMessage,
  isLoading,
  onOpenSidebar,
}) => {
  const messagesEndRef = useRef<HTMLDivElement>(null);

  const webhookUrl = import.meta.env.VITE_N8N_WEBHOOK_URL;
  const isWebhookConfigured = webhookUrl && webhookUrl.trim() !== '' && !webhookUrl.includes('your-n8n-webhook-url');

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [activeConversation?.messages]);

  const messages = activeConversation?.messages || [];

  return (
    <div className="flex flex-1 flex-col h-full bg-slate-950 overflow-hidden relative">
      {/* Top Header */}
      <header className="flex h-16 items-center justify-between border-b border-slate-800 bg-slate-900/80 backdrop-blur-md px-4 lg:px-6 z-10 shrink-0">
        <div className="flex items-center gap-3 truncate">
          <button
            onClick={onOpenSidebar}
            className="rounded-lg p-2 text-slate-400 hover:bg-slate-800 hover:text-slate-200 lg:hidden"
            title="Open sidebar"
          >
            <Menu className="h-5 w-5" />
          </button>
          <div className="truncate">
            <h2 className="text-sm font-semibold text-slate-100 truncate">
              {activeConversation ? activeConversation.title : 'New Support Chat'}
            </h2>
            <p className="text-xs text-slate-400">
              AI Customer Support Assistant • v1.0
            </p>
          </div>
        </div>

        {/* Connection status badge */}
        <div className="flex items-center gap-2">
          {isWebhookConfigured ? (
            <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-500/10 border border-emerald-500/25 px-3 py-1 text-xs font-medium text-emerald-400 shadow-sm">
              <Wifi className="h-3 w-3" />
              <span className="hidden sm:inline">Webhook Connected</span>
            </span>
          ) : (
            <span className="inline-flex items-center gap-1.5 rounded-full bg-amber-500/10 border border-amber-500/25 px-3 py-1 text-xs font-medium text-amber-400 shadow-sm">
              <WifiOff className="h-3 w-3" />
              <span className="hidden sm:inline">Webhook Unconfigured</span>
            </span>
          )}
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

      {/* Chat Input Bar */}
      <ChatInput onSendMessage={onSendMessage} isLoading={isLoading} />
    </div>
  );
};
