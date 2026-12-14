import React, { useState, useEffect } from 'react';
import { Sidebar } from './components/Sidebar';
import { ChatArea } from './components/ChatArea';
import { AuthBar } from './components/AuthBar';
import { AuthProvider, useAuth, useAuthState } from './auth/AuthContext.tsx';
import { ProtectedRoute } from './auth/ProtectedRoute.tsx';
import { Conversation, Message, WebhookRequestPayload } from './types';
import { sendSupportMessage, N8NServiceError } from './services/n8nService';
import { loadConversations, saveConversations } from './services/conversationStorage.ts';

function Workspace() {
  const auth = useAuth();
  const authState = useAuthState();
  const companyId = authState.user?.company_id ?? 0;
  // Conversations are stored per company so switching company never shows
  // another tenant's chat history.
  const [storageCompanyId, setStorageCompanyId] = useState(companyId);
  const [conversations, setConversations] = useState<Conversation[]>(() =>
    loadConversations(companyId),
  );

  const [activeConversationId, setActiveConversationId] = useState<string | null>(() => {
    if (conversations.length > 0) {
      return conversations[0].id;
    }
    return null;
  });

  const [isSidebarOpen, setIsSidebarOpen] = useState(false);
  const [isLoading, setIsLoading] = useState(false);

  // Reload history when a company switch succeeds.
  useEffect(() => {
    if (companyId === storageCompanyId) return;
    setStorageCompanyId(companyId);
    const loaded = loadConversations(companyId);
    setConversations(loaded);
    setActiveConversationId(loaded.length > 0 ? loaded[0].id : null);
  }, [companyId, storageCompanyId]);

  // Persist only into the company scope that is currently loaded.
  useEffect(() => {
    if (storageCompanyId !== companyId) return;
    saveConversations(storageCompanyId, conversations);
  }, [conversations, storageCompanyId, companyId]);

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
    };

    try {
      const response = await sendSupportMessage(payload, (path, init) => auth.request(path, init));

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
    } catch (error: unknown) {
      const errorMessageText = error instanceof N8NServiceError
        ? error.message
        : `Error communicating with support service: ${error instanceof Error ? error.message : 'Unknown error'}`;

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
  );
}

export function App() {
  return (
    <AuthProvider>
      <ProtectedRoute>
        <Workspace />
      </ProtectedRoute>
    </AuthProvider>
  );
}

export default App;
