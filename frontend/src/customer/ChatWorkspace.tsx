import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowLeft,
  Check,
  CheckCircle2,
  History,
  Loader2,
  MessageSquare,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Send,
  ShieldCheck,
  Sparkles,
  Trash2,
  XCircle,
} from 'lucide-react';
import { useCustomerAuthState } from './CustomerAuthContext.tsx';
import type { CustomerAuthSession } from './session.ts';
import {
  CustomerRequestAbortedError,
  type CompanySummary,
  type CustomerOrder,
  type CustomerOrderSummary,
  type CustomerRelationship,
  type DiscoveryRecommendation,
  type SupportStreamEvent,
} from './types.ts';
import {
  errorText,
  formatDateTime,
  money,
  paymentLabel,
  statusClass,
  statusLabel,
} from './ui.tsx';

// Legacy helper alias kept for type clarity; the same NDJSON event shape is
// used by both the general discovery stream and company support stream.
type ChatStreamEvent = SupportStreamEvent & {
  title?: string | null;
  recommendations?: DiscoveryRecommendation[];
  actions?: string[];
};

export interface ChatMessage {
  id?: number;
  role: 'user' | 'assistant';
  content: string;
  created_at?: string | null;
  intent?: string | null;
  order_ref?: string | null;
  /** Local-only flag for an optimistic message awaiting a server response. */
  pending?: boolean;
}

export interface ChatConversation {
  id: string;
  title: string;
  assistant_type: 'general' | 'company_support';
  company_id: number | null;
  company_name?: string | null;
  status: string;
  created_at?: string | null;
  updated_at?: string | null;
  last_message_at?: string | null;
}

interface ChatWorkspaceProps {
  session: CustomerAuthSession;
  company: CompanySummary | null;
  initialPrompt?: string;
  onClose: () => void;
  onOpenCompany?: (companyId: number) => void;
}

const MESSAGES_PAGE_SIZE = 30;
const CONVERSATIONS_PAGE_SIZE = 40;

function storageKey(scope: string, email: string | undefined): string {
  return `supportpilot.chat.active.${email || 'session'}.${scope}`;
}

function readStoredConversation(scope: string, email: string | undefined): string | null {
  try {
    return window.localStorage.getItem(storageKey(scope, email));
  } catch {
    return null;
  }
}

function storeConversation(scope: string, email: string | undefined, id: string): void {
  try {
    window.localStorage.setItem(storageKey(scope, email), id);
  } catch {
    /* storage may be blocked; backend list still restores recent history */
  }
}

function relativeTime(value?: string | null): string {
  if (!value) return 'Just now';
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return 'Just now';
  const diffMs = Date.now() - parsed.getTime();
  if (diffMs < 60_000) return 'Just now';
  if (diffMs < 3_600_000) return `${Math.floor(diffMs / 60_000)}m ago`;
  if (diffMs < 86_400_000) return `${Math.floor(diffMs / 3_600_000)}h ago`;
  if (diffMs < 7 * 86_400_000) return `${Math.floor(diffMs / 86_400_000)}d ago`;
  return formatDateTime(value);
}

/** Renders text safely with wrapped links and fenced code blocks (no HTML injection). */
function renderChatContent(content: string): React.ReactNode {
  const segments = content.split(/(```[\s\S]*?```)/g);
  return segments.map((segment, segmentIndex) => {
    if (segment.startsWith('```') && segment.endsWith('```')) {
      const body = segment.slice(3, -3).replace(/^[a-zA-Z0-9_+-]*\n/, '');
      return (
        <pre
          key={`code-${segmentIndex}`}
          className="sp-chat-code mt-1.5 max-w-full overflow-x-auto rounded-lg border border-ink-800 bg-ink-950/70 p-2 font-mono text-[10px] leading-relaxed text-ink-200"
        >
          {body}
        </pre>
      );
    }
    const parts = segment.split(/(https?:\/\/[^\s<>"']+)/gi);
    return (
      <React.Fragment key={`text-${segmentIndex}`}>
        {parts.map((part, index) =>
          /^https?:\/\//i.test(part) ? (
            <a
              key={`link-${index}`}
              href={part.replace(/[.,;:!?]+$/, '')}
              target="_blank"
              rel="noopener noreferrer"
              className="sp-chat-link break-all text-brand-300 underline decoration-brand-500/40 hover:text-brand-200"
            >
              {part}
            </a>
          ) : (
            <React.Fragment key={`plain-${index}`}>{part}</React.Fragment>
          ),
        )}
      </React.Fragment>
    );
  });
}

function orderItemLabel(order: CustomerOrder): string {
  const first = order.items[0];
  if (!first) return 'Order request';
  return first.package_name ? `${first.package_name} (${first.service_name})` : first.service_name;
}

export function ChatWorkspace({
  session,
  company,
  initialPrompt = '',
  onClose,
  onOpenCompany,
}: ChatWorkspaceProps) {
  const authState = useCustomerAuthState();
  const isCompany = company !== null;
  const assistantType = isCompany ? 'company_support' : 'general';
  const scope = isCompany ? `company-${company.id}` : 'general';
  const companyId = company?.id ?? null;

  const [conversations, setConversations] = useState<ChatConversation[]>([]);
  const [listLoading, setListLoading] = useState(true);
  const [listError, setListError] = useState<string | null>(null);
  const [listHasMore, setListHasMore] = useState(false);
  const [listOffset, setListOffset] = useState(0);
  const [listTotal, setListTotal] = useState(0);
  const [search, setSearch] = useState('');
  const [activeId, setActiveId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [messagesLoading, setMessagesLoading] = useState(false);
  const [messagesError, setMessagesError] = useState<string | null>(null);
  const [hasOlderMessages, setHasOlderMessages] = useState(false);
  const [nextBeforeId, setNextBeforeId] = useState<number | null>(null);
  const [olderLoading, setOlderLoading] = useState(false);
  const [input, setInput] = useState(initialPrompt);
  const [busy, setBusy] = useState(false);
  const [streamText, setStreamText] = useState('');
  const [elapsed, setElapsed] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [mobileView, setMobileView] = useState<'chat' | 'history'>('chat');
  const [pendingDelete, setPendingDelete] = useState<ChatConversation | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [pendingRename, setPendingRename] = useState<ChatConversation | null>(null);
  const [renameValue, setRenameValue] = useState('');
  const [renaming, setRenaming] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  // Company-support-only state (verification, orders).
  const [relationship, setRelationship] = useState<CustomerRelationship | null>(null);
  const [verified, setVerified] = useState<boolean>(false);
  const [showVerify, setShowVerify] = useState(false);
  const [needsVerification, setNeedsVerification] = useState(false);
  const [verifying, setVerifying] = useState(false);
  const [code, setCode] = useState('');
  const [verifyError, setVerifyError] = useState<string | null>(null);
  const [verifyNotice, setVerifyNotice] = useState<string | null>(null);
  const [activeOrder, setActiveOrder] = useState<CustomerOrder | null>(null);
  const [orderBusy, setOrderBusy] = useState<string | null>(null);
  const [orderError, setOrderError] = useState<string | null>(null);

  // General-assistant-only state.
  const [recommendations, setRecommendations] = useState<DiscoveryRecommendation[]>([]);

  const abortRef = useRef<AbortController | null>(null);
  const activeIdRef = useRef<string | null>(null);
  const startupRef = useRef(false);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const composerRef = useRef<HTMLTextAreaElement | null>(null);

  const setCurrentId = useCallback(
    (id: string | null) => {
      activeIdRef.current = id;
      setActiveId(id);
      if (id) storeConversation(scope, authState.me?.email, id);
    },
    [scope, authState.me?.email],
  );

  const loadMessages = useCallback(
    async (
      conversationId: string,
      options?: { showLoading?: boolean },
    ): Promise<void> => {
      if (options?.showLoading !== false) {
        setMessagesLoading(true);
        setMessagesError(null);
      }
      try {
        const page = await session.request<{
          messages: ChatMessage[];
          has_more: boolean;
          next_before_id: number | null;
          total_messages: number;
        }>(`/api/customer/conversations/${conversationId}/messages?limit=${MESSAGES_PAGE_SIZE}`);
        if (activeIdRef.current !== conversationId) return;
        setMessages(page.messages.map((item) => ({ ...item })));
        setHasOlderMessages(page.has_more);
        setNextBeforeId(page.next_before_id);
        setMessagesError(null);
      } catch (caught: unknown) {
        if (activeIdRef.current === conversationId) {
          setMessagesError(errorText(caught, 'Could not load this conversation.'));
          setMessages([]);
        }
      } finally {
        if (activeIdRef.current === conversationId) setMessagesLoading(false);
      }
    },
    [session],
  );

  const loadConversations = useCallback(
    async (
      options?: { reset?: boolean; requestSearch?: string },
    ): Promise<ChatConversation[]> => {
      const reset = options?.reset !== false;
      const requestSearch = options?.requestSearch ?? '';
      const offset = reset ? 0 : listOffset;
      const params = new URLSearchParams({
        assistant_type: assistantType,
        limit: String(CONVERSATIONS_PAGE_SIZE),
        offset: String(offset),
      });
      if (companyId !== null) params.set('company_id', String(companyId));
      if (requestSearch.trim()) params.set('search', requestSearch.trim());
      setListLoading(reset);
      setListError(null);
      try {
        const result = await session.request<{
          conversations: ChatConversation[];
          total: number;
          has_more: boolean;
        }>(`/api/customer/conversations?${params.toString()}`);
        const rows = (result.conversations || []).filter(
          (item) =>
            item.assistant_type === assistantType &&
            (companyId === null || item.company_id === companyId),
        );
        setConversations((current) => (reset ? rows : [...current, ...rows]));
        setListHasMore(result.has_more);
        setListOffset(reset ? rows.length : offset + rows.length);
        setListTotal(result.total);
        return rows;
      } catch (caught: unknown) {
        setListError(errorText(caught, 'Could not load chat history.'));
        return [];
      } finally {
        setListLoading(false);
      }
    },
    [assistantType, companyId, listOffset, session],
  );

  const createConversation = useCallback(async (): Promise<ChatConversation | null> => {
    try {
      const created = await session.request<ChatConversation>('/api/customer/conversations', {
        method: 'POST',
        body: JSON.stringify(
          companyId === null
            ? { assistant_type: 'general' }
            : { assistant_type: 'company_support', company_id: companyId },
        ),
      });
      return created;
    } catch (caught: unknown) {
      setListError(errorText(caught, 'Could not start a new chat.'));
      return null;
    }
  }, [companyId, session]);

  // One-time initialization per workspace scope. Guarded by a ref so rerenders
  // never create duplicate conversations.
  useEffect(() => {
    if (startupRef.current) return;
    startupRef.current = true;
    let active = true;
    const initialize = async () => {
      setListLoading(true);
      try {
        const params = new URLSearchParams({
          assistant_type: assistantType,
          limit: String(CONVERSATIONS_PAGE_SIZE),
          offset: '0',
        });
        if (companyId !== null) params.set('company_id', String(companyId));
        const result = await session.request<{
          conversations: ChatConversation[];
          total: number;
          has_more: boolean;
        }>(`/api/customer/conversations?${params.toString()}`);
        if (!active) return;
        const rows = (result.conversations || []).filter(
          (item) =>
            item.assistant_type === assistantType &&
            (companyId === null || item.company_id === companyId),
        );
        setConversations(rows);
        setListHasMore(result.has_more);
        setListOffset(rows.length);
        setListTotal(result.total);
        setListLoading(false);
        const preferred = readStoredConversation(scope, authState.me?.email);
        const chosen =
          rows.find((row) => row.id === preferred) ?? rows[0] ?? (await createConversation());
        if (!active || !chosen) return;
        if (!rows.some((row) => row.id === chosen.id)) {
          setConversations((current) => [chosen, ...current]);
          setListTotal((value) => value + 1);
        }
        setCurrentId(chosen.id);
        await loadMessages(chosen.id);
      } catch (caught: unknown) {
        if (!active) return;
        setListLoading(false);
        setListError(errorText(caught, 'Could not load chat history.'));
      }
    };
    void initialize();
    return () => {
      active = false;
      abortRef.current?.abort();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Company support metadata (relationship, verification, active order).
  useEffect(() => {
    if (companyId === null) return;
    let active = true;
    void session
      .request<CustomerRelationship[]>('/api/customer/relationships')
      .then((rows) => {
        if (!active) return;
        const match = rows.find((row) => row.company_id === companyId) ?? null;
        setRelationship(match);
        setVerified(match ? match.code_verified : false);
      })
      .catch(() => {
        /* verification state stays unknown until the customer acts */
      });
    void session
      .request<CustomerOrderSummary[]>(`/api/customer/orders?company_id=${companyId}`)
      .then(async (rows) => {
        const candidate = rows.find((row) =>
          ['draft', 'quotation_requested', 'quotation_sent', 'pending_payment'].includes(row.status),
        );
        if (!candidate) return null;
        return session.request<CustomerOrder>(`/api/customer/orders/${candidate.id}`);
      })
      .then((order) => {
        if (active && order) setActiveOrder(order);
      })
      .catch(() => {
        /* the active-order card is optional */
      });
    return () => {
      active = false;
    };
  }, [companyId, session]);

  useEffect(() => {
    if (!busy) return;
    const id = setInterval(() => setElapsed((value) => value + 1), 1000);
    return () => clearInterval(id);
  }, [busy]);

  useEffect(() => {
    const element = scrollRef.current;
    if (element) element.scrollTop = element.scrollHeight;
  }, [messages, streamText, mobileView]);

  const openConversation = async (conversationId: string) => {
    if (busy) {
      abortRef.current?.abort();
      setBusy(false);
      setNotice('Previous response cancelled.');
    }
    setCurrentId(conversationId);
    setMobileView('chat');
    setError(null);
    setNotice(null);
    setRecommendations([]);
    await loadMessages(conversationId);
  };

  const startNewChat = async () => {
    if (busy) return;
    setError(null);
    setNotice(null);
    setActionError(null);
    setRecommendations([]);
    setShowVerify(false);
    setNeedsVerification(false);
    setVerifyNotice(null);
    const created = await createConversation();
    if (!created) return;
    setConversations((current) => [created, ...current]);
    setListTotal((value) => value + 1);
    setCurrentId(created.id);
    setMessages([]);
    setHasOlderMessages(false);
    setNextBeforeId(null);
    setMessagesError(null);
    setMessagesLoading(false);
    setStreamText('');
    setMobileView('chat');
    composerRef.current?.focus();
  };

  const loadOlderMessages = async () => {
    if (!activeId || !hasOlderMessages || nextBeforeId === null || olderLoading) return;
    setOlderLoading(true);
    try {
      const page = await session.request<{
        messages: ChatMessage[];
        has_more: boolean;
        next_before_id: number | null;
      }>(
        `/api/customer/conversations/${activeId}/messages?limit=${MESSAGES_PAGE_SIZE}&before_id=${nextBeforeId}`,
      );
      if (activeIdRef.current !== activeId) return;
      setMessages((current) => {
        const seen = new Set(current.map((item) => item.id));
        const older = page.messages.filter((item) => !seen.has(item.id));
        return [...older, ...current];
      });
      setHasOlderMessages(page.has_more);
      setNextBeforeId(page.next_before_id);
    } catch (caught: unknown) {
      setMessagesError(errorText(caught, 'Could not load older messages.'));
    } finally {
      setOlderLoading(false);
    }
  };

  const loadMoreConversations = async () => {
    if (!listHasMore || listLoading) return;
    await loadConversations({ reset: false });
  };

  const applyStreamEvent = (event: ChatStreamEvent, context: {
    convId: string;
    collected: { value: string };
    finished: { value: boolean };
    streamError: { value: string | null };
  }) => {
    if (event.type === 'meta') {
      if (event.conversation_id) {
        setCurrentId(event.conversation_id);
        context.convId = event.conversation_id;
      }
      if (event.title) {
        setConversations((current) =>
          current.map((item) =>
            item.id === (event.conversation_id || context.convId)
              ? { ...item, title: event.title as string }
              : item,
          ),
        );
      }
      if (typeof event.verified === 'boolean') setVerified(event.verified);
    } else if (event.type === 'delta') {
      context.collected.value += event.content ?? '';
      setStreamText(context.collected.value);
    } else if (event.type === 'error') {
      context.streamError.value = event.detail || 'The assistant could not answer right now.';
    } else if (event.type === 'done') {
      context.finished.value = true;
      if (event.title) {
        setConversations((current) =>
          current.map((item) =>
            item.id === (event.conversation_id || context.convId)
              ? { ...item, title: event.title as string }
              : item,
          ),
        );
      }
      if (typeof event.verified === 'boolean') setVerified(event.verified);
      if (event.order) setActiveOrder(event.order);
      if (event.intent === 'payment_verification_required') setNeedsVerification(true);
      if (event.recommendations) setRecommendations(event.recommendations);
    }
  };

  const send = async (event?: React.FormEvent, options?: { text?: string; appendUser?: boolean }) => {
    event?.preventDefault();
    const text = (options?.text ?? input).trim();
    if (!text || busy || !activeId) return;
    const convId = activeId;
    const appendUser = options?.appendUser !== false;
    setBusy(true);
    setElapsed(0);
    setError(null);
    setNotice(null);
    setOrderError(null);
    setStreamText('');
    if (appendUser) {
      setMessages((current) => [...current, { role: 'user', content: text, pending: true }]);
    }
    setInput('');
    const controller = new AbortController();
    abortRef.current = controller;
    const collected = { value: '' };
    const finished = { value: false };
    const streamError = { value: null as string | null };
    let doneEvent: ChatStreamEvent | null = null;
    let contextConvId = convId;
    const path = isCompany
      ? `/api/customer/companies/${companyId}/support/stream`
      : '/api/customer/discovery/stream';
    const body = isCompany
      ? JSON.stringify({ message: text, conversation_id: convId })
      : JSON.stringify({ message: text, conversation_id: convId });

    const finalizeInterrupted = (partialText: string, suffix: string) => {
      if (partialText.trim()) {
        setMessages((current) => [
          ...current,
          { role: 'assistant', content: `${partialText.trim()}\n\n${suffix}` },
        ]);
      }
    };

    try {
      await session.stream<ChatStreamEvent>(
        path,
        { method: 'POST', body },
        {
          signal: controller.signal,
          onEvent: (streamEvent) => {
            if (streamEvent.type === 'done') doneEvent = streamEvent;
            applyStreamEvent(streamEvent, {
              convId: contextConvId,
              collected,
              finished,
              streamError,
            });
            if (streamEvent.conversation_id) contextConvId = streamEvent.conversation_id;
          },
        },
      );
      if (streamError.value) {
        setError(streamError.value);
        finalizeInterrupted(collected.value, '(Response interrupted before completion.)');
        setStreamText('');
        return;
      }
      const content = collected.value.trim();
      if (!content || !finished.value) {
        setError(
          finished.value
            ? 'The assistant returned no answer. Please try again.'
            : 'The assistant response ended before completion. Please try again.',
        );
        finalizeInterrupted(content, '(Response interrupted before completion.)');
        setStreamText('');
        return;
      }
      setMessages((current) => [
        ...current.map((item) => (item.pending ? { ...item, pending: false } : item)),
        {
          role: 'assistant',
          content,
          intent: doneEvent?.intent ?? null,
          order_ref: doneEvent?.order?.order_ref ?? null,
        },
      ]);
      setStreamText('');
      if (isCompany) {
        if (relationship && verified !== true && /customer code|verification/i.test(content)) {
          setNeedsVerification(true);
        }
        if (!relationship) {
          void session
            .request<CustomerRelationship[]>('/api/customer/relationships')
            .then((rows) => {
              const match = rows.find((row) => row.company_id === companyId) ?? null;
              if (match) {
                setRelationship(match);
                setVerified(match.code_verified);
              }
            })
            .catch(() => {
              /* relationship refresh is best-effort */
            });
        }
      }
      // Reconcile with persisted rows so ids, timestamps and titles survive refresh.
      void loadMessages(contextConvId, { showLoading: false });
      void loadConversations({ reset: true });
    } catch (caught: unknown) {
      if (caught instanceof CustomerRequestAbortedError) {
        finalizeInterrupted(collected.value, '(Request cancelled before completion.)');
        setNotice('Response cancelled.');
      } else {
        setError(errorText(caught, isCompany ? 'Support is unavailable right now.' : 'The assistant could not answer right now.'));
        finalizeInterrupted(collected.value, '(Response interrupted before completion.)');
      }
      setStreamText('');
    } finally {
      abortRef.current = null;
      setBusy(false);
    }
  };

  const retry = () => {
    const lastUser = [...messages].reverse().find((item) => item.role === 'user');
    if (!lastUser || busy) return;
    setMessages((current) => {
      const trimmed = [...current];
      while (trimmed.length && trimmed[trimmed.length - 1].role !== 'user') trimmed.pop();
      return trimmed;
    });
    void send(undefined, { text: lastUser.content, appendUser: false });
  };

  const cancelStream = () => abortRef.current?.abort();

  const submitVerification = async (formEvent: React.FormEvent) => {
    formEvent.preventDefault();
    const value = code.trim().toUpperCase();
    if (!value || verifying || companyId === null) return;
    setVerifying(true);
    setVerifyError(null);
    setVerifyNotice(null);
    try {
      const result = await session.request<{ verified: boolean; company_id: number }>(
        `/api/customer/companies/${companyId}/verify-code`,
        { method: 'POST', body: JSON.stringify({ customer_code: value }) },
      );
      if (result.verified) {
        setVerified(true);
        setRelationship((current) =>
          current
            ? { ...current, code_verified: true, code_verified_at: new Date().toISOString() }
            : current,
        );
        setCode('');
        setVerifyNotice('Customer code verified by the backend. Purchase-specific help is now enabled.');
        setShowVerify(false);
        setNeedsVerification(false);
      } else {
        setVerifyError('That code could not be verified for this company.');
      }
    } catch (caught: unknown) {
      setVerifyError(errorText(caught, 'That code could not be verified for this company.'));
    } finally {
      setVerifying(false);
    }
  };

  const actOnOrder = async (action: 'confirm' | 'cancel' | 'accept') => {
    if (!activeOrder || orderBusy) return;
    setOrderBusy(action);
    setOrderError(null);
    try {
      let updated: CustomerOrder;
      if (action === 'confirm') {
        updated = await session.request<CustomerOrder>(
          `/api/customer/orders/${activeOrder.id}/confirm`,
          { method: 'POST' },
        );
      } else if (action === 'accept') {
        updated = await session.request<CustomerOrder>(
          `/api/customer/orders/${activeOrder.id}/accept-quotation`,
          { method: 'POST' },
        );
      } else {
        updated = await session.request<CustomerOrder>(
          `/api/customer/orders/${activeOrder.id}/cancel`,
          { method: 'POST', body: JSON.stringify({ reason: 'Cancelled by customer in support chat.' }) },
        );
      }
      setActiveOrder(updated);
      setNotice(`${updated.order_ref} is now: ${statusLabel(updated.status)}. ${paymentLabel(updated.payment_status)}.`);
    } catch (caught: unknown) {
      setOrderError(errorText(caught, 'The order action failed. Please try again.'));
    } finally {
      setOrderBusy(null);
    }
  };

  const confirmDeleteConversation = async () => {
    if (!pendingDelete || deleting) return;
    setDeleting(true);
    setActionError(null);
    try {
      await session.request(`/api/customer/conversations/${pendingDelete.id}`, { method: 'DELETE' });
      const remaining = conversations.filter((item) => item.id !== pendingDelete.id);
      setConversations(remaining);
      setListTotal((value) => Math.max(0, value - 1));
      if (activeId === pendingDelete.id) {
        if (remaining[0]) {
          await openConversation(remaining[0].id);
        } else {
          const created = await createConversation();
          if (created) {
            setConversations([created]);
            setCurrentId(created.id);
            setMessages([]);
            setHasOlderMessages(false);
            setNextBeforeId(null);
          }
        }
      }
      setPendingDelete(null);
    } catch (caught: unknown) {
      setActionError(errorText(caught, 'Could not delete this conversation.'));
    } finally {
      setDeleting(false);
    }
  };

  const submitRename = async (renameEvent: React.FormEvent) => {
    renameEvent.preventDefault();
    if (!pendingRename || renaming) return;
    const nextTitle = renameValue.trim();
    if (!nextTitle) return;
    setRenaming(true);
    setActionError(null);
    try {
      const updated = await session.request<ChatConversation>(
        `/api/customer/conversations/${pendingRename.id}`,
        { method: 'PATCH', body: JSON.stringify({ title: nextTitle }) },
      );
      setConversations((current) =>
        current.map((item) => (item.id === updated.id ? { ...item, title: updated.title } : item)),
      );
      setPendingRename(null);
    } catch (caught: unknown) {
      setActionError(errorText(caught, 'Could not rename this conversation.'));
    } finally {
      setRenaming(false);
    }
  };

  const filteredConversations = useMemo(() => {
    const term = search.trim().toLowerCase();
    if (!term) return conversations;
    return conversations.filter((item) => item.title.toLowerCase().includes(term));
  }, [conversations, search]);

  const activeConversation = conversations.find((item) => item.id === activeId) ?? null;
  const headerTitle = isCompany
    ? `${company.name} support`
    : 'AI assistant';
  const headerSubtitle = isCompany
    ? 'Company AI assistant · fictional demo company'
    : 'Public catalogue assistant · no private orders or codes';
  const showOrderCard =
    isCompany &&
    activeOrder !== null &&
    ['draft', 'quotation_requested', 'quotation_sent', 'pending_payment'].includes(activeOrder.status);
  const activeOrderQuoteBased = activeOrder?.items.some((item) => item.is_quote_based) ?? false;

  const historyContent = (
    <div className="flex h-full min-h-0 min-w-0 flex-col bg-ink-950">
      <div className="flex items-center gap-2 border-b border-ink-800 px-3 py-3">
        <History className="h-4 w-4 shrink-0 text-brand-400" />
        <h2 className="min-w-0 flex-1 truncate text-xs font-semibold text-ink-100">Chat history</h2>
        <button
          type="button"
          onClick={() => void startNewChat()}
          disabled={busy}
          aria-label="Start New Chat"
          className="sp-btn-primary shrink-0 px-2.5 py-1.5 text-[10px] disabled:opacity-50"
        >
          <Plus className="h-3.5 w-3.5" /> New Chat
        </button>
        <button
          type="button"
          onClick={() => setMobileView('chat')}
          aria-label="Back to chat"
          className="rounded-lg border border-ink-700 p-1.5 text-ink-300 hover:bg-ink-800 md:hidden"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
        </button>
      </div>
      <div className="border-b border-ink-800 px-3 py-2">
        <label className="sr-only" htmlFor={`chat-history-search-${scope}`}>
          Search conversations
        </label>
        <div className="flex min-w-0 items-center gap-2 rounded-xl border border-ink-800 bg-ink-900/60 px-2.5">
          <Search className="h-3.5 w-3.5 shrink-0 text-ink-500" />
          <input
            id={`chat-history-search-${scope}`}
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search conversations"
            className="min-w-0 flex-1 bg-transparent py-1.5 text-[11px] text-ink-100 placeholder-ink-500 outline-none"
          />
        </div>
      </div>
      {listError && (
        <div role="alert" className="m-2 rounded-xl border border-rose-500/30 bg-rose-500/10 p-2 text-[10px] text-rose-200">
          <p>{listError}</p>
          <button
            type="button"
            onClick={() => void loadConversations({ reset: true })}
            className="mt-1 inline-flex items-center gap-1 underline"
          >
            <RefreshCw className="h-3 w-3" /> Retry
          </button>
        </div>
      )}
      <div className="min-h-0 flex-1 overflow-y-auto p-2">
        {listLoading && conversations.length === 0 && (
          <p className="flex items-center gap-2 px-2 py-4 text-[11px] text-ink-400">
            <Loader2 className="h-3.5 w-3.5 animate-spin" /> Loading conversations…
          </p>
        )}
        {!listLoading && filteredConversations.length === 0 && (
          <p className="px-2 py-4 text-[11px] text-ink-500">
            {search.trim() ? 'No conversations match your search.' : 'No conversations yet. Start a New Chat.'}
          </p>
        )}
        <ul className="space-y-1">
          {filteredConversations.map((item) => {
            const selected = item.id === activeId;
            return (
              <li key={item.id} className="min-w-0">
                <div
                  className={`flex min-w-0 items-center gap-1 rounded-xl border px-2 py-1.5 ${
                    selected
                      ? 'border-brand-500/40 bg-brand-500/10'
                      : 'border-transparent hover:border-ink-800 hover:bg-ink-900/60'
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => void openConversation(item.id)}
                    aria-current={selected ? 'true' : undefined}
                    className="min-w-0 flex-1 text-left"
                  >
                    <span className="block truncate text-[11px] font-medium text-ink-100">
                      {item.title}
                    </span>
                    <span className="mt-0.5 block truncate text-[9px] text-ink-500">
                      {item.company_name
                        ? `${item.company_name} · ${relativeTime(item.last_message_at || item.updated_at)}`
                        : `General assistant · ${relativeTime(item.last_message_at || item.updated_at)}`}
                    </span>
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setPendingRename(item);
                      setRenameValue(item.title);
                      setActionError(null);
                    }}
                    aria-label={`Rename conversation ${item.title}`}
                    title="Rename conversation"
                    className="shrink-0 rounded-lg p-1 text-ink-500 hover:bg-ink-800 hover:text-ink-100"
                  >
                    <Pencil className="h-3 w-3" />
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setPendingDelete(item);
                      setActionError(null);
                    }}
                    aria-label={`Delete conversation ${item.title}`}
                    title="Delete conversation"
                    className="shrink-0 rounded-lg p-1 text-ink-500 hover:bg-rose-500/15 hover:text-rose-300"
                  >
                    <Trash2 className="h-3 w-3" />
                  </button>
                </div>
              </li>
            );
          })}
        </ul>
        {listHasMore && !search.trim() && (
          <button
            type="button"
            onClick={() => void loadMoreConversations()}
            disabled={listLoading}
            className="mt-2 w-full rounded-xl border border-ink-800 py-1.5 text-[10px] text-ink-300 hover:bg-ink-900"
          >
            {listLoading ? 'Loading…' : `Load more (${Math.max(0, listTotal - conversations.length)} remaining)`}
          </button>
        )}
      </div>
      <p className="border-t border-ink-800 px-3 py-2 text-[9px] text-ink-500">
        {listTotal} saved conversation{listTotal === 1 ? '' : 's'} · private to your account
      </p>
    </div>
  );

  return (
    <div
      className="fixed inset-0 z-[80] h-[100dvh] w-full max-w-full overflow-hidden bg-ink-950 text-ink-100"
      style={{
        paddingTop: 'env(safe-area-inset-top)',
        paddingBottom: 'env(safe-area-inset-bottom)',
      }}
    >
      <div className="flex h-full w-full min-w-0 overflow-hidden">
        <aside
          aria-label="Chat history sidebar"
          className="hidden h-full w-64 shrink-0 border-r border-ink-800 md:flex lg:w-72"
        >
          {historyContent}
        </aside>

        {mobileView === 'history' && (
          <div className="absolute inset-0 z-20 h-full w-full md:hidden">{historyContent}</div>
        )}

        <section className="flex h-full min-h-0 min-w-0 flex-1 flex-col bg-ink-950">
          <header className="flex shrink-0 items-center gap-2 border-b border-ink-800 bg-ink-950/95 px-3 py-2.5 sm:px-4">
            <button
              type="button"
              onClick={() => setMobileView('history')}
              aria-label="Open chat history"
              className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-ink-700 px-2 py-1.5 text-[10px] text-ink-300 hover:bg-ink-800 md:hidden"
            >
              <History className="h-3.5 w-3.5" /> History
            </button>
            {isCompany ? (
              <MessageSquare className="hidden h-4 w-4 shrink-0 text-brand-400 sm:block" />
            ) : (
              <Sparkles className="hidden h-4 w-4 shrink-0 text-brand-400 sm:block" />
            )}
            <div className="min-w-0 flex-1">
              <h1 className="truncate text-xs font-semibold text-ink-100 sm:text-sm">
                {activeConversation?.title && activeConversation.title !== 'New Conversation'
                  ? activeConversation.title
                  : headerTitle}
              </h1>
              <p className="truncate text-[9px] uppercase tracking-wider text-ink-500">
                {headerSubtitle}
              </p>
            </div>
            <button
              type="button"
              onClick={() => void startNewChat()}
              disabled={busy}
              aria-label="New Chat"
              className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-ink-700 px-2 py-1.5 text-[10px] text-ink-200 hover:bg-ink-800 disabled:opacity-50"
            >
              <Plus className="h-3.5 w-3.5" /> <span className="hidden sm:inline">New Chat</span>
            </button>
            <button
              type="button"
              onClick={() => {
                abortRef.current?.abort();
                onClose();
              }}
              className="shrink-0 rounded-lg border border-ink-700 px-2.5 py-1.5 text-[10px] text-ink-300 hover:bg-ink-800"
            >
              Close
            </button>
          </header>

          <div
            ref={scrollRef}
            className="sp-chat-content min-h-0 flex-1 space-y-3 overflow-y-auto overscroll-contain px-3 py-3 sm:px-4"
          >
            {isCompany && (
              <div className="rounded-xl border border-ink-800 bg-ink-900/30 p-2.5 text-[9px] leading-relaxed text-ink-400">
                <div className="font-semibold uppercase tracking-wider text-ink-500">
                  Verification states
                </div>
                <div className="mt-1 flex flex-wrap gap-x-3 gap-y-0.5">
                  <span>Company relationship:</span>
                  <span className="min-w-0 break-words text-ink-300">
                    {relationship ? 'Linked' : 'Not linked (created only when you place an order)'}
                  </span>
                </div>
                <div className="flex flex-wrap gap-x-3 gap-y-0.5">
                  <span>Customer code:</span>
                  <span className={verified ? 'text-emerald-300' : 'text-ink-300'}>
                    {verified === true
                      ? 'Verified by the backend'
                      : verifying
                        ? 'Verifying…'
                        : 'Not verified — general support available'}
                  </span>
                </div>
                <details
                  open={showVerify || needsVerification}
                  className="mt-1 [&>summary]:cursor-pointer [&>summary]:text-ink-500"
                >
                  <summary>Session &amp; verification details</summary>
                  <div className="mt-1 flex flex-wrap justify-between gap-x-3 gap-y-0.5">
                    <span>Account session:</span>
                    <span className="min-w-0 break-all text-ink-300">
                      Signed in{authState.me?.email ? ` as ${authState.me.email}` : ''}
                    </span>
                  </div>
                  <div className="flex flex-wrap justify-between gap-x-3 gap-y-0.5">
                    <span>Email address:</span>
                    <span className="text-ink-300">
                      {authState.me?.email_verified ? 'Verified' : 'Not verified'}
                    </span>
                  </div>
                  {relationship && verified !== true && !showVerify && (
                    <button
                      type="button"
                      onClick={() => setShowVerify(true)}
                      className="mt-1 inline-flex items-center gap-1 rounded-lg border border-ink-700 px-2 py-0.5 text-[9px] text-ink-300 hover:bg-ink-800 hover:text-ink-100"
                    >
                      <ShieldCheck className="h-3 w-3" /> Verify customer code
                    </button>
                  )}
                </details>
                {relationship && verified !== true && (showVerify || needsVerification) && (
                  <form
                    onSubmit={submitVerification}
                    className="mt-2 space-y-2 rounded-xl border border-amber-500/25 bg-amber-500/5 p-2.5"
                  >
                    <label
                      htmlFor={`support-customer-code-${companyId}`}
                      className="block text-[10px] font-medium text-ink-200"
                    >
                      Verify customer code for {company?.name}
                    </label>
                    <p className="text-[9px] leading-relaxed text-ink-500">
                      Enter the code provided by the company to unlock purchase-specific help. It is
                      checked by the backend and never sent to the AI model. Company profile questions
                      work without it.
                    </p>
                    <div className="flex min-w-0 flex-wrap gap-2">
                      <input
                        id={`support-customer-code-${companyId}`}
                        value={code}
                        onChange={(event) => setCode(event.target.value.toUpperCase())}
                        placeholder="Company customer code"
                        autoComplete="off"
                        className="min-w-0 flex-1 rounded-xl border border-ink-700 bg-ink-950/70 px-3 py-2 font-mono text-[11px] text-ink-100 placeholder-ink-500 outline-none focus:border-brand-400/60"
                      />
                      <button
                        type="submit"
                        disabled={verifying || !code.trim()}
                        className="sp-btn-primary shrink-0 px-2.5 py-2 text-[10px]"
                      >
                        {verifying ? (
                          <Loader2 className="h-3 w-3 animate-spin" />
                        ) : (
                          <ShieldCheck className="h-3 w-3" />
                        )}
                        Verify code
                      </button>
                    </div>
                    {verifyError && (
                      <p role="alert" className="text-[10px] text-rose-300">
                        {verifyError}
                      </p>
                    )}
                  </form>
                )}
                {verifyNotice && <p className="mt-1 text-[10px] text-emerald-300">{verifyNotice}</p>}
              </div>
            )}

            {hasOlderMessages && (
              <button
                type="button"
                onClick={() => void loadOlderMessages()}
                disabled={olderLoading}
                className="mx-auto block rounded-xl border border-ink-800 px-3 py-1.5 text-[10px] text-ink-300 hover:bg-ink-900"
              >
                {olderLoading ? 'Loading older messages…' : 'Load older messages'}
              </button>
            )}
            {messagesError && (
              <p role="alert" className="text-[10px] text-rose-300">
                {messagesError}
              </p>
            )}
            {messagesLoading && (
              <p className="flex items-center gap-2 text-[10px] text-ink-500">
                <Loader2 className="h-3 w-3 animate-spin" /> Loading conversation…
              </p>
            )}
            {!messagesLoading && messages.length === 0 && !busy && (
              <div className="mx-auto max-w-md space-y-2 py-8 text-center">
                {isCompany ? (
                  <>
                    <MessageSquare className="mx-auto h-6 w-6 text-brand-400" />
                    <h2 className="text-sm font-semibold">Ask {company?.name}</h2>
                    <p className="text-[11px] leading-relaxed text-ink-400">
                      Ask about services, pricing, company owners or an existing purchase, or say
                      “order the Business Website package” to prepare a draft.
                    </p>
                  </>
                ) : (
                  <>
                    <Sparkles className="mx-auto h-6 w-6 text-brand-400" />
                    <h2 className="text-sm font-semibold">Tell me what you need</h2>
                    <p className="text-[11px] leading-relaxed text-ink-400">
                      For example: “I need a website for my shop”, “I need a logo and brand
                      identity”, or “I need AI automation for my business”. The global assistant uses
                      the public demo catalogue and cannot see your private orders or customer codes.
                    </p>
                  </>
                )}
              </div>
            )}
            {messages.map((message, index) => (
              <div
                key={message.id ?? `${message.role}-${index}`}
                className={`max-w-[min(88%,680px)] min-w-0 rounded-2xl px-3 py-2 text-[11px] leading-relaxed sm:text-xs ${
                  message.role === 'user'
                    ? 'ml-auto bg-brand-500/15 text-brand-100'
                    : 'border border-ink-800 bg-ink-900/60 text-ink-200'
                }`}
              >
                <div className="whitespace-pre-wrap break-words rounded-2xl [overflow-wrap:anywhere]">
                  {renderChatContent(message.content)}
                </div>
                {(message.order_ref || message.created_at) && (
                  <div className="mt-1.5 flex flex-wrap items-center gap-2 text-[9px] text-ink-500">
                    {message.order_ref && (
                      <span className="break-all font-mono text-brand-300">{message.order_ref}</span>
                    )}
                    {message.created_at && <span>{relativeTime(message.created_at)}</span>}
                  </div>
                )}
              </div>
            ))}
            {busy && streamText && (
              <div className="max-w-[min(88%,680px)] min-w-0 whitespace-pre-wrap break-words rounded-2xl border border-ink-800 bg-ink-900/60 px-3 py-2 text-[11px] leading-relaxed text-ink-200 [overflow-wrap:anywhere]">
                {renderChatContent(streamText)}
                <span className="ml-0.5 inline-block h-3 w-1 animate-pulse bg-brand-400 align-middle" />
              </div>
            )}
            {busy && (
              <div className="flex flex-wrap items-center gap-2 text-[10px] text-ink-500">
                <Loader2 className="h-3 w-3 animate-spin" />
                {streamText
                  ? `Receiving answer… ${elapsed}s`
                  : isCompany
                    ? `Contacting ${company?.name} assistant… ${elapsed}s`
                    : `Thinking with the company catalogue… ${elapsed}s`}
                <button
                  type="button"
                  onClick={cancelStream}
                  className="inline-flex items-center gap-1 rounded-lg border border-ink-700 px-2 py-0.5 text-[9px] text-ink-300 hover:bg-ink-800 hover:text-ink-100"
                >
                  <XCircle className="h-3 w-3" /> Cancel
                </button>
              </div>
            )}
            {showOrderCard && activeOrder && (
              <div className="rounded-xl border border-brand-500/25 bg-brand-500/5 p-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="break-all font-mono text-[10px] text-brand-200">
                    {activeOrder.order_ref}
                  </span>
                  <span
                    className={`rounded-full border px-2 py-0.5 text-[9px] ${statusClass(activeOrder.status)}`}
                  >
                    {statusLabel(activeOrder.status)}
                  </span>
                </div>
                <div className="mt-1 break-words text-[11px] font-medium text-ink-100">
                  {orderItemLabel(activeOrder)}
                </div>
                <div className="mt-0.5 text-[10px] leading-relaxed text-ink-400">
                  {activeOrder.status === 'draft' && (
                    <>
                      Draft only — nothing has been submitted or charged yet.{' '}
                      {activeOrderQuoteBased
                        ? 'Confirming submits a quotation request.'
                        : 'Confirming submits the order request.'}
                    </>
                  )}
                  {activeOrder.status === 'quotation_requested' &&
                    'Quotation requested — waiting for the company to prepare a manual quotation. No payment has been taken.'}
                  {activeOrder.status === 'quotation_sent' && (
                    <>
                      Manual quotation:{' '}
                      <span className="font-mono text-brand-200">
                        {money(activeOrder.quotation_amount_cents ?? 0, activeOrder.currency)}
                      </span>
                      . Accepting moves it to manual/offline payment; no online payment is taken.
                    </>
                  )}
                  {activeOrder.status === 'pending_payment' &&
                    'Submitted — payment is manual/offline with the company. No online payment has been taken or confirmed.'}
                </div>
                {activeOrder.quotation_notes && activeOrder.status === 'quotation_sent' && (
                  <p className="mt-2 whitespace-pre-wrap break-words rounded-lg border border-ink-800 bg-ink-950/50 p-2 text-[10px] text-ink-300">
                    {activeOrder.quotation_notes}
                  </p>
                )}
                <div className="mt-2 flex flex-wrap gap-2">
                  {activeOrder.status === 'draft' && (
                    <button
                      type="button"
                      disabled={orderBusy !== null}
                      onClick={() => void actOnOrder('confirm')}
                      className="sp-btn-primary px-2.5 py-1.5 text-[10px]"
                    >
                      {orderBusy === 'confirm' ? (
                        <Loader2 className="h-3 w-3 animate-spin" />
                      ) : (
                        <CheckCircle2 className="h-3 w-3" />
                      )}
                      Confirm and submit
                    </button>
                  )}
                  {activeOrder.status === 'quotation_sent' && (
                    <button
                      type="button"
                      disabled={orderBusy !== null}
                      onClick={() => void actOnOrder('accept')}
                      className="sp-btn-primary px-2.5 py-1.5 text-[10px]"
                    >
                      {orderBusy === 'accept' ? (
                        <Loader2 className="h-3 w-3 animate-spin" />
                      ) : (
                        <CheckCircle2 className="h-3 w-3" />
                      )}
                      Accept quotation
                    </button>
                  )}
                  {['draft', 'quotation_requested', 'quotation_sent', 'pending_payment'].includes(
                    activeOrder.status,
                  ) && (
                    <button
                      type="button"
                      disabled={orderBusy !== null}
                      onClick={() => void actOnOrder('cancel')}
                      className="sp-btn-secondary px-2.5 py-1.5 text-[10px]"
                    >
                      {orderBusy === 'cancel' ? (
                        <Loader2 className="h-3 w-3 animate-spin" />
                      ) : (
                        <XCircle className="h-3 w-3" />
                      )}
                      {activeOrder.status === 'draft' ? 'Discard draft' : 'Cancel order'}
                    </button>
                  )}
                </div>
                {orderError && (
                  <p role="alert" className="mt-2 text-[10px] text-rose-300">
                    {orderError}
                  </p>
                )}
              </div>
            )}
            {isCompany && verified === true && (
              <p className="inline-flex items-center gap-1 rounded-full border border-brand-500/25 bg-brand-500/10 px-2 py-0.5 text-[9px] text-brand-300">
                <CheckCircle2 className="h-3 w-3" /> Customer code verified by the backend
              </p>
            )}
            {!isCompany && recommendations.length > 0 && !busy && (
              <div className="flex flex-wrap gap-1.5 border-t border-ink-800 pt-2">
                {recommendations.map((recommendation) => (
                  <button
                    key={recommendation.company_id}
                    type="button"
                    onClick={() => onOpenCompany?.(recommendation.company_id)}
                    className="max-w-full truncate rounded-full border border-brand-500/25 bg-brand-500/10 px-2 py-0.5 text-[10px] text-brand-200 hover:bg-brand-500/20"
                  >
                    {recommendation.company_name}
                  </button>
                ))}
              </div>
            )}
            {notice && <p className="text-[10px] text-ink-400">{notice}</p>}
            {error && (
              <div role="alert" className="space-y-1 text-[10px] text-rose-300">
                <p>{error}</p>
                {!busy && messages.some((item) => item.role === 'user') && (
                  <button
                    type="button"
                    onClick={retry}
                    className="inline-flex items-center gap-1 rounded-lg border border-rose-500/30 px-2 py-1 text-[10px] text-rose-200 hover:bg-rose-500/10"
                  >
                    <RefreshCw className="h-3 w-3" /> Retry
                  </button>
                )}
              </div>
            )}
            <p className="flex items-start gap-1 rounded-lg border border-ink-800/70 bg-ink-950/40 px-2 py-1.5 text-[9px] leading-relaxed text-ink-500">
              <ShieldCheck className="mt-0.5 h-3 w-3 shrink-0 text-ink-500" />
              {isCompany
                ? "Answers use this company's catalogue and your verified records only. Order drafts need your explicit confirmation; no online payment exists in this demo."
                : 'Answers use the public demonstration catalogue only and cannot see your private orders or customer codes.'}
            </p>
          </div>

          <form
            onSubmit={(formEvent) => void send(formEvent)}
            className="shrink-0 space-y-1.5 border-t border-ink-800 bg-ink-950 px-3 py-2.5 sm:px-4"
            style={{ paddingBottom: 'max(0.625rem, env(safe-area-inset-bottom))' }}
          >
            <div className="flex min-w-0 items-end gap-2">
              <label
                className="sr-only"
                htmlFor={isCompany ? `company-support-message-${companyId}` : 'customer-global-assistant-input'}
              >
                {isCompany ? "Ask this company's support assistant" : 'Describe what your business needs'}
              </label>
              <textarea
                id={isCompany ? `company-support-message-${companyId}` : 'customer-global-assistant-input'}
                ref={composerRef}
                value={input}
                onChange={(event) => setInput(event.target.value)}
                onKeyDown={(keyEvent) => {
                  if (keyEvent.key === 'Enter' && !keyEvent.shiftKey) {
                    keyEvent.preventDefault();
                    void send();
                  }
                }}
                rows={1}
                placeholder={
                  isCompany
                    ? `Ask ${company?.name}'s support assistant…`
                    : 'Describe what your business needs…'
                }
                className="max-h-28 min-h-[40px] min-w-0 flex-1 resize-none rounded-xl border border-ink-700 bg-ink-900/60 px-3 py-2 text-[12px] text-ink-100 placeholder-ink-500 outline-none focus:border-brand-400/60"
              />
              <button
                type="submit"
                disabled={busy || !input.trim()}
                className="sp-btn-primary shrink-0 px-3 py-2.5 text-[10px] disabled:opacity-50"
              >
                <Send className="h-3.5 w-3.5" /> Send
              </button>
            </div>
            <p className="text-[9px] leading-relaxed text-ink-500">
              {isCompany
                ? 'For example: "What does the Business Website package include?" or "Where is my order?" Purchase-specific details stay hidden until a customer code is verified.'
                : 'Enter sends your message; Shift+Enter adds a new line. Conversations are saved to your account.'}
            </p>
          </form>
        </section>
      </div>

      {pendingDelete && (
        <div
          role="alertdialog"
          aria-label="Delete conversation"
          className="absolute inset-0 z-40 flex items-center justify-center bg-scrim/80 p-4 backdrop-blur-sm"
        >
          <div className="w-full max-w-sm space-y-3 rounded-2xl border border-ink-700 bg-ink-900 p-4 shadow-2xl">
            <h2 className="text-sm font-semibold text-ink-100">Delete this conversation?</h2>
            <p className="break-words text-[11px] leading-relaxed text-ink-400">
              “{pendingDelete.title}” and its chat messages will be removed. Your orders, quotations,
              customer code and account stay intact.
            </p>
            {actionError && <p role="alert" className="text-[10px] text-rose-300">{actionError}</p>}
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setPendingDelete(null)}
                className="sp-btn-secondary px-3 py-1.5 text-[10px]"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={() => void confirmDeleteConversation()}
                disabled={deleting}
                className="inline-flex items-center gap-1 rounded-xl border border-rose-500/40 bg-rose-500/15 px-3 py-1.5 text-[10px] font-medium text-rose-200 hover:bg-rose-500/25 disabled:opacity-50"
              >
                {deleting ? <Loader2 className="h-3 w-3 animate-spin" /> : <Trash2 className="h-3 w-3" />}
                Delete chat
              </button>
            </div>
          </div>
        </div>
      )}

      {pendingRename && (
        <div
          role="dialog"
          aria-label="Rename conversation"
          className="absolute inset-0 z-40 flex items-center justify-center bg-scrim/80 p-4 backdrop-blur-sm"
        >
          <form
            onSubmit={(renameEvent) => void submitRename(renameEvent)}
            className="w-full max-w-sm space-y-3 rounded-2xl border border-ink-700 bg-ink-900 p-4 shadow-2xl"
          >
            <h2 className="text-sm font-semibold text-ink-100">Rename conversation</h2>
            <div>
              <label
                htmlFor="chat-rename-title"
                className="block text-[10px] uppercase tracking-wider text-ink-500"
              >
                Conversation title
              </label>
              <input
                id="chat-rename-title"
                value={renameValue}
                onChange={(event) => setRenameValue(event.target.value)}
                maxLength={80}
                className="mt-1 w-full rounded-xl border border-ink-700 bg-ink-950/70 px-3 py-2 text-[11px] text-ink-100 outline-none focus:border-brand-400/60"
              />
            </div>
            {actionError && <p role="alert" className="text-[10px] text-rose-300">{actionError}</p>}
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setPendingRename(null)}
                className="sp-btn-secondary px-3 py-1.5 text-[10px]"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={renaming || !renameValue.trim()}
                className="sp-btn-primary px-3 py-1.5 text-[10px]"
              >
                <Check className="h-3 w-3" /> Save title
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
