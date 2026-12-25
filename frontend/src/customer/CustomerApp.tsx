import React, { useEffect, useRef, useState } from 'react';
import {
  Bell,
  BookOpen,
  Building2,
  CheckCircle2,
  ClipboardList,
  Compass,
  FileText,
  LayoutDashboard,
  Loader2,
  LogOut,
  MessageSquare,
  Moon,
  Package,
  Send,
  ShieldCheck,
  Sparkles,
  Sun,
  UserRound,
  XCircle,
} from 'lucide-react';
import { useTheme } from '../theme/ThemeProvider.tsx';
import { useCustomerAuth, useCustomerAuthState } from './CustomerAuthContext.tsx';
import { CompanyDetailView } from './CompanyDetailView.tsx';
import { OrdersSection } from './OrdersSection.tsx';
import {
  DashboardSection,
  DeliverablesSection,
  NotificationsSection,
  ProfileSettingsSection,
  ServicesSection,
  SupportSection,
  type CustomerSection,
} from './CustomerWorkspace.tsx';
import {
  DEFAULT_DISCOVERY_TIMEOUT_MS,
  type CustomerAuthSession,
} from './session.ts';
import {
  CustomerRequestAbortedError,
} from './types.ts';
import type {
  CodeVerifyResponse,
  CompanyDirectory,
  CompanySummary,
  CustomerOrder,
  CustomerOrderSummary,
  CustomerPurchase,
  CustomerRelationship,
  CustomerRelationshipDetail,
  CustomerTheme,
  DiscoveryResponse,
  SupportMessage,
  SupportStreamEvent,
} from './types.ts';
import {
  ErrorPanel,
  LoadingPanel,
  errorText,
  formatDateTime,
  money,
  panelClass,
  paymentLabel,
  statusClass,
  statusLabel,
  useAsyncData,
} from './ui.tsx';

const NAV_ITEMS: { id: CustomerSection; label: string; icon: React.ComponentType<{ className?: string }> }[] = [
  { id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { id: 'discover', label: 'Discover', icon: Building2 },
  { id: 'services', label: 'Services', icon: BookOpen },
  { id: 'orders', label: 'Orders', icon: ClipboardList },
  { id: 'quotes', label: 'Quotes', icon: FileText },
  { id: 'payments', label: 'Payments', icon: ShieldCheck },
  { id: 'deliverables', label: 'Deliverables', icon: Package },
  { id: 'support', label: 'Support', icon: MessageSquare },
  { id: 'assistant', label: 'AI assistant', icon: Sparkles },
  { id: 'notifications', label: 'Notifications', icon: Bell },
  { id: 'companies', label: 'My companies', icon: UserRound },
  { id: 'profile', label: 'Profile', icon: UserRound },
];

export function CustomerApp() {
  const session = useCustomerAuth();
  const state = useCustomerAuthState();
  const { theme, setTheme } = useTheme();
  const [section, setSection] = useState<CustomerSection>('dashboard');
  const [selectedCompanyId, setSelectedCompanyId] = useState<number | null>(null);
  const [supportCompany, setSupportCompany] = useState<CompanySummary | null>(null);
  const [assistantPrompt, setAssistantPrompt] = useState('');
  const [themeError, setThemeError] = useState<string | null>(null);
  const appliedServerTheme = useRef<CustomerTheme | null>(null);

  useEffect(() => {
    const preference = state.me?.theme_preference;
    if (!preference || appliedServerTheme.current === preference) return;
    appliedServerTheme.current = preference;
    setTheme(preference);
  }, [state.me?.theme_preference, setTheme]);

  if (!state.me) return null;

  const toggleAccountTheme = async () => {
    const next: CustomerTheme = theme === 'dark' ? 'light' : 'dark';
    const previous = theme;
    setThemeError(null);
    setTheme(next);
    try {
      await session.updateThemePreference(next);
    } catch (caught: unknown) {
      setTheme(previous);
      setThemeError(errorText(caught, 'Could not save your theme preference.'));
    }
  };

  const openAssistant = (prompt: string) => {
    setAssistantPrompt(prompt);
    setSection('assistant');
  };

  const openCompanyProfile = (companyId: number) => {
    setSelectedCompanyId(companyId);
    setSection('discover');
  };

  return (
    <div className="min-h-screen overflow-x-hidden bg-ink-950 text-ink-100">
      <header className="sticky top-0 z-30 border-b border-ink-800/80 bg-ink-950/90 backdrop-blur-md">
        <div className="mx-auto flex h-14 max-w-6xl items-center gap-2 px-3 sm:gap-3 sm:px-4">
          <span className="inline-flex min-w-0 items-center gap-2 font-semibold tracking-tight">
            <Compass className="h-5 w-5 shrink-0 text-brand-400" />
            <span className="truncate">
              Support<span className="-ml-2 text-brand-400">Pilot</span>
            </span>
          </span>
          <span className="hidden rounded-full border border-ink-700 bg-ink-900 px-2 py-0.5 text-[9px] uppercase tracking-wider text-ink-400 sm:inline">
            Customer portal
          </span>
          <div className="ml-auto flex min-w-0 items-center gap-1.5 sm:gap-2">
            <span className="hidden max-w-[180px] truncate text-[11px] text-ink-400 md:inline">
              {state.me.full_name}
            </span>
            <button
              type="button"
              onClick={() => void toggleAccountTheme()}
              aria-label={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}
              title={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}
              className="inline-flex items-center rounded-lg border border-ink-700 p-1.5 text-ink-300 hover:bg-ink-800 hover:text-ink-100"
            >
              {theme === 'dark' ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
            </button>
            <button
              type="button"
              onClick={() => void session.logout()}
              aria-label="Sign out"
              className="inline-flex items-center gap-1 rounded-lg border border-ink-700 px-2.5 py-1.5 text-[10px] text-ink-300 hover:bg-ink-800 hover:text-ink-100"
            >
              <LogOut className="h-3 w-3" /> <span className="hidden sm:inline">Sign out</span>
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto w-full max-w-6xl min-w-0 space-y-4 px-3 py-4 sm:px-4 sm:py-5">
        <nav
          aria-label="Customer portal sections"
          className="flex max-w-full gap-1 overflow-x-auto rounded-xl border border-ink-800 bg-ink-950/60 p-1 md:flex-wrap md:overflow-visible"
        >
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setSection(item.id)}
                aria-pressed={section === item.id}
                className={`inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg px-2.5 py-1.5 text-[10px] font-medium transition-colors sm:px-3 sm:text-[11px] ${
                  section === item.id
                    ? 'bg-brand-500/15 text-brand-200'
                    : 'text-ink-400 hover:text-ink-100'
                }`}
              >
                <Icon className="h-3.5 w-3.5 shrink-0" /> {item.label}
              </button>
            );
          })}
        </nav>

        <p className="rounded-xl border border-ink-800 bg-ink-950/50 px-3 py-2 text-[10px] leading-relaxed text-ink-500">
          Demonstration environment: all five companies, their services, prices, customers and
          support scenarios are fictional. Prices are not market quotations. No online payment
          gateway is connected; order payment is manual/offline.
        </p>
        {themeError && (
          <p
            role="alert"
            className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-[10px] text-rose-200"
          >
            {themeError}
          </p>
        )}

        {section === 'dashboard' && (
          <DashboardSection
            session={session}
            onNavigate={setSection}
            onOpenCompany={openCompanyProfile}
          />
        )}
        {section === 'discover' && (
          <DiscoverSection
            session={session}
            selectedCompanyId={selectedCompanyId}
            onSelect={setSelectedCompanyId}
            onAsk={openAssistant}
            onSupport={setSupportCompany}
          />
        )}
        {section === 'services' && (
          <ServicesSection session={session} onOpenCompany={openCompanyProfile} />
        )}
        {section === 'orders' && <OrdersSection session={session} preset="orders" />}
        {section === 'quotes' && <OrdersSection session={session} preset="quotes" />}
        {section === 'payments' && <OrdersSection session={session} preset="payments" />}
        {section === 'deliverables' && <DeliverablesSection session={session} />}
        {section === 'support' && (
          <SupportSection
            session={session}
            onOpenSupport={setSupportCompany}
            onOpenCompany={openCompanyProfile}
            onOpenAssistant={() => {
              setAssistantPrompt('');
              setSection('assistant');
            }}
          />
        )}
        {section === 'assistant' && (
          <AssistantSection
            session={session}
            initialPrompt={assistantPrompt}
            onOpenCompany={openCompanyProfile}
          />
        )}
        {section === 'notifications' && (
          <NotificationsSection session={session} onNavigate={setSection} />
        )}
        {section === 'companies' && (
          <MyCompaniesSection
            session={session}
            onSupport={setSupportCompany}
            onOpenCompany={openCompanyProfile}
          />
        )}
        {section === 'profile' && <ProfileSettingsSection session={session} />}
      </main>

      {supportCompany && (
        <SupportDrawer
          key={supportCompany.id}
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
        <article key={company.id} className={`${panelClass} flex min-w-0 flex-col gap-3 p-4`}>
          <div className="flex items-start justify-between gap-2">
            <div className="min-w-0">
              <h2 className="break-words text-sm font-semibold text-ink-100">{company.name}</h2>
              <p className="mt-0.5 break-words text-[10px] uppercase tracking-wider text-ink-500">
                {company.industry}
                {company.founded_year ? ` · est. ${company.founded_year}` : ''}
              </p>
              {company.location && (
                <p className="mt-0.5 break-words text-[10px] text-ink-500">{company.location}</p>
              )}
            </div>
            <span className="shrink-0 rounded-full border border-brand-500/25 bg-brand-500/10 px-2 py-0.5 text-[9px] text-brand-300">
              Demo
            </span>
          </div>
          <p className="min-h-[38px] break-words text-[11px] leading-relaxed text-ink-400">
            {company.tagline || company.description}
          </p>
          <div className="mt-auto flex flex-wrap gap-1.5">
            <button
              type="button"
              onClick={() => onSelect(company.id)}
              className="sp-btn-secondary px-2.5 py-1.5 text-[10px]"
            >
              <BookOpen className="h-3 w-3" /> Profile, services & pricing
            </button>
            <button
              type="button"
              onClick={() => onSupport(company)}
              className="sp-btn-secondary px-2.5 py-1.5 text-[10px]"
            >
              <MessageSquare className="h-3 w-3" /> Company support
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
    <div className={`${panelClass} flex min-h-[420px] min-w-0 flex-col`}>
      <div className="flex-1 space-y-3 overflow-y-auto p-4">
        {messages.length === 0 && (
          <div className="mx-auto max-w-md space-y-2 py-8 text-center">
            <Sparkles className="mx-auto h-6 w-6 text-brand-400" />
            <h2 className="text-sm font-semibold">Tell me what you need</h2>
            <p className="text-[11px] leading-relaxed text-ink-400">
              For example: “I need a website for my shop”, “I need a logo and brand identity”, or “I
              need AI automation for my business”. The global assistant uses the public demo
              catalogue and cannot see your private orders or customer codes.
            </p>
          </div>
        )}
        {messages.map((message, index) => (
          <div
            key={`${message.role}-${index}`}
            className={`max-w-[85%] whitespace-pre-wrap break-words rounded-2xl px-3 py-2 text-[11px] leading-relaxed ${
              message.role === 'user'
                ? 'ml-auto bg-brand-500/15 text-brand-100'
                : 'border border-ink-800 bg-ink-900/60 text-ink-200'
            }`}
          >
            {message.content}
          </div>
        ))}
        {busy && (
          <div className="flex flex-wrap items-center gap-2 text-[10px] text-ink-500">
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
                className="max-w-full truncate rounded-full border border-brand-500/25 bg-brand-500/10 px-2 py-0.5 text-[10px] text-brand-200 hover:bg-brand-500/20"
              >
                {recommendation.company_name}
              </button>
            ))}
          </div>
        )}
      </div>
      <form onSubmit={send} className="flex min-w-0 items-center gap-2 border-t border-ink-800 p-3">
        <label className="sr-only" htmlFor="customer-global-assistant-input">
          Describe what your business needs
        </label>
        <input
          id="customer-global-assistant-input"
          value={input}
          onChange={(event) => setInput(event.target.value)}
          placeholder="Describe what your business needs…"
          className="min-w-0 flex-1 rounded-xl border border-ink-700 bg-ink-950/70 px-3 py-2 text-[11px] text-ink-100 placeholder-ink-500 outline-none focus:border-brand-400/60"
        />
        <button type="submit" disabled={busy || !input.trim()} className="sp-btn-primary shrink-0 px-3 py-2 text-[10px]">
          <Send className="h-3.5 w-3.5" /> Send
        </button>
      </form>
    </div>
  );
}

function MyCompaniesSection({
  session,
  onSupport,
  onOpenCompany,
}: {
  session: CustomerAuthSession;
  onSupport: (company: CompanySummary) => void;
  onOpenCompany: (companyId: number) => void;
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
        You have no company relationships yet. Browse any company profile or ask company support
        questions without creating a relationship. A relationship is created only when you
        intentionally start an order or quotation request.
      </div>
    );
  }
  return (
    <div className="space-y-3">
      <div className={`${panelClass} flex flex-wrap items-center justify-between gap-2 p-3`}>
        <p className="max-w-2xl text-[10px] leading-relaxed text-ink-400">
          Your company relationships and purchase history. A company relationship is not the same as
          customer-code verification: verify the code provided by the company to unlock
          purchase-specific help. Order actions live under Orders, Quotes and Payments.
        </p>
        <button
          type="button"
          onClick={relationships.reload}
          className="sp-btn-secondary px-2.5 py-1.5 text-[10px]"
        >
          Refresh
        </button>
      </div>
      {rows.map((relationship) => (
        <RelationshipCard
          key={relationship.id}
          session={session}
          relationship={relationship}
          onSupport={onSupport}
          onOpenCompany={onOpenCompany}
        />
      ))}
    </div>
  );
}

function RelationshipCard({
  session,
  relationship,
  onSupport,
  onOpenCompany,
}: {
  session: CustomerAuthSession;
  relationship: CustomerRelationship;
  onSupport: (company: CompanySummary) => void;
  onOpenCompany: (companyId: number) => void;
}) {
  const detail = useAsyncData(
    () =>
      session.request<CustomerRelationshipDetail>(
        `/api/customer/relationships/${relationship.company_id}`,
      ),
    `relationship-${relationship.id}`,
  );
  const [verified, setVerified] = useState(relationship.code_verified);
  const [verifiedAt, setVerifiedAt] = useState<string | null>(relationship.code_verified_at ?? null);
  const [codeInput, setCodeInput] = useState('');
  const [verifyBusy, setVerifyBusy] = useState(false);
  const [verifyError, setVerifyError] = useState<string | null>(null);
  const [verifyNotice, setVerifyNotice] = useState<string | null>(null);
  const purchases: CustomerPurchase[] = detail.data?.purchases ?? [];

  useEffect(() => {
    setVerified(relationship.code_verified);
    setVerifiedAt(relationship.code_verified_at ?? null);
  }, [relationship.code_verified, relationship.code_verified_at]);

  const submitVerification = async (event: React.FormEvent) => {
    event.preventDefault();
    const code = codeInput.trim().toUpperCase();
    if (!code || verifyBusy) return;
    setVerifyBusy(true);
    setVerifyError(null);
    setVerifyNotice(null);
    try {
      const result = await session.request<CodeVerifyResponse>(
        `/api/customer/companies/${relationship.company_id}/verify-code`,
        {
          method: 'POST',
          body: JSON.stringify({ customer_code: code }),
        },
      );
      if (result.verified) {
        setVerified(true);
        setVerifiedAt(new Date().toISOString());
        setCodeInput('');
        setVerifyNotice('Customer code verified by the backend. Purchase-specific support is now available.');
      } else {
        setVerifyError('That code could not be verified.');
      }
    } catch (caught: unknown) {
      setVerifyError(errorText(caught, 'That code could not be verified.'));
    } finally {
      setVerifyBusy(false);
    }
  };

  return (
    <article className={`${panelClass} min-w-0 p-4`}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <h2 className="break-words text-sm font-semibold text-ink-100">
            {relationship.company_name}
          </h2>
          <div className="mt-2 flex flex-wrap gap-1.5">
            <span className="rounded-full border border-ink-700 bg-ink-900 px-2 py-0.5 text-[9px] text-ink-300">
              Company relationship linked
            </span>
            {verified ? (
              <span className="inline-flex items-center gap-1 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-[9px] text-emerald-300">
                <CheckCircle2 className="h-3 w-3" /> Customer code verified
              </span>
            ) : (
              <span className="rounded-full border border-amber-500/30 bg-amber-500/10 px-2 py-0.5 text-[9px] text-amber-200">
                Customer code not verified
              </span>
            )}
          </div>
          {verified && verifiedAt && (
            <p className="mt-1 text-[9px] text-ink-500">
              Verified by backend at {formatDateTime(verifiedAt)}
            </p>
          )}
        </div>
        <div className="flex flex-wrap gap-1.5">
          <button
            type="button"
            onClick={() => onOpenCompany(relationship.company_id)}
            className="sp-btn-secondary px-2.5 py-1.5 text-[10px]"
          >
            <BookOpen className="h-3 w-3" /> Profile
          </button>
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

      {!verified && (
        <form
          onSubmit={submitVerification}
          className="mt-3 space-y-2 rounded-xl border border-amber-500/25 bg-amber-500/5 p-3"
        >
          <p className="text-[10px] leading-relaxed text-ink-300">
            Purchase-specific support stays hidden until you explicitly verify the customer code
            provided by the company. The code is checked by the backend and is never sent to the AI
            automatically.
          </p>
          <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
            <div className="min-w-0 flex-1">
              <label
                htmlFor={`relationship-code-${relationship.id}`}
                className="block text-[9px] uppercase tracking-wider text-ink-500"
              >
                Enter customer code for {relationship.company_name}
              </label>
              <input
                id={`relationship-code-${relationship.id}`}
                value={codeInput}
                onChange={(event) => setCodeInput(event.target.value.toUpperCase())}
                placeholder="Company customer code"
                autoComplete="off"
                className="mt-1 w-full rounded-xl border border-ink-700 bg-ink-950/70 px-3 py-2 font-mono text-[11px] text-ink-100 placeholder-ink-500 outline-none focus:border-brand-400/60"
              />
            </div>
            <button
              type="submit"
              disabled={verifyBusy || !codeInput.trim()}
              className="sp-btn-primary shrink-0 px-3 py-2 text-[10px]"
            >
              {verifyBusy ? (
                <Loader2 className="h-3 w-3 animate-spin" />
              ) : (
                <ShieldCheck className="h-3 w-3" />
              )}
              Verify customer code
            </button>
          </div>
          {verifyError && (
            <p role="alert" className="text-[10px] text-rose-300">
              {verifyError}
            </p>
          )}
        </form>
      )}
      {verifyNotice && <p className="mt-2 text-[10px] text-emerald-300">{verifyNotice}</p>}

      <div className="mt-3 space-y-1.5">
        {detail.status === 'loading' && <p className="text-[10px] text-ink-500">Loading purchases…</p>}
        {detail.status === 'error' && <p className="text-[10px] text-rose-300">{detail.error}</p>}
        {detail.status === 'success' && purchases.length === 0 && (
          <p className="text-[10px] text-ink-500">No purchases on record for this company.</p>
        )}
        {purchases.map((purchase) => (
          <div key={purchase.id} className="min-w-0 rounded-xl border border-ink-800 bg-ink-950/40 px-3 py-2">
            <div className="flex flex-wrap items-center justify-between gap-2 text-[10px]">
              <span className="break-all font-mono text-ink-300">{purchase.purchase_ref}</span>
              <span className="rounded-full border border-ink-700 bg-ink-900 px-1.5 py-0.5 text-ink-400">
                {purchase.status}
              </span>
            </div>
            <div className="mt-0.5 flex flex-wrap items-center justify-between gap-2 text-[11px]">
              <span className="min-w-0 break-words text-ink-200">{purchase.service_name}</span>
              <span className="shrink-0 font-mono text-brand-200">
                {money(purchase.amount_cents, purchase.currency)}
              </span>
            </div>
            {purchase.details && <p className="mt-1 break-words text-[10px] text-ink-500">{purchase.details}</p>}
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
  const state = useCustomerAuthState();
  const [messages, setMessages] = useState<SupportMessage[]>([]);
  const [input, setInput] = useState('');
  const [code, setCode] = useState('');
  const [relationship, setRelationship] = useState<CustomerRelationship | null>(null);
  const [verifying, setVerifying] = useState(false);
  const [verifyError, setVerifyError] = useState<string | null>(null);
  const [verifyNotice, setVerifyNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [streamText, setStreamText] = useState('');
  const [elapsed, setElapsed] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [verified, setVerified] = useState<boolean | null>(null);
  const [showVerify, setShowVerify] = useState(false);
  const [needsVerification, setNeedsVerification] = useState(false);
  const [activeOrder, setActiveOrder] = useState<CustomerOrder | null>(null);
  const [orderBusy, setOrderBusy] = useState<string | null>(null);
  const [orderError, setOrderError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    let active = true;
    setMessages([]);
    setInput('');
    setCode('');
    setRelationship(null);
    setVerified(null);
    setShowVerify(false);
    setNeedsVerification(false);
    setVerifyError(null);
    setVerifyNotice(null);
    setStreamText('');
    setError(null);
    setNotice(null);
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
        if (!active) return;
        const match = rows.find((row) => row.company_id === company.id) ?? null;
        setRelationship(match);
        setVerified(match ? match.code_verified : false);
      })
      .catch(() => {
        /* verification state stays unknown until the customer acts */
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

  const submitVerification = async (event: React.FormEvent) => {
    event.preventDefault();
    const value = code.trim().toUpperCase();
    if (!value || verifying) return;
    setVerifying(true);
    setVerifyError(null);
    setVerifyNotice(null);
    try {
      const result = await session.request<CodeVerifyResponse>(
        `/api/customer/companies/${company.id}/verify-code`,
        {
          method: 'POST',
          body: JSON.stringify({ customer_code: value }),
        },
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
          // The customer code is verified explicitly through /verify-code and
          // persisted server-side; it is never auto-sent with each message.
          body: JSON.stringify({ message: text }),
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
              if (streamEvent.intent === 'payment_verification_required') {
                setNeedsVerification(true);
              }
            }
          },
        },
      );
      if (streamError) {
        setError(streamError);
        if (collected.trim()) {
          setMessages((current) => [
            ...current,
            { role: 'assistant', content: `${collected.trim()}\n\n(Response interrupted before completion.)` },
          ]);
        }
        setStreamText('');
        return;
      }
      const content = collected.trim();
      if (!content) {
        setError(
          finished
            ? 'The assistant returned no answer. Please try again.'
            : 'The assistant response ended before completion. Please try again.',
        );
        setStreamText('');
        return;
      }
      if (!finished) {
        // The connection closed without a done event. Show what arrived only
        // as an explicit partial answer; never present it as complete.
        setError('The assistant response ended before completion. Please try again.');
        setMessages((current) => [
          ...current,
          {
            role: 'assistant',
            content: `${content}\n\n(Response interrupted before completion.)`,
          },
        ]);
        setStreamText('');
        return;
      }
      setMessages((current) => [
        ...current,
        {
          role: 'assistant',
          content,
          intent: doneEvent?.intent ?? null,
          order_ref: doneEvent?.order?.order_ref ?? null,
        },
      ]);
      setStreamText('');
      if (
        relationship &&
        verified !== true &&
        /customer code|verification/i.test(content)
      ) {
        setNeedsVerification(true);
      }
      if (!relationship) {
        void session
          .request<CustomerRelationship[]>('/api/customer/relationships')
          .then((rows) => {
            const match = rows.find((row) => row.company_id === company.id) ?? null;
            if (match) {
              setRelationship(match);
              setVerified(match.code_verified);
            }
          })
          .catch(() => {
            /* relationship refresh is best-effort */
          });
      }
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
            { role: 'assistant', content: `${collected.trim()}\n\n(Response interrupted before completion.)` },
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
    <div className="fixed inset-0 z-[80] flex justify-end bg-scrim/70 backdrop-blur-sm">
      <div className="flex h-full w-full min-w-0 max-w-full flex-col border-l border-ink-800 bg-ink-950 shadow-2xl sm:max-w-lg">
        <header className="flex items-center gap-2 border-b border-ink-800 px-4 py-3">
          <MessageSquare className="h-4 w-4 shrink-0 text-brand-400" />
          <div className="min-w-0">
            <div className="truncate text-sm font-semibold">{company.name} support</div>
            <div className="text-[9px] uppercase tracking-wider text-ink-500">
              Company AI assistant · fictional demo company
            </div>
          </div>
          <button
            type="button"
            onClick={() => {
              abortRef.current?.abort();
              onClose();
            }}
            className="ml-auto shrink-0 rounded-lg border border-ink-700 px-2 py-1 text-[10px] text-ink-300 hover:bg-ink-800"
          >
            Close
          </button>
        </header>

        <div className="flex-1 space-y-3 overflow-y-auto p-4">
          <div className="rounded-xl border border-ink-800 bg-ink-900/30 p-2.5 text-[9px] leading-relaxed text-ink-400">
            <div className="mb-1 font-semibold uppercase tracking-wider text-ink-500">
              Verification states
            </div>
            <div className="flex flex-wrap justify-between gap-x-3 gap-y-0.5">
              <span>Account session:</span>
              <span className="min-w-0 break-all text-ink-300">
                Signed in{state.me?.email ? ` as ${state.me.email}` : ''}
              </span>
            </div>
            <div className="flex flex-wrap justify-between gap-x-3 gap-y-0.5">
              <span>Email address:</span>
              <span className="text-ink-300">
                {state.me?.email_verified ? 'Verified' : 'Not verified'}
              </span>
            </div>
            <div className="flex flex-wrap justify-between gap-x-3 gap-y-0.5">
              <span>Company relationship:</span>
              <span className="text-ink-300">
                {relationship ? 'Linked' : 'Not linked (created only when you place an order)'}
              </span>
            </div>
            <div className="flex flex-wrap justify-between gap-x-3 gap-y-0.5">
              <span>Customer code:</span>
              <span className={verified ? 'text-emerald-300' : 'text-ink-300'}>
                {verified === true
                  ? 'Verified by the backend'
                  : verifying
                    ? 'Verifying…'
                    : relationship
                      ? 'Not verified — general support available'
                      : 'Not verified — general support available'}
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
          </div>

          {relationship && verified !== true && (showVerify || needsVerification) && (
            <form
              onSubmit={submitVerification}
              className="space-y-2 rounded-xl border border-amber-500/25 bg-amber-500/5 p-3"
            >
              <label
                htmlFor={`support-customer-code-${company.id}`}
                className="block text-[10px] font-medium text-ink-200"
              >
                Verify customer code for {company.name}
              </label>
              <p className="text-[9px] leading-relaxed text-ink-500">
                Enter the code provided by the company to unlock purchase-specific help. It is
                checked by the backend and never sent to the AI model. Company profile questions
                work without it.
              </p>
              <div className="flex flex-wrap gap-2">
                <input
                  id={`support-customer-code-${company.id}`}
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
          {verifyNotice && <p className="text-[10px] text-emerald-300">{verifyNotice}</p>}

          {messages.length === 0 && !busy && (
            <p className="mx-auto max-w-sm py-4 text-center text-[11px] leading-relaxed text-ink-500">
              Ask about services, pricing, company owners or an existing purchase, or say “order the
              Business Website package” to prepare a draft.
            </p>
          )}
          {messages.map((message, index) => (
            <div
              key={`${message.role}-${index}`}
              className={`max-w-[88%] whitespace-pre-wrap break-words rounded-2xl px-3 py-2 text-[11px] leading-relaxed ${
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
            <div className="max-w-[88%] whitespace-pre-wrap break-words rounded-2xl border border-ink-800 bg-ink-900/60 px-3 py-2 text-[11px] leading-relaxed text-ink-200">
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
                <span className="break-all font-mono text-[10px] text-brand-200">{activeOrder.order_ref}</span>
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
          {verified === true && (
            <p className="inline-flex items-center gap-1 rounded-full border border-brand-500/25 bg-brand-500/10 px-2 py-0.5 text-[9px] text-brand-300">
              <CheckCircle2 className="h-3 w-3" /> Customer code verified by the backend
            </p>
          )}
          {notice && <p className="text-[10px] text-ink-400">{notice}</p>}
          {error && <p role="alert" className="text-[10px] text-rose-300">{error}</p>}
          <p className="flex items-start gap-1 rounded-lg border border-ink-800/70 bg-ink-950/40 px-2 py-1.5 text-[9px] leading-relaxed text-ink-500">
            <ShieldCheck className="mt-0.5 h-3 w-3 shrink-0 text-ink-500" />
            Answers use this company&apos;s catalogue and your verified records only. Order drafts
            need your explicit confirmation; no online payment exists in this demo.
          </p>
        </div>

        <form onSubmit={send} className="space-y-2 border-t border-ink-800 p-3">
          <div className="flex min-w-0 items-center gap-2">
            <label className="sr-only" htmlFor={`company-support-message-${company.id}`}>
              Ask this company&apos;s support assistant
            </label>
            <input
              id={`company-support-message-${company.id}`}
              value={input}
              onChange={(event) => setInput(event.target.value)}
              placeholder="Ask this company's support assistant…"
              className="min-w-0 flex-1 rounded-xl border border-ink-700 bg-ink-950/70 px-3 py-2 text-[11px] text-ink-100 placeholder-ink-500 outline-none focus:border-brand-400/60"
            />
            <button
              type="submit"
              disabled={busy || !input.trim()}
              className="sp-btn-primary shrink-0 px-3 py-2 text-[10px]"
            >
              <Send className="h-3.5 w-3.5" /> Send
            </button>
          </div>
          <p className="text-[9px] leading-relaxed text-ink-500">
            For example: “What does the Business Website package include?” or “Where is my order?”
            Purchase-specific details stay hidden until a customer code is verified.
          </p>
        </form>
      </div>
    </div>
  );
}
