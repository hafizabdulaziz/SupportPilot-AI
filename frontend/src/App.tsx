import React, { useState, useEffect } from 'react';
import { Sidebar } from './components/Sidebar';
import { ChatArea } from './components/ChatArea';
import { AuthBar } from './components/AuthBar';
import { AuthProvider } from './auth/AuthContext.tsx';
import { ProtectedRoute } from './auth/ProtectedRoute.tsx';
import { Conversation, Message, WebhookRequestPayload } from './types';
import { sendSupportMessage, N8NServiceError } from './services/n8nService';

const STORAGE_KEY = 'nexus_support_conversations_v1';

export function App() {
  const [conversations, setConversations] = useState<Conversation[]>(() => {
    try {
      const saved = localStorage.getItem(STORAGE_KEY);
      if (saved) {
        const parsed = JSON.parse(saved);
        return parsed.map((c: any) => ({
          ...c,
          updatedAt: new Date(c.updatedAt),
          messages: c.messages.map((m: any) => ({
            ...m,
            timestamp: new Date(m.timestamp),
          })),
        }));
      }
    } catch (e) {
      console.error('Failed to load conversations from localStorage:', e);
    }
    return [];
  });

  const [activeConversationId, setActiveConversationId] = useState<string | null>(() => {
    if (conversations.length > 0) {
      return conversations[0].id;
    }
    return null;
  });

  const [isSidebarOpen, setIsSidebarOpen] = useState(false);
  const [isLoading, setIsLoading] = useState(false);

  // Save to LocalStorage whenever conversations change
  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(conversations));
    } catch (e) {
      console.error('Failed to save conversations to localStorage:', e);
    }
  }, [conversations]);

  // Ensure activeConversationId points to a valid conversation or create one if none
  const activeConversation = conversations.find((c) => c.id === activeConversationId) || null;

  const handleNewConversation = () => {
    const newConv: Conversation = {
      id: `conv_${Date.now()}_${Math.random().toString(36).substring(2, 7)}`,
      title: 'New Support Chat',
      messages: [],
      updatedAt: new Date(),
    };
    setConversations((prev) => [newConv, ...prev]);
    setActiveConversationId(newConv.id);
  };

  const handleSelectConversation = (id: string) => {
    setActiveConversationId(id);
  };

  const handleDeleteConversation = (id: string, e: React.MouseEvent) => {
    e.stopPropagation();
    setConversations((prev) => {
      const updated = prev.filter((c) => c.id !== id);
      if (activeConversationId === id) {
        setActiveConversationId(updated.length > 0 ? updated[0].id : null);
      }
      return updated;
    });
  };

  const handleClearAll = () => {
    if (window.confirm('Are you sure you want to clear all conversation history?')) {
      setConversations([]);
      setActiveConversationId(null);
    }
  };

  const extractOrderId = (text: string): string | undefined => {
    const match = text.match(/#?(ORD-\d+)/i);
    return match ? match[1].toUpperCase() : undefined;
  };

  const detectCategory = (text: string): string => {
    const lower = text.toLowerCase();
    if (lower.includes('order') || lower.includes('status') || lower.includes('item')) return 'order_inquiry';
    if (lower.includes('deliver') || lower.includes('ship') || lower.includes('courier') || lower.includes('track')) return 'delivery_delay';
    if (lower.includes('return') || lower.includes('refund') || lower.includes('damage') || lower.includes('money')) return 'refund_request';
    if (lower.includes('product') || lower.includes('warranty') || lower.includes('spec') || lower.includes('compat')) return 'product_inquiry';
    return 'general_support';
  };

  const processMessageSubmission = async (text: string, currentConvId: string, skipUserMessage: boolean = false) => {
    setIsLoading(true);

    const userMessage: Message = {
      id: `msg_${Date.now()}_${Math.random().toString(36).substring(2, 7)}`,
      sender: 'user',
      text,
      timestamp: new Date(),
      status: 'sent',
    };

    const orderId = extractOrderId(text);
    const category = detectCategory(text);

    // Update conversation with user message (only if not a retry)
    if (!skipUserMessage) {
      setConversations((prev) =>
        prev.map((conv) => {
          if (conv.id === currentConvId) {
            const title = conv.messages.length === 0 ? (text.length > 35 ? text.substring(0, 35) + '...' : text) : conv.title;
            return {
              ...conv,
              title,
              orderId: orderId || conv.orderId,
              updatedAt: new Date(),
              messages: [...conv.messages, userMessage],
            };
          }
          return conv;
        })
      );
    }

    const payload: WebhookRequestPayload = {
      category,
      customer_message: text,
      order_id: orderId,
      customer_id: 'CUST-1001',
    };

    try {
      const response = await sendSupportMessage(payload);

      const assistantMessage: Message = {
        id: `msg_${Date.now()}_${Math.random().toString(36).substring(2, 7)}`,
        sender: 'assistant',
        text: response.response || 'I have received your support request.',
        timestamp: new Date(),
        category: response.category || category,
        contextType: response.context_type,
        context: response.context,
        requiresHumanReview: response.requires_human_review,
      };

      setConversations((prev) =>
        prev.map((conv) => {
          if (conv.id === currentConvId) {
            return {
              ...conv,
              updatedAt: new Date(),
              messages: [...conv.messages, assistantMessage],
            };
          }
          return conv;
        })
      );
    } catch (error: any) {
      const errorMessageText = error instanceof N8NServiceError && error.isConfigError
        ? error.message
        : `Error communicating with n8n webhook: ${error.message}`;

      const errorMessage: Message = {
        id: `msg_err_${Date.now()}`,
        sender: 'assistant',
        text: errorMessageText,
        timestamp: new Date(),
        status: 'error',
      };

      setConversations((prev) =>
        prev.map((conv) => {
          if (conv.id === currentConvId) {
            return {
              ...conv,
              updatedAt: new Date(),
              messages: [...conv.messages, errorMessage],
            };
          }
          return conv;
        })
      );
    } finally {
      setIsLoading(false);
    }
  };

  const handleSendMessage = async (text: string) => {
    if (isLoading) return;
    
    let targetConvId = activeConversationId;

    if (!targetConvId) {
      const newConv: Conversation = {
        id: `conv_${Date.now()}_${Math.random().toString(36).substring(2, 7)}`,
        title: text.length > 35 ? text.substring(0, 35) + '...' : text,
        messages: [],
        updatedAt: new Date(),
      };
      setConversations((prev) => [newConv, ...prev]);
      setActiveConversationId(newConv.id);
      targetConvId = newConv.id;
    }

    await processMessageSubmission(text, targetConvId);
  };

  const handleSelectPrompt = (promptText: string) => {
    handleSendMessage(promptText);
  };

  // No router dependency: the workspace is the single protected route.
  const navigateToWorkspace = () => {
    window.history.replaceState({}, '', '/');
  };

  const handleRetryMessage = async (messageId: string) => {
    if (!activeConversation || isLoading) return;

    // Find the error message and the user message right before it
    const messages = activeConversation.messages;
    const errIndex = messages.findIndex((m) => m.id === messageId);
    if (errIndex > 0) {
      const prevUserMsg = messages[errIndex - 1];
      if (prevUserMsg && prevUserMsg.sender === 'user') {
        // Remove error message from conversation first
        setConversations((prev) =>
          prev.map((conv) => {
            if (conv.id === activeConversation.id) {
              return {
                ...conv,
                messages: conv.messages.filter((m) => m.id !== messageId),
              };
            }
            return conv;
          })
        );

        // Retry with skipUserMessage = true to avoid duplication
        await processMessageSubmission(prevUserMsg.text, activeConversation.id, true);
      }
    }
  };

  return (
    <AuthProvider>
      <ProtectedRoute onSuccess={navigateToWorkspace}>
        <div className="flex h-screen w-screen flex-col overflow-hidden bg-slate-950 text-slate-100 font-sans">
          <AuthBar />
          <div className="flex min-h-0 flex-1 overflow-hidden">
            {/* Sidebar Component */}
            <Sidebar
              conversations={conversations}
              activeConversationId={activeConversationId}
              onSelectConversation={handleSelectConversation}
              onNewConversation={handleNewConversation}
              onDeleteConversation={handleDeleteConversation}
              onClearAll={handleClearAll}
              isOpen={isSidebarOpen}
              onClose={() => setIsSidebarOpen(false)}
            />

            {/* Main Chat Area */}
            <ChatArea
              activeConversation={activeConversation}
              onSendMessage={handleSendMessage}
              onSelectPrompt={handleSelectPrompt}
              onRetryMessage={handleRetryMessage}
              isLoading={isLoading}
              onOpenSidebar={() => setIsSidebarOpen(true)}
            />
          </div>
        </div>
      </ProtectedRoute>
    </AuthProvider>
  );
}

export default App;
