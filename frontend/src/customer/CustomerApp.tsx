import React, { useEffect, useState } from 'react';
import {
  ArrowLeft,
  BookOpen,
  Building2,
  CheckCircle2,
  Compass,
  Loader2,
  LogOut,
  MessageSquare,
  Send,
  ShieldCheck,
  Sparkles,
  UserRound,
} from 'lucide-react';
import { useCustomerAuth, useCustomerAuthState } from './CustomerAuthContext.tsx';
import type { CustomerAuthSession } from './session.ts';
import type {
  CompanyDetail,
  CompanyDirectory,
  CompanySummary,
  CustomerPurchase,
  CustomerRelationship,
  CustomerRelationshipDetail,
  DiscoveryResponse,
  SupportMessage,
  SupportResponse,
} from './types.ts';

type Section = 'discover' | 'assistant' | 'account';

interface AsyncData<T> {
  status: 'loading' | 'success' | 'error';
  data?: T;
  error?: string;
}

function errorText(error: unknown, fallback: string): string {
  return error instanceof Error && error.message ? error.message : fallback;
}

function useAsyncData<T>(loader: () => Promise<T>, key: string): AsyncData<T> & { reload: () => void } {
  const [state, setState] = useState<AsyncData<T>>({ status: 'loading' });
  const [nonce, setNonce] = useState(0);
  useEffect(() => {
    let active = true;
    setState({ status: 'loading' });
    loader()
      .then((data) => {
        if (active) setState({ status: 'success', data });
      })
      .catch((error: unknown) => {
        if (active) setState({ status: 'error', error: errorText(error, 'Could not load data.') });
      });
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, nonce]);
  return { ...state, reload: () => setNonce((value) => value + 1) };
}

function money(cents: number, currency: string): string {
  const amount = (cents / 100).toLocaleString(undefined, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  return currency === 'USD' ? `$${amount}` : `${currency} ${amount}`;
}

const panelClass = 'rounded-2xl border border-ink-800 bg-surface/60';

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
          Demonstration environment: all five companies, their services, prices,
          customers and support scenarios are fictional. Prices are not market quotations.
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
        {section === 'account' && (
          <AccountSection session={session} onSupport={setSupportCompany} />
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

function CompanyDetailView({
  session,
  companyId,
  summary,
  onBack,
  onAsk,
  onSupport,
}: {
  session: CustomerAuthSession;
  companyId: number;
  summary?: CompanySummary;
  onBack: () => void;
  onAsk: (prompt: string) => void;
  onSupport: (company: CompanySummary) => void;
}) {
  const detail = useAsyncData(
    () => session.request<CompanyDetail>(`/api/customer/companies/${companyId}`),
    `company-${companyId}`,
  );
  if (detail.status === 'loading') return <LoadingPanel label="Loading company details…" />;
  if (detail.status === 'error' || !detail.data) {
    return <ErrorPanel message={detail.error ?? 'Could not load this company.'} onRetry={detail.reload} />;
  }
  const company = detail.data;
  return (
    <div className="space-y-3">
      <button type="button" onClick={onBack} className="inline-flex items-center gap-1 text-[11px] text-ink-400 hover:text-ink-100">
        <ArrowLeft className="h-3.5 w-3.5" /> All companies
      </button>
      <div className={`${panelClass} p-5`}>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h1 className="text-lg font-semibold">{company.name}</h1>
            <p className="mt-0.5 text-[11px] text-ink-400">
              {company.industry}
              {company.founded_year ? ` · established ${company.founded_year}` : ''}
            </p>
            {company.tagline && <p className="mt-2 text-sm text-brand-200">{company.tagline}</p>}
          </div>
          <span className="rounded-full border border-brand-500/25 bg-brand-500/10 px-2 py-0.5 text-[9px] text-brand-300">
            Fictional demo company
          </span>
        </div>
        <p className="mt-3 text-[11px] leading-relaxed text-ink-400">{company.description}</p>
        <div className="mt-4 flex flex-wrap gap-2">
          <button type="button" onClick={() => onSupport(summary ?? company)} className="sp-btn-primary px-3 py-1.5 text-[10px]">
            <MessageSquare className="h-3 w-3" /> Open company support
          </button>
          <button
            type="button"
            onClick={() => onAsk(`I am interested in ${company.name}. What do they offer?`)}
            className="sp-btn-secondary px-3 py-1.5 text-[10px]"
          >
            <Sparkles className="h-3 w-3" /> Ask the assistant
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-3 lg:grid-cols-[1.4fr_1fr]">
        <section className={`${panelClass} p-4`}>
          <h2 className="flex items-center gap-1.5 text-xs font-semibold text-ink-200">
            <BookOpen className="h-3.5 w-3.5 text-brand-400" /> Services and demo packages
          </h2>
          <div className="mt-3 space-y-3">
            {company.services.map((service) => (
              <div key={service.id} className="rounded-xl border border-ink-800 bg-ink-950/40 p-3">
                <div className="text-[11px] font-medium text-ink-100">{service.name}</div>
                {service.description && <p className="mt-0.5 text-[10px] text-ink-500">{service.description}</p>}
                {service.packages.length > 0 && (
                  <ul className="mt-2 space-y-1">
                    {service.packages.map((packageRow) => (
                      <li key={packageRow.id} className="flex items-start justify-between gap-2 text-[10px]">
                        <span className="text-ink-300">
                          {packageRow.name}
                          {packageRow.description && (
                            <span className="block text-ink-500">{packageRow.description}</span>
                          )}
                        </span>
                        <span className="shrink-0 rounded-md border border-ink-700 bg-ink-900 px-1.5 py-0.5 font-mono text-brand-200">
                          {money(packageRow.price_cents, packageRow.currency)}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            ))}
          </div>
        </section>

        <section className={`${panelClass} p-4`}>
          <h2 className="flex items-center gap-1.5 text-xs font-semibold text-ink-200">
            <ShieldCheck className="h-3.5 w-3.5 text-brand-400" /> Policies and FAQs
          </h2>
          <div className="mt-3 space-y-2">
            {company.policies.map((policy) => (
              <details key={policy.id} className="rounded-xl border border-ink-800 bg-ink-950/40 p-3">
                <summary className="cursor-pointer text-[11px] font-medium text-ink-200">
                  <span className="mr-1 rounded bg-ink-800 px-1 py-0.5 text-[8px] uppercase text-ink-400">
                    {policy.kind}
                  </span>
                  {policy.title}
                </summary>
                <p className="mt-2 text-[10px] leading-relaxed text-ink-400">{policy.content}</p>
              </details>
            ))}
            {company.policies.length === 0 && (
              <p className="text-[10px] text-ink-500">No public policies are published.</p>
            )}
          </div>
        </section>
      </div>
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
  const [error, setError] = useState<string | null>(null);
  const [lastRecommendations, setLastRecommendations] = useState<DiscoveryResponse['recommendations']>([]);

  useEffect(() => {
    setInput(initialPrompt);
  }, [initialPrompt]);

  const send = async (event: React.FormEvent) => {
    event.preventDefault();
    const text = input.trim();
    if (!text || busy) return;
    setBusy(true);
    setError(null);
    setMessages((current) => [...current, { role: 'user', content: text }]);
    setInput('');
    try {
      const result = await session.request<DiscoveryResponse>('/api/customer/discovery', {
        method: 'POST',
        body: JSON.stringify({ message: text }),
      });
      setMessages((current) => [...current, { role: 'assistant', content: result.answer }]);
      setLastRecommendations(result.recommendations);
    } catch (error: unknown) {
      setError(errorText(error, 'The assistant could not answer right now.'));
    } finally {
      setBusy(false);
    }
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
            className={`max-w-[85%] rounded-2xl px-3 py-2 text-[11px] leading-relaxed ${
              message.role === 'user'
                ? 'ml-auto bg-brand-500/15 text-brand-100'
                : 'border border-ink-800 bg-ink-900/60 text-ink-200'
            }`}
          >
            {message.content}
          </div>
        ))}
        {busy && (
          <div className="inline-flex items-center gap-1.5 text-[10px] text-ink-500">
            <Loader2 className="h-3 w-3 animate-spin" /> Thinking with the company catalogue…
          </div>
        )}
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
}: {
  session: CustomerAuthSession;
  onSupport: (company: CompanySummary) => void;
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
  const [error, setError] = useState<string | null>(null);
  const [verified, setVerified] = useState<boolean | null>(null);

  useEffect(() => {
    let active = true;
    setMessages([]);
    setError(null);
    setVerified(null);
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
      .request<CustomerRelationship[]>(`/api/customer/relationships`)
      .then((rows) => {
        const match = rows.find((row) => row.company_id === company.id);
        if (active && match && !code) setCode(match.customer_code);
      })
      .catch(() => {
        /* code stays optional */
      });
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [company.id]);

  const send = async (event: React.FormEvent) => {
    event.preventDefault();
    const text = input.trim();
    if (!text || busy) return;
    setBusy(true);
    setError(null);
    const outgoing: SupportMessage = { role: 'user', content: text };
    setMessages((current) => [...current, outgoing]);
    setInput('');
    try {
      const result = await session.request<SupportResponse>(
        `/api/customer/companies/${company.id}/support`,
        {
          method: 'POST',
          body: JSON.stringify({
            message: text,
            customer_code: code.trim() || undefined,
          }),
        },
      );
      setVerified(result.verified);
      setMessages((current) => [
        ...current,
        { role: 'assistant', content: result.response },
      ]);
    } catch (error: unknown) {
      setError(errorText(error, 'Support is unavailable right now.'));
    } finally {
      setBusy(false);
    }
  };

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
            onClick={onClose}
            className="ml-auto rounded-lg border border-ink-700 px-2 py-1 text-[10px] text-ink-300 hover:bg-ink-800"
          >
            Close
          </button>
        </header>

        <div className="flex-1 space-y-3 overflow-y-auto p-4">
          {messages.length === 0 && (
            <p className="mx-auto max-w-sm py-8 text-center text-[11px] leading-relaxed text-ink-500">
              Ask about services, pricing or an existing purchase. For purchase-specific
              help, include the company-specific customer code shown in My companies.
            </p>
          )}
          {messages.map((message, index) => (
            <div
              key={`${message.role}-${index}`}
              className={`max-w-[88%] rounded-2xl px-3 py-2 text-[11px] leading-relaxed ${
                message.role === 'user'
                  ? 'ml-auto bg-brand-500/15 text-brand-100'
                  : 'border border-ink-800 bg-ink-900/60 text-ink-200'
              }`}
            >
              {message.content}
            </div>
          ))}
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
          {busy && (
            <div className="inline-flex items-center gap-1.5 text-[10px] text-ink-500">
              <Loader2 className="h-3 w-3 animate-spin" /> Contacting the company assistant…
            </div>
          )}
          {error && <p role="alert" className="text-[10px] text-rose-300">{error}</p>}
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
            <button type="submit" disabled={busy || !input.trim()} className="sp-btn-primary px-3 py-2 text-[10px]">
              <Send className="h-3.5 w-3.5" /> Send
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

function LoadingPanel({ label }: { label: string }) {
  return (
    <div className={`${panelClass} flex items-center justify-center gap-2 p-8 text-[11px] text-ink-400`}>
      <Loader2 className="h-4 w-4 animate-spin text-brand-300" /> {label}
    </div>
  );
}

function ErrorPanel({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div className={`${panelClass} flex flex-col items-center gap-2 p-6 text-center`}>
      <p role="alert" className="text-[11px] text-rose-300">{message}</p>
      <button type="button" onClick={onRetry} className="sp-btn-secondary px-3 py-1.5 text-[10px]">
        Try again
      </button>
    </div>
  );
}
