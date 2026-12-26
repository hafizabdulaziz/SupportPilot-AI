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
  ShieldCheck,
  Sparkles,
  Sun,
  UserRound,
} from 'lucide-react';
import { useTheme } from '../theme/ThemeProvider.tsx';
import { useCustomerAuth, useCustomerAuthState } from './CustomerAuthContext.tsx';
import { ChatWorkspace } from './ChatWorkspace.tsx';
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
import type { CustomerAuthSession } from './session.ts';
import type {
  CodeVerifyResponse,
  CompanyDirectory,
  CompanySummary,
  CustomerOrder,
  CustomerPurchase,
  CustomerRelationship,
  CustomerRelationshipDetail,
  CustomerTheme,
} from './types.ts';
import {
  ErrorPanel,
  LoadingPanel,
  errorText,
  formatDateTime,
  money,
  panelClass,
  paymentLabel,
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
                onClick={() => {
                  if (item.id === 'assistant') setAssistantPrompt('');
                  setSection(item.id);
                }}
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
          <div className={`${panelClass} p-6 text-center text-[11px] text-ink-400`}>
            Loading your AI assistant?
          </div>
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

      {section === 'assistant' && (
        <ChatWorkspace
          key="general-chat"
          session={session}
          company={null}
          initialPrompt={assistantPrompt}
          onClose={() => setSection('dashboard')}
          onOpenCompany={(companyId) => {
            setSelectedCompanyId(companyId);
            setSection('discover');
          }}
        />
      )}
      {supportCompany && (
        <ChatWorkspace
          key={`company-chat-${supportCompany.id}`}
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
