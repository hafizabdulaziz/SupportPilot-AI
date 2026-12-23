import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Sidebar } from './components/Sidebar';
import { ChatArea } from './components/ChatArea';
import { KnowledgeBasePanel } from './components/KnowledgeBasePanel';
import { AutomationPanel } from './components/AutomationPanel';
import { DashboardView } from './components/DashboardView';
import { AgentStudioView } from './components/AgentStudioView';
import { AnalyticsView } from './components/AnalyticsView';
import { OrdersView } from './components/OrdersView';
import { SettingsView } from './components/SettingsView';
import { ProfileView } from './components/ProfileView';
import { TeamView } from './components/TeamView';
import { CompanySettingsView } from './components/CompanySettingsView';
import { ActivityView } from './components/ActivityView';
import { AppSidebar } from './components/layout/AppSidebar';
import { TopBar } from './components/layout/TopBar';
import { AppShell } from './components/layout/AppShell';
import { AuthProvider, useAuth, useAuthState } from './auth/AuthContext.tsx';
import { guardView } from './auth/guards.ts';
import {
  CustomerAuthProvider,
  useCustomerAuthState,
} from './customer/CustomerAuthContext.tsx';
import { CustomerEntry } from './customer/CustomerEntry.tsx';
import { CustomerApp } from './customer/CustomerApp.tsx';
import { LoginPage } from './pages/LoginPage.tsx';
import {
  AgentExecuteRequest,
  AgentOut,
  Conversation,
  ConversationDetailOut,
  ConversationOut,
  Message,
} from './types';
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
  canManageOrders,
  canReadOrders,
  canViewActivity,
  canViewCompanyAdministration,
  canViewTeam,
} from './services/permissions';
import {
  ConversationServiceError,
  createConversation,
  deleteConversation,
  getConversation,
  listConversations,
} from './services/conversationService';
import { NAV_ITEMS, navItemById, type NavItemDefinition, type ViewId } from './navigation';
import { parseApiDate } from './utils/format';

const SIDEBAR_PREFERENCE_KEY = 'supportpilot:nav-collapsed';

function readSidebarPreference(): boolean {
  try {
    return localStorage.getItem(SIDEBAR_PREFERENCE_KEY) === '1';
  } catch {
    return false;
  }
}

function toUiConversation(summary: ConversationOut): Conversation {
  return {
    id: summary.id,
    title: summary.title,
    messages: [],
    updatedAt: parseApiDate(summary.updated_at) ?? new Date(),
  };
}

function toUiConversationDetail(detail: ConversationDetailOut): Conversation {
  return {
    id: detail.id,
    title: detail.title,
    updatedAt: parseApiDate(detail.updated_at) ?? new Date(),
    messages: (detail.messages ?? []).map((message) => ({
      id: `server-${message.id}`,
      sender: message.role === 'assistant' ? 'assistant' : 'user',
      text: message.content,
      timestamp: parseApiDate(message.created_at) ?? new Date(),
      status: 'sent',
      agentId: message.agent_id ?? undefined,
      executionId: message.execution_id ?? undefined,
    })),
  };
}

function conversationErrorText(error: unknown, fallback: string): string {
  if (error instanceof ConversationServiceError) return error.message;
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

function Workspace() {
  const auth = useAuth();
  const authState = useAuthState();
  const user = authState.user;
  const companyId = user?.company_id ?? 0;
  const role = user?.role ?? '';

  // Conversations are loaded from the backend, which scopes every query to
  // this user and company. Switching company resets the list.
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [conversationsLoading, setConversationsLoading] = useState(false);
  const [conversationsError, setConversationsError] = useState<string | null>(null);
  const [conversationRefreshKey, setConversationRefreshKey] = useState(0);
  const [activeConversationId, setActiveConversationId] = useState<string | null>(null);
  const conversationLoadSeq = useRef(0);
  const loadedConversationIds = useRef<Set<string>>(new Set());
  const conversationLoads = useRef<Map<string, Promise<void>>>(new Map());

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

  // Load this user's server-persisted conversations for the active company.
  useEffect(() => {
    if (companyId <= 0) return;
    const seq = ++conversationLoadSeq.current;
    setConversations([]);
    setActiveConversationId(null);
    setConversationsError(null);
    setConversationsLoading(true);
    loadedConversationIds.current = new Set();
    conversationLoads.current.clear();
    void listConversations((path, init) => auth.request(path, init), { limit: 50 })
      .then((data) => {
        if (seq !== conversationLoadSeq.current) return;
        const mapped = data.conversations.map(toUiConversation);
        setConversations(mapped);
        setActiveConversationId(mapped.length > 0 ? mapped[0].id : null);
      })
      .catch((error: unknown) => {
        if (seq !== conversationLoadSeq.current) return;
        setConversationsError(
          conversationErrorText(error, 'Could not load your conversations.'),
        );
      })
      .finally(() => {
        if (seq === conversationLoadSeq.current) setConversationsLoading(false);
      });
    return () => {
      conversationLoadSeq.current += 1;
    };
  }, [companyId, auth, conversationRefreshKey]);

  const ensureConversationLoaded = useCallback(
    (id: string): Promise<void> => {
      if (loadedConversationIds.current.has(id)) return Promise.resolve();
      const inFlight = conversationLoads.current.get(id);
      if (inFlight) return inFlight;
      const promise = getConversation(id, (path, init) => auth.request(path, init))
        .then((detail) => {
          setConversations((prev) =>
            prev.map((conversation) =>
              conversation.id === id ? toUiConversationDetail(detail) : conversation,
            ),
          );
          loadedConversationIds.current.add(id);
        })
        .catch((error: unknown) => {
          setConversationsError(
            conversationErrorText(error, 'Could not load this conversation.'),
          );
          throw error;
        })
        .finally(() => {
          conversationLoads.current.delete(id);
        });
      conversationLoads.current.set(id, promise);
      return promise;
    },
    [auth],
  );

  useEffect(() => {
    if (!activeConversationId) return;
    void ensureConversationLoaded(activeConversationId).catch(() => {
      // The error is already surfaced in the conversation rail.
    });
  }, [activeConversationId, ensureConversationLoaded]);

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
          case 'orders':
            return canReadOrders(role);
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
    const allowed = new Set<ViewId>([...navItems.map((item) => item.id), 'profile']);
    if (!allowed.has(activeView)) {
      setActiveView('dashboard');
    }
  }, [navItems, activeView]);

  const activeConversation =
    conversations.find((conversation) => conversation.id === activeConversationId) ?? null;

  const handleNewConversation = async () => {
    try {
      const created = await createConversation((path, init) => auth.request(path, init));
      loadedConversationIds.current.add(created.id);
      setConversations((prev) => [toUiConversation(created), ...prev]);
      setActiveConversationId(created.id);
      setConversationsError(null);
    } catch (error: unknown) {
      setConversationsError(
        conversationErrorText(error, 'Could not create a new conversation.'),
      );
    }
  };

  const handleSelectConversation = (id: string) => setActiveConversationId(id);

  const handleDeleteConversation = async (id: string, event: React.MouseEvent) => {
    event.stopPropagation();
    if (!window.confirm('Delete this conversation and all of its stored messages?')) return;
    try {
      await deleteConversation(id, (path, init) => auth.request(path, init));
      loadedConversationIds.current.delete(id);
      const remaining = conversations.filter((conversation) => conversation.id !== id);
      setConversations(remaining);
      if (activeConversationId === id) {
        setActiveConversationId(remaining.length > 0 ? remaining[0].id : null);
      }
      setConversationsError(null);
    } catch (error: unknown) {
      setConversationsError(
        conversationErrorText(error, 'Could not delete the conversation.'),
      );
    }
  };

  const handleClearAll = async () => {
    if (!window.confirm('Delete every conversation and stored message for this company?')) {
      return;
    }
    const snapshot = conversations;
    const results = await Promise.allSettled(
      snapshot.map((conversation) =>
        deleteConversation(conversation.id, (path, init) => auth.request(path, init)),
      ),
    );
    const remaining = snapshot.filter((_conversation, index) => results[index].status === 'rejected');
    for (const conversation of snapshot) {
      if (!remaining.some((entry) => entry.id === conversation.id)) {
        loadedConversationIds.current.delete(conversation.id);
      }
    }
    setConversations(remaining);
    if (!remaining.some((conversation) => conversation.id === activeConversationId)) {
      setActiveConversationId(remaining.length > 0 ? remaining[0].id : null);
    }
    setConversationsError(
      remaining.length > 0
        ? `${remaining.length} conversation(s) could not be deleted.`
        : null,
    );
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
              ? text.length > 80
                ? `${text.substring(0, 77)}...`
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
    const payload: AgentExecuteRequest = {
      message: text,
      conversation_id: currentConvId,
    };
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
      try {
        const created = await createConversation((path, init) => auth.request(path, init));
        loadedConversationIds.current.add(created.id);
        setConversations((prev) => [toUiConversation(created), ...prev]);
        setActiveConversationId(created.id);
        targetConvId = created.id;
      } catch (error: unknown) {
        setConversationsError(
          conversationErrorText(error, 'Could not create a new conversation.'),
        );
        return;
      }
    }
    try {
      await ensureConversationLoaded(targetConvId);
    } catch {
      return;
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
          onOpenProfile={() => handleNavigate('profile')}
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
          onSwitchCompany={async (targetCompanyId, companyAccessCode) => {
            await auth.switchCompany(targetCompanyId, companyAccessCode);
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
            onNewConversation={() => void handleNewConversation()}
            onDeleteConversation={handleDeleteConversation}
            onClearAll={() => void handleClearAll()}
            isOpen={isConversationRailOpen}
            onClose={() => setIsConversationRailOpen(false)}
            isLoading={conversationsLoading}
            error={conversationsError}
            onRetry={() => setConversationRefreshKey((value) => value + 1)}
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

      {activeView === 'orders' && canReadOrders(role) && (
        <OrdersView
          key={`orders-${companyId}`}
          request={authorizedRequest}
          canManage={canManageOrders(role)}
        />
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

      {activeView === 'profile' && (
        <ProfileView
          key={`profile-${companyId}`}
          request={authorizedRequest}
          onNavigate={handleNavigate}
          onLogout={() => void auth.logout()}
          onProfileChanged={() => auth.refreshProfile()}
          isBusy={authState.isBusy}
        />
      )}
    </AppShell>
  );
}

function EntryGate() {
  const staffState = useAuthState();
  const customerState = useCustomerAuthState();
  // Invitation links are staff onboarding links: open staff sign-in even if a
  // customer session exists in this browser. The token is consumed by
  // LoginPage, so the initial decision is kept in state.
  const [staffMode, setStaffMode] = useState(
    () =>
      typeof window !== 'undefined' &&
      new URLSearchParams(window.location.search).has('invite'),
  );

  const staffView = guardView(staffState);
  if (staffView === 'loading' || customerState.status === 'initializing') {
    return (
      <div className="flex min-h-screen w-full items-center justify-center bg-ink-950 text-ink-100">
        <div className="flex flex-col items-center gap-3 text-sm text-ink-400">
          <span className="h-6 w-6 animate-spin rounded-full border-2 border-brand-300 border-t-transparent" />
          <span>Preparing your secure workspace…</span>
        </div>
      </div>
    );
  }
  if (staffView === 'app') return <Workspace />;
  if (staffMode) return <LoginPage onBackToCustomer={() => setStaffMode(false)} />;
  if (customerState.status === 'authenticated') return <CustomerApp />;
  return <CustomerEntry onStaffLogin={() => setStaffMode(true)} />;
}

export function App() {
  return (
    <AuthProvider>
      <CustomerAuthProvider>
        <EntryGate />
      </CustomerAuthProvider>
    </AuthProvider>
  );
}

export default App;
