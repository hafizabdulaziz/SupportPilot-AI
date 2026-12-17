import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Sidebar } from './components/Sidebar';
import { ChatArea } from './components/ChatArea';
import { KnowledgeBasePanel } from './components/KnowledgeBasePanel';
import { AutomationPanel } from './components/AutomationPanel';
import { DashboardView } from './components/DashboardView';
import { AgentStudioView } from './components/AgentStudioView';
import { AnalyticsView } from './components/AnalyticsView';
import { SettingsView } from './components/SettingsView';
import { TeamView } from './components/TeamView';
import { CompanySettingsView } from './components/CompanySettingsView';
import { ActivityView } from './components/ActivityView';
import { AppSidebar } from './components/layout/AppSidebar';
import { TopBar } from './components/layout/TopBar';
import { AppShell } from './components/layout/AppShell';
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
import { canManageKnowledge, canReadKnowledge } from './services/knowledgeService';
import {
  canExecuteWorkflows,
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
import { NAV_ITEMS, navItemById, type NavItemDefinition, type ViewId } from './navigation';

const SIDEBAR_PREFERENCE_KEY = 'supportpilot:nav-collapsed';

function readSidebarPreference(): boolean {
  try {
    return localStorage.getItem(SIDEBAR_PREFERENCE_KEY) === '1';
  } catch {
    return false;
  }
}

function Workspace() {
  const auth = useAuth();
  const authState = useAuthState();
  const user = authState.user;
  const companyId = user?.company_id ?? 0;
  const role = user?.role ?? '';

  // Conversations are stored per company so switching company never shows
  // another tenant's chat history.
  const [storageCompanyId, setStorageCompanyId] = useState(companyId);
  const [conversations, setConversations] = useState<Conversation[]>(() =>
    loadConversations(companyId),
  );
  const [activeConversationId, setActiveConversationId] = useState<string | null>(() =>
    conversations.length > 0 ? conversations[0].id : null,
  );

  const [isConversationRailOpen, setIsConversationRailOpen] = useState(false);
  const [isMobileNavOpen, setIsMobileNavOpen] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(readSidebarPreference);
  const [isLoading, setIsLoading] = useState(false);

  // Agent platform state scoped to the authenticated company.
  const [agents, setAgents] = useState<AgentOut[]>([]);
  const [agentsLoading, setAgentsLoading] = useState(false);
  const [agentsError, setAgentsError] = useState<string | null>(null);
  const [selectedAgentId, setSelectedAgentId] = useState<string | null>(null);
  const [activeView, setActiveView] = useState<ViewId>('dashboard');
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
        error instanceof AgentServiceError ? error.message : 'Could not load support agents.',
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
    setAgents((prev) => prev.map((agent) => (agent.id === updated.id ? updated : agent)));
    if (!updated.available) {
      setSelectedAgentId((current) => (current === updated.id ? null : current));
    }
  };

  // A company switch always returns to the dashboard; views are company-scoped
  // and must never keep showing the previous tenant's data.
  useEffect(() => {
    setActiveView('dashboard');
    setIsConversationRailOpen(false);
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

  useEffect(() => {
    document.title = `${navItemById(activeView).label} · SupportPilot`;
  }, [activeView]);

  const navItems: NavItemDefinition[] = useMemo(
    () =>
      NAV_ITEMS.filter((item) => {
        switch (item.id) {
          case 'dashboard':
          case 'support':
          case 'settings':
          case 'agents':
          case 'analytics':
            return true;
          case 'workflows':
          case 'integrations':
            return canReadAutomation(role);
          case 'knowledge':
            return canReadKnowledge(role);
          case 'team':
          case 'company':
            return canViewTeam(role);
          case 'activity':
            return canViewActivity(role);
          default:
            return false;
        }
      }),
    [role],
  );

  // If a company switch changes the role, never leave an unauthorized view open.
  useEffect(() => {
    if (!navItems.some((item) => item.id === activeView)) {
      setActiveView('dashboard');
    }
  }, [navItems, activeView]);

  const activeConversation =
    conversations.find((conversation) => conversation.id === activeConversationId) ?? null;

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

  const handleSelectConversation = (id: string) => setActiveConversationId(id);

  const handleDeleteConversation = (id: string, event: React.MouseEvent) => {
    event.stopPropagation();
    setConversations((prev) => {
      const updated = prev.filter((conversation) => conversation.id !== id);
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
    skipUserMessage = false,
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

    if (!skipUserMessage) {
      setConversations((prev) =>
        prev.map((conversation) => {
          if (conversation.id !== currentConvId) return conversation;
          const title =
            conversation.messages.length === 0
              ? text.length > 35
                ? `${text.substring(0, 35)}...`
                : text
              : conversation.title;
          return {
            ...conversation,
            title,
            orderId: orderId || conversation.orderId,
            updatedAt: new Date(),
            messages: [...conversation.messages, userMessage],
          };
        }),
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
        prev.map((conversation) =>
          conversation.id === currentConvId
            ? {
                ...conversation,
                updatedAt: new Date(),
                messages: [...conversation.messages, assistantMessage],
              }
            : conversation,
        ),
      );
    } catch (error: unknown) {
      const errorMessageText =
        error instanceof AgentServiceError
          ? error.message
          : `Error communicating with support agent: ${
              error instanceof Error ? error.message : 'Unknown error'
            }`;
      const errorMessage: Message = {
        id: `msg_err_${Date.now()}`,
        sender: 'assistant',
        text: errorMessageText,
        timestamp: new Date(),
        status: 'error',
      };
      setConversations((prev) =>
        prev.map((conversation) =>
          conversation.id === currentConvId
            ? {
                ...conversation,
                updatedAt: new Date(),
                messages: [...conversation.messages, errorMessage],
              }
            : conversation,
        ),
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
        title: text.length > 35 ? `${text.substring(0, 35)}...` : text,
        messages: [],
        updatedAt: new Date(),
      };
      setConversations((prev) => [newConv, ...prev]);
      setActiveConversationId(newConv.id);
      targetConvId = newConv.id;
    }
    await processMessageSubmission(text, targetConvId, false, selectedAgentId);
  };

  const handleRetryMessage = async (messageId: string) => {
    if (!activeConversation || isLoading) return;
    const messages = activeConversation.messages;
    const errIndex = messages.findIndex((message) => message.id === messageId);
    if (errIndex > 0) {
      const prevUserMsg = messages[errIndex - 1];
      if (prevUserMsg && prevUserMsg.sender === 'user') {
        setConversations((prev) =>
          prev.map((conversation) =>
            conversation.id === activeConversation.id
              ? {
                  ...conversation,
                  messages: conversation.messages.filter((message) => message.id !== messageId),
                }
              : conversation,
          ),
        );
        await processMessageSubmission(
          prevUserMsg.text,
          activeConversation.id,
          true,
          selectedAgentId,
        );
      }
    }
  };

  const handleNavigate = (view: ViewId) => {
    setActiveView(view);
    setIsMobileNavOpen(false);
  };

  const toggleSidebarCollapsed = () => {
    setSidebarCollapsed((current) => {
      const next = !current;
      try {
        localStorage.setItem(SIDEBAR_PREFERENCE_KEY, next ? '1' : '0');
      } catch {
        // Preference persistence is best-effort.
      }
      return next;
    });
  };

  const canConfigure = canConfigureAgents(role);
  const canExecute = canExecuteAgents(role);
  const canExecuteWorkflow = canExecuteWorkflows(role);
  const canManageAutomationPlatform = canManageAutomation(role);
  const canManageKnowledgeBase = canManageKnowledge(role);
  const authorizedRequest = <T,>(path: string, init?: RequestInit) =>
    auth.request<T>(path, init);

  if (!user) return null;

  const fixedHeightViews: ViewId[] = ['support', 'workflows', 'integrations', 'knowledge'];

  return (
    <AppShell
      sidebar={
        <AppSidebar
          items={navItems}
          activeView={activeView}
          onNavigate={handleNavigate}
          user={user}
          collapsed={sidebarCollapsed}
          onToggleCollapsed={toggleSidebarCollapsed}
          mobileOpen={isMobileNavOpen}
          onCloseMobile={() => setIsMobileNavOpen(false)}
        />
      }
      topbar={
        <TopBar
          user={user}
          navItems={navItems}
          agents={agents}
          activeView={activeView}
          onOpenMobileNav={() => setIsMobileNavOpen(true)}
          onNavigate={handleNavigate}
          onLogout={() => void auth.logout()}
          onSwitchCompany={async (targetCompanyId) => {
            await auth.switchCompany(targetCompanyId);
          }}
          isBusy={authState.isBusy}
        />
      }
      mainClassName={fixedHeightViews.includes(activeView) ? 'overflow-hidden' : 'overflow-y-auto'}
    >
      {activeView === 'support' && (
        <div className="flex h-full min-h-0">
          <Sidebar
            conversations={conversations}
            activeConversationId={activeConversationId}
            onSelectConversation={handleSelectConversation}
            onNewConversation={handleNewConversation}
            onDeleteConversation={handleDeleteConversation}
            onClearAll={handleClearAll}
            isOpen={isConversationRailOpen}
            onClose={() => setIsConversationRailOpen(false)}
          />
          <ChatArea
            activeConversation={activeConversation}
            onSendMessage={handleSendMessage}
            onSelectPrompt={handleSendMessage}
            onRetryMessage={handleRetryMessage}
            isLoading={isLoading}
            onOpenSidebar={() => {
              setIsMobileNavOpen(false);
              setIsConversationRailOpen(true);
            }}
            agents={agents}
            agentsLoading={agentsLoading}
            agentsError={agentsError}
            selectedAgentId={selectedAgentId}
            onSelectAgent={setSelectedAgentId}
            canConfigureAgents={canConfigure}
            onOpenAgentSettings={() => handleNavigate('agents')}
            canExecute={canExecute}
            canOpenKnowledge={canReadKnowledge(role)}
            onOpenKnowledgeBase={() => handleNavigate('knowledge')}
            canManageKnowledge={canManageKnowledgeBase}
            canOpenAutomation={canReadAutomation(role)}
            onOpenAutomation={() => handleNavigate('workflows')}
          />
        </div>
      )}

      {activeView === 'dashboard' && (
        <DashboardView
          key={`dashboard-${companyId}`}
          request={authorizedRequest}
          user={user}
          agents={agents}
          onNavigate={handleNavigate}
        />
      )}

      {activeView === 'agents' && (
        <AgentStudioView
          key={`agents-${companyId}`}
          agents={agents}
          isLoading={agentsLoading}
          loadError={agentsError}
          request={authorizedRequest}
          canConfigure={canConfigure}
          canExecute={canExecute}
          onReload={() => void loadAgentsForCompany()}
          onAgentUpdated={handleAgentUpdated}
        />
      )}

      {activeView === 'workflows' && canReadAutomation(role) && (
        <div className="mx-auto h-full w-full max-w-[1500px]">
          <AutomationPanel
            key={`workflows-${companyId}`}
            open
            inline
            initialTab="workflows"
            canManage={canManageAutomationPlatform}
            canExecute={canExecuteWorkflow}
            request={authorizedRequest}
            onClose={() => handleNavigate('dashboard')}
          />
        </div>
      )}

      {activeView === 'integrations' && canReadAutomation(role) && (
        <div className="mx-auto h-full w-full max-w-[1500px]">
          <AutomationPanel
            key={`integrations-${companyId}`}
            open
            inline
            initialTab="integrations"
            canManage={canManageAutomationPlatform}
            canExecute={canExecuteWorkflow}
            request={authorizedRequest}
            onClose={() => handleNavigate('dashboard')}
          />
        </div>
      )}

      {activeView === 'analytics' && (
        <AnalyticsView key={`analytics-${companyId}`} request={authorizedRequest} />
      )}

      {activeView === 'knowledge' && canReadKnowledge(role) && (
        <div className="mx-auto h-full w-full max-w-[1500px]">
          <KnowledgeBasePanel
            key={`knowledge-${companyId}`}
            open
            inline
            canManage={canManageKnowledgeBase}
            request={authorizedRequest}
            onClose={() => handleNavigate('dashboard')}
          />
        </div>
      )}

      {activeView === 'team' && (
        <div className="mx-auto w-full max-w-[1500px] p-4 sm:p-5 lg:p-6">
          <TeamView
            key={`team-${companyId}`}
            request={authorizedRequest}
            currentRole={role}
            currentUserId={user.user_id}
            onMembershipChanged={() => void auth.refreshProfile()}
          />
        </div>
      )}

      {activeView === 'company' && canViewCompanyAdministration(role) && (
        <div className="mx-auto w-full max-w-[1500px] p-4 sm:p-5 lg:p-6">
          <CompanySettingsView
            key={`company-${companyId}`}
            request={authorizedRequest}
            canManage={canManageCompany(role)}
          />
        </div>
      )}

      {activeView === 'activity' && (
        <div className="mx-auto w-full max-w-[1500px] p-4 sm:p-5 lg:p-6">
          <ActivityView key={`activity-${companyId}`} request={authorizedRequest} role={role} />
        </div>
      )}

      {activeView === 'settings' && (
        <SettingsView
          key={`settings-${companyId}`}
          user={user}
          request={authorizedRequest}
          onNavigate={handleNavigate}
          onLogout={() => void auth.logout()}
          isBusy={authState.isBusy}
          sidebarCollapsed={sidebarCollapsed}
          onToggleSidebarCollapsed={toggleSidebarCollapsed}
        />
      )}
    </AppShell>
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
