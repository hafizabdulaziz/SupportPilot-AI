import React, { useState, useEffect, useCallback, useRef } from 'react';
import { Sidebar } from './components/Sidebar';
import { ChatArea } from './components/ChatArea';
import { AuthBar } from './components/AuthBar';
import { AgentSettingsPanel } from './components/AgentSettingsPanel';
import { KnowledgeBasePanel } from './components/KnowledgeBasePanel';
import { AutomationPanel } from './components/AutomationPanel';
import { WorkspaceNav, type WorkspaceView } from './components/WorkspaceNav';
import { DashboardView } from './components/DashboardView';
import { TeamView } from './components/TeamView';
import { CompanySettingsView } from './components/CompanySettingsView';
import { ActivityView } from './components/ActivityView';
import { AuthProvider, useAuth, useAuthState } from './auth/AuthContext.tsx';
import { ProtectedRoute } from './auth/ProtectedRoute.tsx';
import { AgentExecuteRequest, AgentOut, Conversation, Message } from './types';
import {
  AgentServiceError,
  canConfigureAgents,
  canExecuteAgents,
  executeAgent,
  listAgents,
} from './services/agentService';
import {
  canManageKnowledge,
  canReadKnowledge,
} from './services/knowledgeService';
import {
  canManageAutomation,
  canReadAutomation,
} from './services/automationService';
import {
  canManageCompany,
  canViewActivity,
  canViewCompanyAdministration,
  canViewTeam,
} from './services/permissions';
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

  // Agent platform state scoped to the authenticated company.
  const [agents, setAgents] = useState<AgentOut[]>([]);
  const [agentsLoading, setAgentsLoading] = useState(false);
  const [agentsError, setAgentsError] = useState<string | null>(null);
  const [selectedAgentId, setSelectedAgentId] = useState<string | null>(null);
  const [isAgentPanelOpen, setIsAgentPanelOpen] = useState(false);
  const [isKnowledgePanelOpen, setIsKnowledgePanelOpen] = useState(false);
  const [isAutomationPanelOpen, setIsAutomationPanelOpen] = useState(false);
  const [activeView, setActiveView] = useState<WorkspaceView>('workspace');
  const agentLoadSeq = useRef(0);

  const loadAgentsForCompany = useCallback(async () => {
    const seq = ++agentLoadSeq.current;
    setAgentsLoading(true);
    setAgentsError(null);
    try {
      const loaded = await listAgents((path, init) => auth.request(path, init));
      if (seq !== agentLoadSeq.current) return;
      setAgents(loaded);
      setSelectedAgentId((current) => {
        if (!current) return null;
        const found = loaded.find((agent) => agent.id === current);
        return found && found.available ? current : null;
      });
    } catch (error: unknown) {
      if (seq !== agentLoadSeq.current) return;
      setAgentsError(
        error instanceof AgentServiceError
          ? error.message
          : 'Could not load support agents.',
      );
    } finally {
      if (seq === agentLoadSeq.current) setAgentsLoading(false);
    }
  }, [auth]);

  useEffect(() => {
    setAgents([]);
    setSelectedAgentId(null);
    setAgentsError(null);
    void loadAgentsForCompany();
    return () => {
      // Invalidate in-flight responses when the company changes or unmounts.
      agentLoadSeq.current += 1;
    };
  }, [companyId, loadAgentsForCompany]);

  const handleAgentUpdated = (updated: AgentOut) => {
    setAgents((prev) =>
      prev.map((agent) => (agent.id === updated.id ? updated : agent)),
    );
    if (!updated.available) {
      setSelectedAgentId((current) => (current === updated.id ? null : current));
    }
  };

  // A company switch always returns to the support workspace; views are
  // company-scoped and must never keep showing the previous tenant's data.
  useEffect(() => {
    setActiveView('workspace');
  }, [companyId]);

  // Reload history when a company switch succeeds.
  useEffect(() => {
    if (companyId <= 0) return;
    if (companyId === storageCompanyId) return;
    setStorageCompanyId(companyId);
    const loaded = loadConversations(companyId);
    setConversations(loaded);
    setActiveConversationId(loaded.length > 0 ? loaded[0].id : null);
  }, [companyId, storageCompanyId]);

  // Persist only into the company scope that is currently loaded. Never write
  // while logged out (no company) - logout cleanup must not be undone.
  useEffect(() => {
    if (companyId <= 0 || storageCompanyId !== companyId) return;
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

  const processMessageSubmission = async (
    text: string,
    currentConvId: string,
    skipUserMessage: boolean = false,
    retryAgentId?: string | null,
  ) => {
    setIsLoading(true);

    const userMessage: Message = {
      id: `msg_${Date.now()}_${Math.random().toString(36).substring(2, 7)}`,
      sender: 'user',
      text,
      timestamp: new Date(),
      status: 'sent',
    };

    const orderId = extractOrderId(text);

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

    const agentId = retryAgentId === undefined ? selectedAgentId : retryAgentId;
    const payload: AgentExecuteRequest = { message: text };
    if (orderId) payload.order_id = orderId;
    if (agentId) payload.agent_id = agentId;

    try {
      const response = await executeAgent(payload, (path, init) => auth.request(path, init));
      const agentMeta = agents.find((agent) => agent.id === response.agent_id);

      const assistantMessage: Message = {
        id: `msg_${Date.now()}_${Math.random().toString(36).substring(2, 7)}`,
        sender: 'assistant',
        text: response.response,
        timestamp: new Date(),
        status: 'sent',
        category: response.category,
        contextType: response.context_type ?? undefined,
        requiresHumanReview: response.requires_human_review,
        agentId: response.agent_id,
        agentName: agentMeta?.name || response.agent_id,
        toolsUsed: response.tools_used,
        fallbackUsed: response.fallback_used,
        handoffCount: response.handoff_count,
        executionId: response.execution_id,
        sources: response.sources || [],
        groundingStatus: response.grounding_status,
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
      const errorMessageText = error instanceof AgentServiceError
        ? error.message
        : `Error communicating with support agent: ${error instanceof Error ? error.message : 'Unknown error'}`;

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

    await processMessageSubmission(text, targetConvId, false, selectedAgentId);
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
        await processMessageSubmission(prevUserMsg.text, activeConversation.id, true, selectedAgentId);
      }
    }
  };

  const role = authState.user?.role;
  const canConfigure = canConfigureAgents(role);
  const canExecute = canExecuteAgents(role);
  const canOpenKnowledge = canReadKnowledge(role);
  const canManageKnowledgeBase = canManageKnowledge(role);
  const canOpenAutomation = canReadAutomation(role);
  const canManageAutomationPlatform = canManageAutomation(role);
  const canOpenTeam = canViewTeam(role);
  const canOpenCompany = canViewCompanyAdministration(role);
  const canManageCompanyProfile = canManageCompany(role);
  const canOpenActivity = canViewActivity(role);
  const authorizedRequest = <T,>(path: string, init?: RequestInit) =>
    auth.request<T>(path, init);

  return (
    <div className="flex h-screen w-screen flex-col overflow-hidden bg-slate-950 text-slate-100 font-sans">
      <AuthBar />
      <WorkspaceNav
        activeView={activeView}
        onSelectView={setActiveView}
        canConfigureAgents={canConfigure}
        onOpenAgentSettings={() => setIsAgentPanelOpen(true)}
        canOpenKnowledge={canOpenKnowledge}
        onOpenKnowledgeBase={() => setIsKnowledgePanelOpen(true)}
        canOpenAutomation={canOpenAutomation}
        onOpenAutomation={() => setIsAutomationPanelOpen(true)}
      />
      <div className="flex min-h-0 flex-1 overflow-hidden">
        {activeView === 'workspace' ? (
          <>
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
              agents={agents}
              agentsLoading={agentsLoading}
              agentsError={agentsError}
              selectedAgentId={selectedAgentId}
              onSelectAgent={setSelectedAgentId}
              canConfigureAgents={canConfigure}
              onOpenAgentSettings={() => setIsAgentPanelOpen(true)}
              canExecute={canExecute}
              canOpenKnowledge={canOpenKnowledge}
              onOpenKnowledgeBase={() => setIsKnowledgePanelOpen(true)}
              canManageKnowledge={canManageKnowledgeBase}
              canOpenAutomation={canOpenAutomation}
              onOpenAutomation={() => setIsAutomationPanelOpen(true)}
            />
          </>
        ) : (
          <main className="min-w-0 flex-1 overflow-y-auto p-3 sm:p-5">
            {activeView === 'dashboard' && (
              <DashboardView key={`dashboard-${companyId}`} request={authorizedRequest} />
            )}
            {activeView === 'team' && canOpenTeam && (
              <TeamView
                key={`team-${companyId}`}
                request={authorizedRequest}
                currentRole={role ?? ''}
                currentUserId={authState.user?.user_id ?? 0}
                onMembershipChanged={() => void auth.refreshProfile()}
              />
            )}
            {activeView === 'company' && canOpenCompany && (
              <CompanySettingsView
                key={`company-${companyId}`}
                request={authorizedRequest}
                canManage={canManageCompanyProfile}
              />
            )}
            {activeView === 'activity' && canOpenActivity && (
              <ActivityView
                key={`activity-${companyId}`}
                request={authorizedRequest}
                role={role ?? ''}
              />
            )}
          </main>
        )}
      </div>

      {canConfigure && (
        <AgentSettingsPanel
          open={isAgentPanelOpen}
          agents={agents}
          isLoading={agentsLoading}
          loadError={agentsError}
          request={(path, init) => auth.request(path, init)}
          onClose={() => setIsAgentPanelOpen(false)}
          onAgentUpdated={handleAgentUpdated}
          onReload={() => void loadAgentsForCompany()}
        />
      )}

      {canOpenKnowledge && (
        <KnowledgeBasePanel
          key={companyId}
          open={isKnowledgePanelOpen}
          canManage={canManageKnowledgeBase}
          request={(path, init) => auth.request(path, init)}
          onClose={() => setIsKnowledgePanelOpen(false)}
        />
      )}

      {canOpenAutomation && (
        <AutomationPanel
          key={`automation-${companyId}`}
          open={isAutomationPanelOpen}
          canManage={canManageAutomationPlatform}
          canExecute={canExecute}
          request={(path, init) => auth.request(path, init)}
          onClose={() => setIsAutomationPanelOpen(false)}
        />
      )}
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
