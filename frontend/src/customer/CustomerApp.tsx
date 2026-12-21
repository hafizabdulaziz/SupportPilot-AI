import React, { useEffect, useRef, useState } from 'react';
import {
  BookOpen,
  Building2,
  CheckCircle2,
  ClipboardList,
  Compass,
  Loader2,
  LogOut,
  MessageSquare,
  Send,
  ShieldCheck,
  Sparkles,
  UserRound,
  XCircle,
} from 'lucide-react';
import { useCustomerAuth, useCustomerAuthState } from './CustomerAuthContext.tsx';
import { CompanyDetailView } from './CompanyDetailView.tsx';
import { OrdersSection } from './OrdersSection.tsx';
import {
  DEFAULT_DISCOVERY_TIMEOUT_MS,
  type CustomerAuthSession,
} from './session.ts';
import {
  CustomerRequestAbortedError,
} from './types.ts';
import type {
  CompanyDirectory,
  CompanySummary,
  CustomerOrder,
  CustomerOrderSummary,
  CustomerPurchase,
  CustomerRelationship,
  CustomerRelationshipDetail,
  DiscoveryResponse,
  SupportMessage,
  SupportStreamEvent,
} from './types.ts';
import {
  ErrorPanel,
  LoadingPanel,
  errorText,
  money,
  panelClass,
  paymentLabel,
  statusClass,
  statusLabel,
  useAsyncData,
} from './ui.tsx';

type Section = 'discover' | 'assistant' | 'orders' | 'account';

export function CustomerApp() {
  const session = useCustomerAuth();
  const state = useCustomerAuthState();
  const [section, setSection] = useState<Section>('discover');
  const [selectedCompanyId, setSelectedCompanyId] = useState<number | null>(null);
  const [supportCompany, setSupportCompany] = useState<CompanySummary | null>(null);
  const [assistantPrompt, setAssistantPrompt] = useState('');

  if (!state.me) return null;

  const openAssistant = (prompt: string) => {
    setAssistantPrompt(prompt);
    setSection('assistant');
  };

  return (
    <div className="min-h-screen bg-ink-950 text-ink-100">
      <header className="sticky top-0 z-30 border-b border-ink-800/80 bg-ink-950/90 backdrop-blur-md">
        <div className="mx-auto flex h-14 max-w-6xl items-center gap-3 px-4">
          <span className="inline-flex items-center gap-2 font-semibold tracking-tight">
            <Compass className="h-5 w-5 text-brand-400" />
            Support<span className="-ml-2 text-brand-400">Pilot</span>
          </span>
          <span className="hidden rounded-full border border-ink-700 bg-ink-900 px-2 py-0.5 text-[9px] uppercase tracking-wider text-ink-400 sm:inline">
            Customer portal
          </span>
          <div className="ml-auto flex items-center gap-2">
            <span className="hidden max-w-[180px] truncate text-[11px] text-ink-400 sm:inline">
              {state.me.full_name}
            </span>
            <button
              type="button"
              onClick={() => void session.logout()}
              className="inline-flex items-center gap-1 rounded-lg border border-ink-700 px-2.5 py-1.5 text-[10px] text-ink-300 hover:bg-ink-800 hover:text-ink-100"
            >
              <LogOut className="h-3 w-3" /> Sign out
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto w-full max-w-6xl space-y-4 px-4 py-5">
        <nav className="flex flex-wrap gap-1 rounded-xl border border-ink-800 bg-ink-950/60 p-1">
          {(
            [
              { id: 'discover', label: 'Discover companies', icon: Building2 },
              { id: 'assistant', label: 'AI assistant', icon: Sparkles },
              { id: 'orders', label: 'Orders & quotes', icon: ClipboardList },
              { id: 'account', label: 'My companies', icon: UserRound },
            ] as const
          ).map((item) => {
            const Icon = item.icon;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setSection(item.id)}
                aria-pressed={section === item.id}
                className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-[11px] font-medium transition-colors ${
                  section === item.id
                    ? 'bg-brand-500/15 text-brand-200'
                    : 'text-ink-400 hover:text-ink-100'
                }`}
              >
                <Icon className="h-3.5 w-3.5" /> {item.label}
              </button>
            );
          })}
        </nav>

        <p className="rounded-xl border border-ink-800 bg-ink-950/50 px-3 py-2 text-[10px] leading-relaxed text-ink-500">
          Demonstration environment: all five companies, their services, prices, customers and
          support scenarios are fictional. Prices are not market quotations. No online payment
          gateway is connected; order payment is manual/offline.
        </p>

        {section === 'discover' && (
          <DiscoverSection
            session={session}
            selectedCompanyId={selectedCompanyId}
            onSelect={setSelectedCompanyId}
            onAsk={openAssistant}
            onSupport={setSupportCompany}
          />
        )}
        {section === 'assistant' && (
          <AssistantSection
            session={session}
            initialPrompt={assistantPrompt}
            onOpenCompany={(companyId) => {
              setSelectedCompanyId(companyId);
              setSection('discover');
            }}
          />
        )}
        {section === 'orders' && <OrdersSection session={session} />}
        {section === 'account' && (
          <AccountSection
            session={session}
            onSupport={setSupportCompany}
            onOpenOrders={() => setSection('orders')}
          />
        )}
      </main>

      {supportCompany && (
        <SupportDrawer
          session={session}
          company={supportCompany}
          onClose={() => setSupportCompany(null)}
        />
      )}
    </div>
  );
}

function DiscoverSection({
  session,
  selectedCompanyId,
  onSelect,
  onAsk,
  onSupport,
}: {
  session: CustomerAuthSession;
  selectedCompanyId: number | null;
  onSelect: (companyId: number | null) => void;
  onAsk: (prompt: string) => void;
  onSupport: (company: CompanySummary) => void;
}) {
  const directory = useAsyncData(
    () => session.request<CompanyDirectory>('/api/customer/companies'),
    'directory',
  );

  if (selectedCompanyId !== null) {
    const summary = directory.data?.companies.find(
      (company) => company.id === selectedCompanyId,
    );
    return (
      <CompanyDetailView
        session={session}
        companyId={selectedCompanyId}
        summary={summary}
        onBack={() => onSelect(null)}
        onAsk={onAsk}
        onSupport={onSupport}
      />
    );
  }

  if (directory.status === 'loading') {
    return <LoadingPanel label="Loading the company directory…" />;
  }
  if (directory.status === 'error') {
    return <ErrorPanel message={directory.error ?? 'Could not load companies.'} onRetry={directory.reload} />;
  }
  const companies = directory.data?.companies ?? [];
  if (companies.length === 0) {
    return (
      <div className={`${panelClass} p-6 text-center text-sm text-ink-400`}>
        No companies are published yet. An administrator can seed the demonstration catalogue.
      </div>
    );
  }
  return (
    <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
      {companies.map((company) => (
        <article key={company.id} className={`${panelClass} flex flex-col gap-3 p-4`}>
          <div className="flex items-start justify-between gap-2">
            <div className="min-w-0">
              <h2 className="truncate text-sm font-semibold text-ink-100">{company.name}</h2>
              <p className="mt-0.5 text-[10px] uppercase tracking-wider text-ink-500">
                {company.industry}
                {company.founded_year ? ` · est. ${company.founded_year}` : ''}
              </p>
              {company.location && (
                <p className="mt-0.5 text-[10px] text-ink-500">{company.location}</p>
              )}
            </div>
            <span className="shrink-0 rounded-full border border-brand-500/25 bg-brand-500/10 px-2 py-0.5 text-[9px] text-brand-300">
              Demo
            </span>
          </div>
          <p className="min-h-[38px] text-[11px] leading-relaxed text-ink-400">
            {company.tagline || company.description}
          </p>
          <div className="mt-auto flex flex-wrap gap-1.5">
            <button
              type="button"
              onClick={() => onSelect(company.id)}
              className="sp-btn-secondary px-2.5 py-1.5 text-[10px]"
            >
              <BookOpen className="h-3 w-3" /> Services & pricing
            </button>
            <button
              type="button"
              onClick={() => onSupport(company)}
              className="sp-btn-secondary px-2.5 py-1.5 text-[10px]"
            >
              <MessageSquare className="h-3 w-3" /> Support
            </button>
          </div>
        </article>
      ))}
    </div>
  );
}

function AssistantSection({
  session,
  initialPrompt,
  onOpenCompany,
}: {
  session: CustomerAuthSession;
  initialPrompt: string;
  onOpenCompany: (companyId: number) => void;
}) {
  const [messages, setMessages] = useState<{ role: 'user' | 'assistant'; content: string }[]>([]);
  const [input, setInput] = useState(initialPrompt);
  const [busy, setBusy] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [lastRecommendations, setLastRecommendations] = useState<DiscoveryResponse['recommendations']>([]);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    setInput(initialPrompt);
  }, [initialPrompt]);

  useEffect(() => {
    if (!busy) return;
    const id = setInterval(() => setElapsed((value) => value + 1), 1000);
    return () => clearInterval(id);
  }, [busy]);

  useEffect(
    () => () => {
      abortRef.current?.abort();
    },
    [],
  );

  const send = async (event: React.FormEvent) => {
    event.preventDefault();
    const text = input.trim();
    if (!text || busy) return;
    const history = messages.slice(-6).map((message) => ({
      role: message.role,
      content: message.content.slice(0, 4000),
    }));
    setBusy(true);
    setElapsed(0);
    setError(null);
    setNotice(null);
    setMessages((current) => [...current, { role: 'user', content: text }]);
    setInput('');
    const controller = new AbortController();
    abortRef.current = controller;
    try {
      const result = await session.request<DiscoveryResponse>(
        '/api/customer/discovery',
        {
          method: 'POST',
          body: JSON.stringify({ message: text, history }),
        },
        { signal: controller.signal, timeoutMs: DEFAULT_DISCOVERY_TIMEOUT_MS },
      );
      setMessages((current) => [...current, { role: 'assistant', content: result.answer }]);
      setLastRecommendations(result.recommendations);
    } catch (error: unknown) {
      if (error instanceof CustomerRequestAbortedError) {
        setNotice('Request cancelled.');
      } else {
        setError(errorText(error, 'The assistant could not answer right now.'));
      }
    } finally {
      abortRef.current = null;
      setBusy(false);
    }
  };

  const cancel = () => {
    abortRef.current?.abort();
  };

  return (
    <div className={`${panelClass} flex min-h-[420px] flex-col`}>
      <div className="flex-1 space-y-3 overflow-y-auto p-4">
        {messages.length === 0 && (
          <div className="mx-auto max-w-md space-y-2 py-8 text-center">
            <Sparkles className="mx-auto h-6 w-6 text-brand-400" />
            <h2 className="text-sm font-semibold">Tell me what you need</h2>
            <p className="text-[11px] leading-relaxed text-ink-400">
              For example: “I need a website for my shop”, “I need a logo and brand
              identity”, or “I need AI automation for my business”.
            </p>
          </div>
        )}
        {messages.map((message, index) => (
          <div
            key={`${message.role}-${index}`}
            className={`max-w-[85%] whitespace-pre-wrap rounded-2xl px-3 py-2 text-[11px] leading-relaxed ${
              message.role === 'user'
                ? 'ml-auto bg-brand-500/15 text-brand-100'
                : 'border border-ink-800 bg-ink-900/60 text-ink-200'
            }`}
          >
            {message.content}
          </div>
        ))}
        {busy && (
          <div className="inline-flex items-center gap-2 text-[10px] text-ink-500">
            <Loader2 className="h-3 w-3 animate-spin" />
            Thinking with the company catalogue… {elapsed}s
            <button
              type="button"
              onClick={cancel}
              className="inline-flex items-center gap-1 rounded-lg border border-ink-700 px-2 py-0.5 text-[9px] text-ink-300 hover:bg-ink-800 hover:text-ink-100"
            >
              <XCircle className="h-3 w-3" /> Cancel
            </button>
          </div>
        )}
        {notice && <p className="text-[10px] text-ink-400">{notice}</p>}
        {error && <p role="alert" className="text-[10px] text-rose-300">{error}</p>}
        {!busy && lastRecommendations.length > 0 && (
          <div className="flex flex-wrap gap-1.5 border-t border-ink-800 pt-2">
            {lastRecommendations.map((recommendation) => (
              <button
                key={recommendation.company_id}
                type="button"
                onClick={() => onOpenCompany(recommendation.company_id)}
                className="rounded-full border border-brand-500/25 bg-brand-500/10 px-2 py-0.5 text-[10px] text-brand-200 hover:bg-brand-500/20"
              >
                {recommendation.company_name}
              </button>
            ))}
          </div>
        )}
      </div>
      <form onSubmit={send} className="flex items-center gap-2 border-t border-ink-800 p-3">
        <input
          value={input}
          onChange={(event) => setInput(event.target.value)}
          placeholder="Describe what your business needs…"
          className="min-w-0 flex-1 rounded-xl border border-ink-700 bg-ink-950/70 px-3 py-2 text-[11px] text-ink-100 placeholder-ink-500 outline-none focus:border-brand-400/60"
        />
        <button type="submit" disabled={busy || !input.trim()} className="sp-btn-primary px-3 py-2 text-[10px]">
          <Send className="h-3.5 w-3.5" /> Send
        </button>
      </form>
    </div>
  );
}

function AccountSection({
  session,
  onSupport,
  onOpenOrders,
}: {
  session: CustomerAuthSession;
  onSupport: (company: CompanySummary) => void;
  onOpenOrders: () => void;
}) {
  const relationships = useAsyncData(
    () => session.request<CustomerRelationship[]>('/api/customer/relationships'),
    'relationships',
  );
  if (relationships.status === 'loading') return <LoadingPanel label="Loading your company relationships…" />;
  if (relationships.status === 'error') {
    return <ErrorPanel message={relationships.error ?? 'Could not load your companies.'} onRetry={relationships.reload} />;
  }
  const rows = relationships.data ?? [];
  if (rows.length === 0) {
    return (
      <div className={`${panelClass} p-6 text-center text-sm text-ink-400`}>
        You have no company relationships yet. Open a company and contact its support
        assistant to create one.
      </div>
    );
  }
  return (
    <div className="space-y-3">
      <div className={`${panelClass} flex flex-wrap items-center justify-between gap-2 p-3`}>
        <p className="text-[10px] leading-relaxed text-ink-400">
          Your company relationships and purchase history. Orders and quotations live in a
          dedicated tab.
        </p>
        <button
          type="button"
          onClick={onOpenOrders}
          className="sp-btn-secondary px-2.5 py-1.5 text-[10px]"
        >
          <ClipboardList className="h-3 w-3" /> Open orders & quotes
        </button>
      </div>
      {rows.map((relationship) => (
        <RelationshipCard
          key={relationship.id}
          session={session}
          relationship={relationship}
          onSupport={onSupport}
        />
      ))}
    </div>
  );
}

function RelationshipCard({
  session,
  relationship,
  onSupport,
}: {
  session: CustomerAuthSession;
  relationship: CustomerRelationship;
  onSupport: (company: CompanySummary) => void;
}) {
  const detail = useAsyncData(
    () =>
      session.request<CustomerRelationshipDetail>(
        `/api/customer/relationships/${relationship.company_id}`,
      ),
    `relationship-${relationship.id}`,
  );
  const purchases: CustomerPurchase[] = detail.data?.purchases ?? [];
  return (
    <article className={`${panelClass} p-4`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-semibold text-ink-100">{relationship.company_name}</h2>
          <p className="mt-0.5 text-[10px] text-ink-500">
            Company-specific customer code:{' '}
            <span className="font-mono text-brand-200">{relationship.customer_code}</span>
          </p>
        </div>
        <div className="flex gap-1.5">
          <button
            type="button"
            onClick={() =>
              onSupport({
                id: relationship.company_id,
                name: relationship.company_name,
                slug: '',
                is_demo: true,
              })
            }
            className="sp-btn-secondary px-2.5 py-1.5 text-[10px]"
          >
            <MessageSquare className="h-3 w-3" /> Support
          </button>
        </div>
      </div>
      <div className="mt-3 space-y-1.5">
        {detail.status === 'loading' && <p className="text-[10px] text-ink-500">Loading purchases…</p>}
        {detail.status === 'error' && <p className="text-[10px] text-rose-300">{detail.error}</p>}
        {detail.status === 'success' && purchases.length === 0 && (
          <p className="text-[10px] text-ink-500">No purchases on record for this company.</p>
        )}
        {purchases.map((purchase) => (
          <div key={purchase.id} className="rounded-xl border border-ink-800 bg-ink-950/40 px-3 py-2">
            <div className="flex flex-wrap items-center justify-between gap-2 text-[10px]">
              <span className="font-mono text-ink-300">{purchase.purchase_ref}</span>
              <span className="rounded-full border border-ink-700 bg-ink-900 px-1.5 py-0.5 text-ink-400">
                {purchase.status}
              </span>
            </div>
            <div className="mt-0.5 flex flex-wrap items-center justify-between gap-2 text-[11px]">
              <span className="text-ink-200">{purchase.service_name}</span>
              <span className="font-mono text-brand-200">
                {money(purchase.amount_cents, purchase.currency)}
              </span>
            </div>
            {purchase.details && <p className="mt-1 text-[10px] text-ink-500">{purchase.details}</p>}
          </div>
        ))}
      </div>
    </article>
  );
}

function orderItemLabel(order: CustomerOrder): string {
  const first = order.items[0];
  if (!first) return 'Order request';
  return first.package_name ? `${first.package_name} (${first.service_name})` : first.service_name;
}

function SupportDrawer({
  session,
  company,
  onClose,
}: {
  session: CustomerAuthSession;
  company: CompanySummary;
  onClose: () => void;
}) {
  const [messages, setMessages] = useState<SupportMessage[]>([]);
  const [input, setInput] = useState('');
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [streamText, setStreamText] = useState('');
  const [elapsed, setElapsed] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [verified, setVerified] = useState<boolean | null>(null);
  const [activeOrder, setActiveOrder] = useState<CustomerOrder | null>(null);
  const [orderBusy, setOrderBusy] = useState<string | null>(null);
  const [orderError, setOrderError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    let active = true;
    setMessages([]);
    setInput('');
    setStreamText('');
    setError(null);
    setNotice(null);
    setVerified(null);
    setActiveOrder(null);
    setOrderError(null);
    void session
      .request<{ messages: SupportMessage[] }>(
        `/api/customer/companies/${company.id}/support/history`,
      )
      .then((history) => {
        if (active) setMessages(history.messages);
      })
      .catch(() => {
        /* history is optional; a new conversation starts empty */
      });
    void session
      .request<CustomerRelationship[]>('/api/customer/relationships')
      .then((rows) => {
        const match = rows.find((row) => row.company_id === company.id);
        if (active && match) setCode(match.customer_code);
      })
      .catch(() => {
        /* code stays optional */
      });
    void session
      .request<CustomerOrderSummary[]>(`/api/customer/orders?company_id=${company.id}`)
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
      abortRef.current?.abort();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [company.id]);

  useEffect(() => {
    if (!busy) return;
    const id = setInterval(() => setElapsed((value) => value + 1), 1000);
    return () => clearInterval(id);
  }, [busy]);

  const send = async (event: React.FormEvent) => {
    event.preventDefault();
    const text = input.trim();
    if (!text || busy) return;
    setBusy(true);
    setElapsed(0);
    setError(null);
    setNotice(null);
    setOrderError(null);
    setStreamText('');
    const controller = new AbortController();
    abortRef.current = controller;
    setMessages((current) => [...current, { role: 'user', content: text }]);
    setInput('');
    let collected = '';
    let finished = false;
    let doneEvent: SupportStreamEvent | null = null;
    let streamError: string | null = null;
    try {
      await session.stream<SupportStreamEvent>(
        `/api/customer/companies/${company.id}/support/stream`,
        {
          method: 'POST',
          body: JSON.stringify({
            message: text,
            customer_code: code.trim() || undefined,
          }),
        },
        {
          signal: controller.signal,
          onEvent: (streamEvent) => {
            if (streamEvent.type === 'meta') {
              if (typeof streamEvent.verified === 'boolean') setVerified(streamEvent.verified);
            } else if (streamEvent.type === 'delta') {
              collected += streamEvent.content ?? '';
              setStreamText(collected);
            } else if (streamEvent.type === 'error') {
              streamError = streamEvent.detail || 'The assistant could not answer right now.';
            } else if (streamEvent.type === 'done') {
              finished = true;
              doneEvent = streamEvent;
              if (typeof streamEvent.verified === 'boolean') setVerified(streamEvent.verified);
              if (streamEvent.order) setActiveOrder(streamEvent.order);
            }
          },
        },
      );
      if (streamError) {
        setError(streamError);
        if (collected.trim()) {
          setMessages((current) => [
            ...current,
            { role: 'assistant', content: `${collected.trim()}\n\n(Response interrupted.)` },
          ]);
        }
        setStreamText('');
        return;
      }
      const content = collected.trim();
      if (!finished && !content) {
        setError('The assistant returned no answer. Please try again.');
        setStreamText('');
        return;
      }
      if (content) {
        setMessages((current) => [
          ...current,
          {
            role: 'assistant',
            content,
            intent: doneEvent?.intent ?? null,
            order_ref: doneEvent?.order?.order_ref ?? null,
          },
        ]);
      }
      setStreamText('');
    } catch (caught: unknown) {
      if (caught instanceof CustomerRequestAbortedError) {
        if (collected.trim()) {
          setMessages((current) => [
            ...current,
            {
              role: 'assistant',
              content: `${collected.trim()}\n\n(Request cancelled before completion.)`,
            },
          ]);
        }
        setNotice('Response cancelled.');
      } else {
        setError(errorText(caught, 'Support is unavailable right now.'));
        if (collected.trim()) {
          setMessages((current) => [
            ...current,
            { role: 'assistant', content: `${collected.trim()}\n\n(Response interrupted.)` },
          ]);
        }
      }
      setStreamText('');
    } finally {
      abortRef.current = null;
      setBusy(false);
    }
  };

  const cancelStream = () => {
    abortRef.current?.abort();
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
          {
            method: 'POST',
            body: JSON.stringify({ reason: 'Cancelled by customer in support chat.' }),
          },
        );
      }
      setActiveOrder(updated);
      setNotice(
        `${updated.order_ref} is now: ${statusLabel(updated.status)}. ${paymentLabel(updated.payment_status)}.`,
      );
    } catch (caught: unknown) {
      setOrderError(errorText(caught, 'The order action failed. Please try again.'));
    } finally {
      setOrderBusy(null);
    }
  };

  const showOrderCard =
    activeOrder !== null &&
    ['draft', 'quotation_requested', 'quotation_sent', 'pending_payment'].includes(
      activeOrder.status,
    );
  const activeOrderQuoteBased =
    activeOrder?.items.some((item) => item.is_quote_based) ?? false;

  return (
    <div className="fixed inset-0 z-[80] flex justify-end bg-ink-950/70 backdrop-blur-sm">
      <div className="flex h-full w-full max-w-lg flex-col border-l border-ink-800 bg-ink-950 shadow-2xl">
        <header className="flex items-center gap-2 border-b border-ink-800 px-4 py-3">
          <MessageSquare className="h-4 w-4 text-brand-400" />
          <div className="min-w-0">
            <div className="truncate text-sm font-semibold">{company.name} support</div>
            <div className="text-[9px] uppercase tracking-wider text-ink-500">
              AI assistant · fictional demo company
            </div>
          </div>
          <button
            type="button"
            onClick={() => {
              abortRef.current?.abort();
              onClose();
            }}
            className="ml-auto rounded-lg border border-ink-700 px-2 py-1 text-[10px] text-ink-300 hover:bg-ink-800"
          >
            Close
          </button>
        </header>

        <div className="flex-1 space-y-3 overflow-y-auto p-4">
          {messages.length === 0 && !busy && (
            <p className="mx-auto max-w-sm py-8 text-center text-[11px] leading-relaxed text-ink-500">
              Ask about services, pricing or an existing purchase, or say “order the Business Website
              package” to prepare a draft. For purchase-specific help, include the company customer
              code shown in My companies.
            </p>
          )}
          {messages.map((message, index) => (
            <div
              key={`${message.role}-${index}`}
              className={`max-w-[88%] whitespace-pre-wrap rounded-2xl px-3 py-2 text-[11px] leading-relaxed ${
                message.role === 'user'
                  ? 'ml-auto bg-brand-500/15 text-brand-100'
                  : 'border border-ink-800 bg-ink-900/60 text-ink-200'
              }`}
            >
              {message.content}
              {message.order_ref && (
                <div className="mt-1.5 font-mono text-[9px] text-brand-300">
                  {message.order_ref}
                </div>
              )}
            </div>
          ))}
          {busy && streamText && (
            <div className="max-w-[88%] whitespace-pre-wrap rounded-2xl border border-ink-800 bg-ink-900/60 px-3 py-2 text-[11px] leading-relaxed text-ink-200">
              {streamText}
              <span className="ml-0.5 inline-block h-3 w-1 animate-pulse bg-brand-400 align-middle" />
            </div>
          )}
          {busy && (
            <div className="flex flex-wrap items-center gap-2 text-[10px] text-ink-500">
              <Loader2 className="h-3 w-3 animate-spin" />
              {streamText
                ? `Receiving answer… ${elapsed}s`
                : `Contacting ${company.name} assistant… ${elapsed}s`}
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
                <span className="font-mono text-[10px] text-brand-200">{activeOrder.order_ref}</span>
                <span
                  className={`rounded-full border px-2 py-0.5 text-[9px] ${statusClass(activeOrder.status)}`}
                >
                  {statusLabel(activeOrder.status)}
                </span>
              </div>
              <div className="mt-1 text-[11px] font-medium text-ink-100">
                {orderItemLabel(activeOrder)}
              </div>
              <div className="mt-0.5 text-[10px] text-ink-400">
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
                  'Submitted — payment is manual/offline with the company. No online payment has been taken.'}
              </div>
              {activeOrder.quotation_notes && activeOrder.status === 'quotation_sent' && (
                <p className="mt-2 whitespace-pre-wrap rounded-lg border border-ink-800 bg-ink-950/50 p-2 text-[10px] text-ink-300">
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
          {verified === true && (
            <p className="inline-flex items-center gap-1 rounded-full border border-brand-500/25 bg-brand-500/10 px-2 py-0.5 text-[9px] text-brand-300">
              <CheckCircle2 className="h-3 w-3" /> Customer code verified by the backend
            </p>
          )}
          {verified === false && (
            <p className="text-[9px] text-ink-500">
              Customer code not verified. Purchase details stay hidden until it matches.
            </p>
          )}
          {notice && <p className="text-[10px] text-ink-400">{notice}</p>}
          {error && <p role="alert" className="text-[10px] text-rose-300">{error}</p>}
          <p className="flex items-start gap-1 rounded-lg border border-ink-800/70 bg-ink-950/40 px-2 py-1.5 text-[9px] leading-relaxed text-ink-500">
            <ShieldCheck className="mt-0.5 h-3 w-3 shrink-0 text-ink-500" />
            Answers use this company's catalogue and your verified records only. Order drafts need
            your explicit confirmation; no online payment exists in this demo.
          </p>
        </div>

        <form onSubmit={send} className="space-y-2 border-t border-ink-800 p-3">
          <input
            value={code}
            onChange={(event) => setCode(event.target.value.toUpperCase())}
            placeholder="Company customer code (e.g. WEB-1042)"
            className="w-full rounded-xl border border-ink-700 bg-ink-950/70 px-3 py-2 text-[11px] text-ink-100 placeholder-ink-500 outline-none focus:border-brand-400/60"
          />
          <div className="flex items-center gap-2">
            <input
              value={input}
              onChange={(event) => setInput(event.target.value)}
              placeholder="Ask this company's support assistant…"
              className="min-w-0 flex-1 rounded-xl border border-ink-700 bg-ink-950/70 px-3 py-2 text-[11px] text-ink-100 placeholder-ink-500 outline-none focus:border-brand-400/60"
            />
            <button
              type="submit"
              disabled={busy || !input.trim()}
              className="sp-btn-primary px-3 py-2 text-[10px]"
            >
              <Send className="h-3.5 w-3.5" /> Send
            </button>
          </div>
          <p className="text-[9px] leading-relaxed text-ink-500">
            For example: “What does the Business Website package include?” or “Where is my order?”
          </p>
        </form>
      </div>
    </div>
  );
}
