import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity,
  Bell,
  BookOpen,
  Building2,
  CheckCircle2,
  ClipboardList,
  Clock,
  FileText,
  LayoutDashboard,
  Loader2,
  LogOut,
  Mail,
  MessageSquare,
  Moon,
  Package,
  RefreshCw,
  Search,
  ShieldCheck,
  Sparkles,
  Sun,
  Trash2,
  Upload,
  UserRound,
  XCircle,
} from 'lucide-react';
import { useTheme } from '../theme/ThemeProvider.tsx';
import { useCustomerAuth, useCustomerAuthState } from './CustomerAuthContext.tsx';
import type { CustomerAuthSession } from './session.ts';
import type {
  CompanyDetail,
  CompanyDirectory,
  CompanySummary,
  CustomerActivityEvent,
  CustomerOrder,
  CustomerOrderSummary,
  CustomerRelationship,
  CustomerSessionInfo,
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
  statusClass,
  statusLabel,
  useAsyncData,
} from './ui.tsx';

export type CustomerSection =
  | 'dashboard'
  | 'discover'
  | 'services'
  | 'orders'
  | 'quotes'
  | 'payments'
  | 'deliverables'
  | 'support'
  | 'assistant'
  | 'notifications'
  | 'companies'
  | 'profile';

interface OrderStats {
  total: number;
  quoteRequests: number;
  pendingManualPayment: number;
  open: number;
}

function orderStats(orders: CustomerOrderSummary[]): OrderStats {
  return {
    total: orders.length,
    quoteRequests: orders.filter((order) =>
      ['quotation_requested', 'quotation_sent'].includes(order.status),
    ).length,
    pendingManualPayment: orders.filter((order) => order.status === 'pending_payment').length,
    open: orders.filter((order) =>
      ['draft', 'quotation_requested', 'quotation_sent', 'pending_payment', 'in_progress'].includes(
        order.status,
      ),
    ).length,
  };
}

export function DashboardSection({
  session,
  onNavigate,
  onOpenCompany,
}: {
  session: CustomerAuthSession;
  onNavigate: (section: CustomerSection) => void;
  onOpenCompany: (companyId: number) => void;
}) {
  const state = useCustomerAuthState();
  const data = useAsyncData(
    async () => {
      const [orders, relationships] = await Promise.all([
        session.request<CustomerOrderSummary[]>('/api/customer/orders'),
        session.request<CustomerRelationship[]>('/api/customer/relationships'),
      ]);
      return { orders, relationships };
    },
    'customer-dashboard',
  );

  if (data.status === 'loading') return <LoadingPanel label="Loading your dashboard…" />;
  if (data.status === 'error' || !data.data) {
    return (
      <ErrorPanel
        message={data.error ?? 'Could not load your dashboard.'}
        onRetry={data.reload}
      />
    );
  }

  const orders = data.data.orders;
  const relationships = data.data.relationships;
  const stats = orderStats(orders);
  const verifiedCodes = relationships.filter((row) => row.code_verified).length;

  return (
    <div className="space-y-3">
      <section className={`${panelClass} p-4 sm:p-5`}>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <h1 className="flex items-center gap-2 text-lg font-semibold text-ink-100">
              <LayoutDashboard className="h-4 w-4 shrink-0 text-brand-400" />
              <span className="min-w-0 break-words">
                {state.me?.returning_customer ? 'Welcome back' : 'Welcome'},{' '}
                {state.me?.full_name || 'Customer'}
              </span>
            </h1>
            <p className="mt-1 max-w-2xl text-[11px] leading-relaxed text-ink-400">
              Your customer dashboard for company discovery, orders, manual/offline payments,
              catalogue deliverables and support. Only your own account data is shown.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => onNavigate('discover')}
              className="sp-btn-primary px-3 py-1.5 text-[10px]"
            >
              <Building2 className="h-3 w-3" /> Discover companies
            </button>
            <button
              type="button"
              onClick={() => onNavigate('assistant')}
              className="sp-btn-secondary px-3 py-1.5 text-[10px]"
            >
              <Sparkles className="h-3 w-3" /> Ask AI assistant
            </button>
          </div>
        </div>
      </section>

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <DashboardStat
          label="Orders & requests"
          value={String(stats.total)}
          hint={`${stats.open} open`}
          icon={<ClipboardList className="h-4 w-4 text-brand-400" />}
          onClick={() => onNavigate('orders')}
        />
        <DashboardStat
          label="Quotations"
          value={String(stats.quoteRequests)}
          hint="Requests and manual quotes"
          icon={<FileText className="h-4 w-4 text-brand-400" />}
          onClick={() => onNavigate('quotes')}
        />
        <DashboardStat
          label="Manual payments"
          value={String(stats.pendingManualPayment)}
          hint="Awaiting manual/offline payment"
          icon={<ShieldCheck className="h-4 w-4 text-brand-400" />}
          onClick={() => onNavigate('payments')}
        />
        <DashboardStat
          label="Company relationships"
          value={String(relationships.length)}
          hint={`${verifiedCodes} customer code${verifiedCodes === 1 ? '' : 's'} verified`}
          icon={<Building2 className="h-4 w-4 text-brand-400" />}
          onClick={() => onNavigate('companies')}
        />
      </div>

      <div className="grid grid-cols-1 gap-3 lg:grid-cols-[1.2fr_1fr]">
        <section className={`${panelClass} min-w-0 p-4`}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-xs font-semibold text-ink-200">Recent orders</h2>
            <button
              type="button"
              onClick={() => onNavigate('orders')}
              className="text-[10px] text-brand-300 hover:text-brand-200"
            >
              View all orders
            </button>
          </div>
          {orders.length === 0 ? (
            <p className="mt-3 text-[10px] leading-relaxed text-ink-500">
              No orders yet. Open a company profile to prepare a draft from a package or service.
            </p>
          ) : (
            <div className="mt-3 space-y-2">
              {orders.slice(0, 3).map((order) => (
                <article
                  key={order.id}
                  className="rounded-xl border border-ink-800 bg-ink-950/40 p-3"
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="font-mono text-[10px] text-brand-200">
                          {order.order_ref}
                        </span>
                        <span
                          className={`rounded-full border px-2 py-0.5 text-[9px] ${statusClass(order.status)}`}
                        >
                          {statusLabel(order.status)}
                        </span>
                      </div>
                      <p className="mt-1 break-words text-[11px] font-medium text-ink-100">
                        {order.item_summary || 'Order request'}
                      </p>
                      <p className="text-[9px] text-ink-500">{order.company_name}</p>
                    </div>
                    <div className="text-right">
                      <div className="font-mono text-[11px] text-brand-200">
                        {money(
                          order.quotation_amount_cents ?? order.total_cents,
                          order.currency,
                        )}
                      </div>
                      <div className="mt-0.5 max-w-[150px] text-[9px] leading-snug text-ink-500">
                        {paymentLabel(order.payment_status)}
                      </div>
                    </div>
                  </div>
                </article>
              ))}
            </div>
          )}
        </section>

        <section className={`${panelClass} min-w-0 p-4`}>
          <h2 className="flex items-center gap-1.5 text-xs font-semibold text-ink-200">
            <ShieldCheck className="h-3.5 w-3.5 text-brand-400" /> Verification states
          </h2>
          <p className="mt-1 text-[9px] leading-relaxed text-ink-500">
            Each state is separate. A company relationship never implies customer-code verification,
            and verification is always decided by the backend.
          </p>
          <dl className="mt-3 space-y-2 text-[10px]">
            <VerificationRow
              label="Account session"
              value="Signed in"
              ok
            />
            <VerificationRow
              label="Email address"
              value={state.me?.email_verified ? 'Verified' : 'Not verified'}
              ok={Boolean(state.me?.email_verified)}
            />
            <VerificationRow
              label="Company relationships"
              value={`${relationships.length} linked`}
              ok={relationships.length > 0}
            />
            <VerificationRow
              label="Customer codes"
              value={`${verifiedCodes} of ${relationships.length} verified`}
              ok={verifiedCodes > 0 && verifiedCodes === relationships.length}
            />
            <VerificationRow
              label="Order access"
              value="Your account sees only your own orders; purchase-specific AI support requires a verified customer code."
              ok={relationships.length > 0}
            />
          </dl>
          {relationships.length > 0 && (
            <div className="mt-3 flex flex-wrap gap-1.5">
              {relationships.slice(0, 4).map((row) => (
                <button
                  key={row.id}
                  type="button"
                  onClick={() => onOpenCompany(row.company_id)}
                  className="max-w-full truncate rounded-full border border-ink-700 bg-ink-900 px-2 py-0.5 text-[9px] text-ink-300 hover:text-ink-100"
                >
                  {row.company_name}
                </button>
              ))}
            </div>
          )}
        </section>
      </div>

      <section className={`${panelClass} p-4`}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="flex items-center gap-1.5 text-xs font-semibold text-ink-200">
            <MessageSquare className="h-3.5 w-3.5 text-brand-400" /> Support and deliverables
          </h2>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => onNavigate('support')}
              className="sp-btn-secondary px-2.5 py-1.5 text-[10px]"
            >
              Company support
            </button>
            <button
              type="button"
              onClick={() => onNavigate('deliverables')}
              className="sp-btn-secondary px-2.5 py-1.5 text-[10px]"
            >
              <Package className="h-3 w-3" /> Deliverables
            </button>
            <button
              type="button"
              onClick={() => onNavigate('notifications')}
              className="sp-btn-secondary px-2.5 py-1.5 text-[10px]"
            >
              <Bell className="h-3 w-3" /> Notifications
            </button>
          </div>
        </div>
        <p className="mt-2 text-[10px] leading-relaxed text-ink-500">
          Payment is always manual/offline — no online payment is taken or confirmed in this portal.
          Order status and payment status are read from backend records only.
        </p>
      </section>
    </div>
  );
}

function DashboardStat({
  label,
  value,
  hint,
  icon,
  onClick,
}: {
  label: string;
  value: string;
  hint: string;
  icon: React.ReactNode;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`${panelClass} min-w-0 p-3 text-left transition-colors hover:border-brand-500/40 sm:p-4`}
    >
      <div className="flex items-center justify-between gap-2">
        <span className="text-[9px] uppercase tracking-wider text-ink-500">{label}</span>
        {icon}
      </div>
      <div className="mt-1 font-mono text-xl text-ink-100">{value}</div>
      <div className="mt-0.5 break-words text-[9px] leading-snug text-ink-500">{hint}</div>
    </button>
  );
}

function VerificationRow({
  label,
  value,
  ok,
}: {
  label: string;
  value: string;
  ok: boolean;
}) {
  return (
    <div className="flex items-start justify-between gap-2 rounded-lg border border-ink-800 bg-ink-950/40 px-2.5 py-2">
      <dt className="shrink-0 text-ink-500">{label}</dt>
      <dd className="flex min-w-0 items-start gap-1 text-right text-ink-300">
        {ok ? (
          <CheckCircle2 className="mt-0.5 h-3 w-3 shrink-0 text-emerald-300" />
        ) : (
          <XCircle className="mt-0.5 h-3 w-3 shrink-0 text-amber-300" />
        )}
        <span className="min-w-0 break-words">{value}</span>
      </dd>
    </div>
  );
}

export function ServicesSection({
  session,
  onOpenCompany,
}: {
  session: CustomerAuthSession;
  onOpenCompany: (companyId: number) => void;
}) {
  const [query, setQuery] = useState('');
  const data = useAsyncData(
    async () => {
      const directory = await session.request<CompanyDirectory>('/api/customer/companies');
      return Promise.all(
        directory.companies.map((company) =>
          session.request<CompanyDetail>(`/api/customer/companies/${company.id}`),
        ),
      );
    },
    'services-catalogue',
  );

  const details = data.data ?? [];
  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    if (!needle) return details;
    return details.filter((company) => {
      const haystack = [
        company.name,
        company.tagline ?? '',
        ...company.services.flatMap((service) => [
          service.name,
          service.description ?? '',
          service.category ?? '',
          ...service.packages.flatMap((item) => [item.name, item.description ?? '']),
        ]),
      ]
        .join(' ')
        .toLowerCase();
      return haystack.includes(needle);
    });
  }, [details, query]);

  return (
    <section className="space-y-3">
      <div className={`${panelClass} p-4`}>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <h1 className="flex items-center gap-1.5 text-sm font-semibold text-ink-100">
              <BookOpen className="h-4 w-4 shrink-0 text-brand-400" /> Services and packages
            </h1>
            <p className="mt-1 max-w-2xl text-[10px] leading-relaxed text-ink-500">
              Browse the published catalogue across all companies. Open a company profile to see
              full details, policies and prepare an order or quotation request.
            </p>
          </div>
          <button
            type="button"
            onClick={data.reload}
            className="sp-btn-secondary px-2.5 py-1.5 text-[10px]"
          >
            <RefreshCw className="h-3 w-3" /> Refresh
          </button>
        </div>
        <label className="mt-3 flex min-w-0 items-center gap-2 rounded-xl border border-ink-700 bg-ink-950/70 px-3 py-2 focus-within:border-brand-400/60">
          <Search className="h-3.5 w-3.5 shrink-0 text-ink-500" />
          <span className="sr-only">Search services and packages</span>
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search services, packages or companies…"
            className="min-w-0 flex-1 bg-transparent text-[11px] text-ink-100 placeholder-ink-500 outline-none"
          />
        </label>
      </div>

      {data.status === 'loading' && <LoadingPanel label="Loading services and packages…" />}
      {data.status === 'error' && (
        <ErrorPanel
          message={data.error ?? 'Could not load the services catalogue.'}
          onRetry={data.reload}
        />
      )}
      {data.status === 'success' && filtered.length === 0 && (
        <div className={`${panelClass} p-6 text-center text-[11px] text-ink-400`}>
          No services or packages match “{query.trim()}”.
        </div>
      )}
      {data.status === 'success' && filtered.length > 0 && (
        <div className="space-y-3">
          {filtered.map((company) => (
            <article key={company.id} className={`${panelClass} min-w-0 p-4`}>
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="min-w-0">
                  <h2 className="break-words text-sm font-semibold text-ink-100">
                    {company.name}
                  </h2>
                  <p className="mt-0.5 text-[10px] text-ink-500">
                    {company.services.length} services · {company.packages.length} packages
                    {company.location ? ` · ${company.location}` : ''}
                  </p>
                  {company.tagline && (
                    <p className="mt-1 text-[10px] text-brand-200">{company.tagline}</p>
                  )}
                </div>
                <button
                  type="button"
                  onClick={() => onOpenCompany(company.id)}
                  className="sp-btn-secondary px-2.5 py-1.5 text-[10px]"
                >
                  Open profile & policies
                </button>
              </div>

              <div className="mt-3 grid grid-cols-1 gap-2 md:grid-cols-2">
                {company.services.map((service) => (
                  <div
                    key={service.id}
                    className="min-w-0 rounded-xl border border-ink-800 bg-ink-950/40 p-3"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h3 className="min-w-0 break-words text-[11px] font-medium text-ink-100">
                        {service.name}
                      </h3>
                      {service.category && (
                        <span className="rounded bg-ink-800 px-1.5 py-0.5 text-[8px] uppercase tracking-wider text-ink-400">
                          {service.category}
                        </span>
                      )}
                    </div>
                    {(service.description || service.full_description) && (
                      <p className="mt-1 break-words text-[10px] leading-relaxed text-ink-400">
                        {service.description || service.full_description}
                      </p>
                    )}
                    {service.packages.length > 0 ? (
                      <ul className="mt-2 space-y-1.5">
                        {service.packages.map((item) => (
                          <li
                            key={item.id}
                            className="flex flex-wrap items-start justify-between gap-2 rounded-lg border border-ink-800/70 bg-ink-900/30 px-2.5 py-1.5"
                          >
                            <div className="min-w-0">
                              <div className="break-words text-[10px] font-medium text-ink-200">
                                {item.name}
                              </div>
                              {item.description && (
                                <div className="mt-0.5 break-words text-[9px] leading-snug text-ink-500">
                                  {item.description}
                                </div>
                              )}
                            </div>
                            <span className="shrink-0 font-mono text-[10px] text-brand-200">
                              {item.is_quote_based && item.price_cents === null
                                ? 'Custom quotation'
                                : item.price_cents === null || item.price_cents <= 0
                                  ? 'Pricing unavailable'
                                  : money(item.price_cents, item.currency)}
                            </span>
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <p className="mt-2 text-[9px] text-ink-500">
                        Quote-based service — request a quotation from the company profile.
                      </p>
                    )}
                  </div>
                ))}
              </div>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}

export function DeliverablesSection({ session }: { session: CustomerAuthSession }) {
  const data = useAsyncData(
    async () => {
      const summaries = await session.request<CustomerOrderSummary[]>('/api/customer/orders');
      const eligible = summaries.filter((order) =>
        ['pending_payment', 'in_progress', 'completed', 'quotation_sent'].includes(order.status),
      );
      return Promise.all(
        eligible.map((order) =>
          session.request<CustomerOrder>(`/api/customer/orders/${order.id}`),
        ),
      );
    },
    'customer-deliverables',
  );

  return (
    <section className="space-y-3">
      <div className={`${panelClass} p-4`}>
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="min-w-0">
            <h1 className="flex items-center gap-1.5 text-sm font-semibold text-ink-100">
              <Package className="h-4 w-4 shrink-0 text-brand-400" /> Deliverables
            </h1>
            <p className="mt-1 max-w-2xl text-[10px] leading-relaxed text-ink-500">
              Catalogue deliverables for your submitted orders and the current backend order status.
              This portal does not store uploaded files or track file downloads; actual delivery
              is arranged manually with each company.
            </p>
          </div>
          <button
            type="button"
            onClick={data.reload}
            className="sp-btn-secondary px-2.5 py-1.5 text-[10px]"
          >
            <RefreshCw className="h-3 w-3" /> Refresh
          </button>
        </div>
      </div>

      {data.status === 'loading' && <LoadingPanel label="Loading deliverables…" />}
      {data.status === 'error' && (
        <ErrorPanel
          message={data.error ?? 'Could not load deliverables.'}
          onRetry={data.reload}
        />
      )}
      {data.status === 'success' && (data.data ?? []).length === 0 && (
        <div className={`${panelClass} p-6 text-center text-[11px] text-ink-400`}>
          No submitted orders have catalogue deliverables yet. Confirm a draft order to see its
          package deliverables here.
        </div>
      )}
      {data.status === 'success' &&
        (data.data ?? []).map((order) => (
          <article key={order.id} className={`${panelClass} min-w-0 p-4`}>
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-[11px] text-brand-200">{order.order_ref}</span>
                  <span
                    className={`rounded-full border px-2 py-0.5 text-[9px] ${statusClass(order.status)}`}
                  >
                    {statusLabel(order.status)}
                  </span>
                </div>
                <p className="mt-0.5 break-words text-[10px] text-ink-500">
                  {order.company_name}
                  {order.completed_at ? ` · completed ${formatDateTime(order.completed_at)}` : ''}
                </p>
              </div>
              <span className="text-[9px] text-ink-500">Payment: {paymentLabel(order.payment_status)}</span>
            </div>
            <div className="mt-3 grid grid-cols-1 gap-2 md:grid-cols-2">
              {order.items.map((item) => (
                <div
                  key={item.id}
                  className="min-w-0 rounded-xl border border-ink-800 bg-ink-950/40 p-3"
                >
                  <h2 className="break-words text-[11px] font-medium text-ink-100">
                    {item.package_name || item.service_name}
                  </h2>
                  {item.package_name && (
                    <p className="text-[9px] text-ink-500">{item.service_name}</p>
                  )}
                  {item.deliverables.length > 0 ? (
                    <ul className="mt-2 list-disc space-y-0.5 pl-4 text-[10px] text-ink-400">
                      {item.deliverables.map((deliverable) => (
                        <li key={deliverable} className="break-words">
                          {deliverable}
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="mt-2 text-[10px] text-ink-500">
                      No catalogue deliverables are listed for this item.
                    </p>
                  )}
                </div>
              ))}
            </div>
          </article>
        ))}
    </section>
  );
}

interface NotificationItem {
  id: string;
  title: string;
  detail: string;
  tone: 'info' | 'attention' | 'success';
  section: CustomerSection;
}

function deriveNotifications(
  orders: CustomerOrderSummary[],
  relationships: CustomerRelationship[],
): NotificationItem[] {
  const items: NotificationItem[] = [];
  for (const order of orders) {
    if (order.status === 'pending_payment') {
      items.push({
        id: `payment-${order.id}`,
        title: `${order.order_ref} is awaiting manual/offline payment`,
        detail: `Contact ${order.company_name} to arrange payment. No online payment has been taken or confirmed.`,
        tone: 'attention',
        section: 'payments',
      });
    } else if (order.status === 'quotation_sent') {
      items.push({
        id: `quote-sent-${order.id}`,
        title: `Manual quotation ready for ${order.order_ref}`,
        detail: `${order.company_name} sent a quotation${
          order.quotation_amount_cents !== null && order.quotation_amount_cents !== undefined
            ? ` for ${money(order.quotation_amount_cents, order.currency)}`
            : ''
        }. Review it in Quotations before accepting.`,
        tone: 'attention',
        section: 'quotes',
      });
    } else if (order.status === 'quotation_requested') {
      items.push({
        id: `quote-requested-${order.id}`,
        title: `Quotation requested for ${order.order_ref}`,
        detail: `${order.company_name} will prepare a manual quotation. No price is fixed and no payment has been taken.`,
        tone: 'info',
        section: 'quotes',
      });
    } else if (order.status === 'draft') {
      items.push({
        id: `draft-${order.id}`,
        title: `Draft ${order.order_ref} is not submitted`,
        detail: 'Nothing has been submitted or charged. Confirm or discard the draft in Orders.',
        tone: 'info',
        section: 'orders',
      });
    } else if (order.status === 'completed') {
      items.push({
        id: `completed-${order.id}`,
        title: `${order.order_ref} is marked completed`,
        detail: 'Review the catalogue deliverables for this order. Payment remains a manual/offline arrangement with the company.',
        tone: 'success',
        section: 'deliverables',
      });
    }
  }
  for (const relationship of relationships) {
    if (!relationship.code_verified) {
      items.push({
        id: `verify-${relationship.id}`,
        title: `Purchase-specific support locked for ${relationship.company_name}`,
        detail:
          'General company support works normally. Verify the customer code provided by the company in My companies when you need purchase-specific help.',
        tone: 'info',
        section: 'companies',
      });
    }
  }
  return items;
}

export function NotificationsSection({
  session,
  onNavigate,
}: {
  session: CustomerAuthSession;
  onNavigate: (section: CustomerSection) => void;
}) {
  const data = useAsyncData(
    async () => {
      const [orders, relationships] = await Promise.all([
        session.request<CustomerOrderSummary[]>('/api/customer/orders'),
        session.request<CustomerRelationship[]>('/api/customer/relationships'),
      ]);
      return deriveNotifications(orders, relationships);
    },
    'customer-notifications',
  );
  const items = data.data ?? [];

  return (
    <section className="space-y-3">
      <div className={`${panelClass} p-4`}>
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="min-w-0">
            <h1 className="flex items-center gap-1.5 text-sm font-semibold text-ink-100">
              <Bell className="h-4 w-4 shrink-0 text-brand-400" /> Notifications
            </h1>
            <p className="mt-1 max-w-2xl text-[10px] leading-relaxed text-ink-500">
              Derived from your live orders and company relationships. No external email or SMS
              notifications are sent.
            </p>
          </div>
          <button
            type="button"
            onClick={data.reload}
            className="sp-btn-secondary px-2.5 py-1.5 text-[10px]"
          >
            <RefreshCw className="h-3 w-3" /> Refresh
          </button>
        </div>
      </div>

      {data.status === 'loading' && <LoadingPanel label="Loading notifications…" />}
      {data.status === 'error' && (
        <ErrorPanel
          message={data.error ?? 'Could not load notifications.'}
          onRetry={data.reload}
        />
      )}
      {data.status === 'success' && items.length === 0 && (
        <div className={`${panelClass} p-6 text-center text-[11px] text-ink-400`}>
          Nothing needs your attention right now.
        </div>
      )}
      {data.status === 'success' && items.length > 0 && (
        <div className="space-y-2">
          {items.map((item) => (
            <article
              key={item.id}
              className={`${panelClass} flex min-w-0 flex-wrap items-start justify-between gap-3 p-3.5`}
            >
              <div className="flex min-w-0 flex-1 items-start gap-2">
                <span
                  className={`mt-1 h-2 w-2 shrink-0 rounded-full ${
                    item.tone === 'attention'
                      ? 'bg-amber-400'
                      : item.tone === 'success'
                        ? 'bg-emerald-400'
                        : 'bg-brand-400'
                  }`}
                />
                <div className="min-w-0">
                  <h2 className="break-words text-[11px] font-medium text-ink-100">
                    {item.title}
                  </h2>
                  <p className="mt-0.5 break-words text-[10px] leading-relaxed text-ink-400">
                    {item.detail}
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => onNavigate(item.section)}
                className="sp-btn-secondary shrink-0 px-2.5 py-1.5 text-[10px]"
              >
                Open
              </button>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}

export function SupportSection({
  session,
  onOpenSupport,
  onOpenCompany,
  onOpenAssistant,
}: {
  session: CustomerAuthSession;
  onOpenSupport: (company: CompanySummary) => void;
  onOpenCompany: (companyId: number) => void;
  onOpenAssistant: () => void;
}) {
  const data = useAsyncData(
    async () => {
      const [directory, relationships] = await Promise.all([
        session.request<CompanyDirectory>('/api/customer/companies'),
        session.request<CustomerRelationship[]>('/api/customer/relationships'),
      ]);
      return { directory, relationships };
    },
    'customer-support-hub',
  );

  if (data.status === 'loading') return <LoadingPanel label="Loading support options…" />;
  if (data.status === 'error' || !data.data) {
    return (
      <ErrorPanel
        message={data.error ?? 'Could not load support options.'}
        onRetry={data.reload}
      />
    );
  }
  const { directory, relationships } = data.data;
  const byCompany = new Map(relationships.map((row) => [row.company_id, row]));

  return (
    <section className="space-y-3">
      <div className={`${panelClass} p-4`}>
        <h1 className="flex items-center gap-1.5 text-sm font-semibold text-ink-100">
          <MessageSquare className="h-4 w-4 shrink-0 text-brand-400" /> Support and company AI
        </h1>
        <p className="mt-1 max-w-2xl text-[10px] leading-relaxed text-ink-500">
          Each company has its own AI support assistant grounded in that company&apos;s catalogue and
          your verified records only. Purchase-specific answers require an explicitly verified
          customer code; the assistant never decides verification or payment state.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
        {directory.companies.map((company) => {
          const relationship = byCompany.get(company.id);
          return (
            <article key={company.id} className={`${panelClass} min-w-0 p-4`}>
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="min-w-0">
                  <h2 className="break-words text-sm font-semibold text-ink-100">
                    {company.name}
                  </h2>
                  <p className="mt-0.5 break-words text-[10px] text-ink-500">
                    {company.tagline || company.description}
                  </p>
                </div>
                <span
                  className={`shrink-0 rounded-full border px-2 py-0.5 text-[9px] ${
                    relationship?.code_verified
                      ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300'
                      : relationship
                        ? 'border-amber-500/30 bg-amber-500/10 text-amber-200'
                        : 'border-ink-700 bg-ink-900 text-ink-400'
                  }`}
                >
                  {relationship?.code_verified
                    ? 'Customer code verified'
                    : relationship
                      ? 'Customer code not verified'
                      : 'Not linked yet'}
                </span>
              </div>
              <div className="mt-3 flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => onOpenSupport(company)}
                  className="sp-btn-primary px-2.5 py-1.5 text-[10px]"
                >
                  <MessageSquare className="h-3 w-3" /> Open company support
                </button>
                <button
                  type="button"
                  onClick={() => onOpenCompany(company.id)}
                  className="sp-btn-secondary px-2.5 py-1.5 text-[10px]"
                >
                  Company profile
                </button>
              </div>
            </article>
          );
        })}
      </div>

      <section className={`${panelClass} min-w-0 p-4`}>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="min-w-0">
            <h2 className="flex items-center gap-1.5 text-xs font-semibold text-ink-200">
              <Sparkles className="h-3.5 w-3.5 shrink-0 text-brand-400" /> Global AI assistant
            </h2>
            <p className="mt-1 max-w-2xl text-[10px] leading-relaxed text-ink-500">
              Describe what your business needs and get recommendations from the published catalogue.
              The global assistant does not access your private orders, purchases or customer codes.
            </p>
          </div>
          <button
            type="button"
            onClick={onOpenAssistant}
            className="sp-btn-secondary shrink-0 px-2.5 py-1.5 text-[10px]"
          >
            <Sparkles className="h-3 w-3" /> Ask the assistant
          </button>
        </div>
      </section>
    </section>
  );
}

function customerInitials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return 'CU';
  return parts
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? '')
    .join('');
}

const AVATAR_MAX_BYTES = 1024 * 1024;
const AVATAR_TYPES = new Set(['image/png', 'image/jpeg', 'image/webp']);

export function ProfileSettingsSection({ session }: { session: CustomerAuthSession }) {
  const state = useCustomerAuthState();
  const { theme, setTheme } = useTheme();
  const [fullName, setFullName] = useState(state.me?.full_name ?? '');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [themeBusy, setThemeBusy] = useState(false);
  const [themeError, setThemeError] = useState<string | null>(null);
  const [themeNotice, setThemeNotice] = useState<string | null>(null);
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [passwordBusy, setPasswordBusy] = useState(false);
  const [passwordError, setPasswordError] = useState<string | null>(null);
  const [passwordNotice, setPasswordNotice] = useState<string | null>(null);
  const [avatarUrl, setAvatarUrl] = useState<string | null>(null);
  const [avatarBusy, setAvatarBusy] = useState(false);
  const [avatarError, setAvatarError] = useState<string | null>(null);
  const [avatarNotice, setAvatarNotice] = useState<string | null>(null);
  const avatarInputRef = useRef<HTMLInputElement | null>(null);
  const [sessions, setSessions] = useState<CustomerSessionInfo[]>([]);
  const [sessionsBusy, setSessionsBusy] = useState(false);
  const [sessionsError, setSessionsError] = useState<string | null>(null);
  const [sessionsNotice, setSessionsNotice] = useState<string | null>(null);
  const [activity, setActivity] = useState<CustomerActivityEvent[]>([]);
  const [activityError, setActivityError] = useState<string | null>(null);

  useEffect(() => {
    if (state.me?.full_name) setFullName(state.me.full_name);
  }, [state.me?.full_name]);

  useEffect(() => {
    let cancelled = false;
    let objectUrl: string | null = null;
    if (!state.me?.has_avatar) {
      setAvatarUrl(null);
      return;
    }
    void session
      .loadAvatar()
      .then((blob) => {
        if (cancelled || !blob) return;
        if (typeof URL.createObjectURL === 'function') {
          objectUrl = URL.createObjectURL(blob);
          setAvatarUrl(objectUrl);
        }
      })
      .catch(() => {
        if (!cancelled) setAvatarUrl(null);
      });
    return () => {
      cancelled = true;
      if (objectUrl && typeof URL.revokeObjectURL === 'function') {
        URL.revokeObjectURL(objectUrl);
      }
    };
  }, [session, state.me?.has_avatar, state.me?.avatar_updated_at]);

  const refreshSessions = async () => {
    try {
      setSessions(await session.listSessions());
      setSessionsError(null);
    } catch (caught: unknown) {
      setSessionsError(errorText(caught, 'Could not load your active sessions.'));
    }
  };

  const refreshActivity = async () => {
    try {
      setActivity(await session.accountActivity());
      setActivityError(null);
    } catch (caught: unknown) {
      setActivityError(errorText(caught, 'Could not load account activity.'));
    }
  };

  useEffect(() => {
    void refreshSessions();
    void refreshActivity();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session]);

  const saveProfile = async (event: React.FormEvent) => {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await session.updateProfile(fullName);
      setFullName(updated.full_name);
      setNotice('Your profile name was updated.');
    } catch (caught: unknown) {
      setError(errorText(caught, 'Could not update your profile.'));
    } finally {
      setBusy(false);
    }
  };

  const chooseAvatar = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file || avatarBusy) return;
    setAvatarError(null);
    setAvatarNotice(null);
    if (!AVATAR_TYPES.has(file.type)) {
      setAvatarError('Avatar must be a PNG, JPEG or WebP image.');
      return;
    }
    if (file.size > AVATAR_MAX_BYTES) {
      setAvatarError('Avatar must be 1 MiB or smaller.');
      return;
    }
    setAvatarBusy(true);
    try {
      await session.uploadAvatar(file);
      setAvatarNotice('Your avatar was saved.');
    } catch (caught: unknown) {
      setAvatarError(errorText(caught, 'Could not upload your avatar.'));
    } finally {
      setAvatarBusy(false);
    }
  };

  const removeAvatar = async () => {
    if (avatarBusy) return;
    setAvatarError(null);
    setAvatarNotice(null);
    setAvatarBusy(true);
    try {
      await session.removeAvatar();
      setAvatarUrl(null);
      setAvatarNotice('Your avatar was removed. Your initials are shown instead.');
    } catch (caught: unknown) {
      setAvatarError(errorText(caught, 'Could not remove your avatar.'));
    } finally {
      setAvatarBusy(false);
    }
  };

  const chooseTheme = async (next: CustomerTheme) => {
    if (themeBusy || next === theme) return;
    const previous = theme;
    setThemeBusy(true);
    setThemeError(null);
    setThemeNotice(null);
    setTheme(next);
    try {
      await session.updateThemePreference(next);
      setThemeNotice('Your theme preference was saved to your account.');
    } catch (caught: unknown) {
      setTheme(previous);
      setThemeError(errorText(caught, 'Could not save your theme preference.'));
    } finally {
      setThemeBusy(false);
    }
  };

  const savePassword = async (event: React.FormEvent) => {
    event.preventDefault();
    if (passwordBusy) return;
    setPasswordError(null);
    setPasswordNotice(null);
    if (!currentPassword) {
      setPasswordError('Enter your current password.');
      return;
    }
    if (newPassword.length < 8) {
      setPasswordError('New password must be at least 8 characters.');
      return;
    }
    if (newPassword === currentPassword) {
      setPasswordError('New password must be different from your current password.');
      return;
    }
    if (newPassword !== confirmPassword) {
      setPasswordError('New passwords do not match.');
      return;
    }
    setPasswordBusy(true);
    try {
      const message = await session.changePassword(currentPassword, newPassword);
      setCurrentPassword('');
      setNewPassword('');
      setConfirmPassword('');
      setPasswordNotice(message || 'Your password was updated.');
      await Promise.all([refreshSessions(), refreshActivity()]);
    } catch (caught: unknown) {
      setPasswordError(errorText(caught, 'Could not update your password.'));
    } finally {
      setPasswordBusy(false);
    }
  };

  const revokeSession = async (sessionId: number) => {
    if (sessionsBusy) return;
    setSessionsBusy(true);
    setSessionsError(null);
    setSessionsNotice(null);
    try {
      const message = await session.revokeSession(sessionId);
      setSessionsNotice(message || 'Session signed out.');
      await Promise.all([refreshSessions(), refreshActivity()]);
    } catch (caught: unknown) {
      setSessionsError(errorText(caught, 'Could not sign out that session.'));
    } finally {
      setSessionsBusy(false);
    }
  };

  const revokeOtherSessions = async () => {
    if (sessionsBusy) return;
    setSessionsBusy(true);
    setSessionsError(null);
    setSessionsNotice(null);
    try {
      const message = await session.revokeOtherSessions();
      setSessionsNotice(message || 'Other sessions were signed out.');
      await Promise.all([refreshSessions(), refreshActivity()]);
    } catch (caught: unknown) {
      setSessionsError(errorText(caught, 'Could not sign out other sessions.'));
    } finally {
      setSessionsBusy(false);
    }
  };

  const hasAvatar = Boolean(state.me?.has_avatar);
  const otherSessionCount = sessions.filter((item) => !item.current).length;

  return (
    <section className="space-y-3">
      <div className={`${panelClass} min-w-0 p-4 sm:p-5`}>
        <h1 className="flex items-center gap-1.5 text-sm font-semibold text-ink-100">
          <UserRound className="h-4 w-4 shrink-0 text-brand-400" /> Profile and settings
        </h1>
        <p className="mt-1 text-[10px] leading-relaxed text-ink-500">
          Manage your avatar, display name, password, active sessions and portal appearance.
          Profile changes and preferences are saved to your backend account; your email address is
          read-only because it is your sign-in and verification identity.
        </p>

        <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-2">
          <form onSubmit={saveProfile} className="min-w-0 space-y-2 rounded-xl border border-ink-800 bg-ink-950/40 p-3">
            <h2 className="text-xs font-semibold text-ink-200">Profile</h2>
            <div className="flex flex-wrap items-center gap-3">
              <div
                className="flex h-16 w-16 shrink-0 items-center justify-center overflow-hidden rounded-full border border-ink-700 bg-ink-900 text-sm font-semibold text-brand-200"
                aria-label="Profile avatar preview"
              >
                {hasAvatar && avatarUrl ? (
                  <img
                    src={avatarUrl}
                    alt="Profile avatar"
                    className="h-full w-full object-cover"
                  />
                ) : (
                  <span aria-label="Initials avatar">{customerInitials(fullName || state.me?.full_name || '')}</span>
                )}
              </div>
              <div className="min-w-0 flex-1 space-y-1.5">
                <input
                  ref={avatarInputRef}
                  id="customer-avatar-upload"
                  type="file"
                  accept="image/png,image/jpeg,image/webp"
                  aria-label="Upload avatar file"
                  className="sr-only"
                  onChange={(event) => void chooseAvatar(event)}
                  disabled={avatarBusy}
                />
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    onClick={() => avatarInputRef.current?.click()}
                    disabled={avatarBusy}
                    className="sp-btn-secondary px-3 py-1.5 text-[10px]"
                  >
                    {avatarBusy ? (
                      <Loader2 className="h-3 w-3 animate-spin" />
                    ) : (
                      <Upload className="h-3 w-3" />
                    )}
                    {hasAvatar ? 'Replace avatar' : 'Upload avatar'}
                  </button>
                  {hasAvatar && (
                    <button
                      type="button"
                      onClick={() => void removeAvatar()}
                      disabled={avatarBusy}
                      className="sp-btn-secondary px-3 py-1.5 text-[10px]"
                    >
                      <Trash2 className="h-3 w-3" /> Remove avatar
                    </button>
                  )}
                </div>
                <p className="text-[9px] leading-relaxed text-ink-500">
                  PNG, JPEG or WebP, up to 1 MiB. Stored persistently on your backend account.
                  Without an avatar your initials are shown.
                </p>
              </div>
            </div>
            {avatarError && (
              <p role="alert" className="text-[10px] text-rose-300">
                {avatarError}
              </p>
            )}
            {avatarNotice && <p className="text-[10px] text-emerald-300">{avatarNotice}</p>}

            <label className="block text-[10px] text-ink-400" htmlFor="customer-profile-name">
              Full name
            </label>
            <input
              id="customer-profile-name"
              value={fullName}
              onChange={(event) => setFullName(event.target.value)}
              minLength={2}
              maxLength={120}
              className="w-full rounded-xl border border-ink-700 bg-ink-950/70 px-3 py-2 text-[11px] text-ink-100 outline-none focus:border-brand-400/60"
            />
            <div>
              <div className="text-[10px] text-ink-400">Email address (read-only)</div>
              <div className="mt-1 flex min-w-0 items-center gap-1.5 rounded-xl border border-ink-800 bg-ink-900/40 px-3 py-2 text-[11px] text-ink-300">
                <Mail className="h-3.5 w-3.5 shrink-0 text-ink-500" />
                <span className="min-w-0 break-all">{state.me?.email}</span>
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <span
                className={`rounded-full border px-2 py-0.5 text-[9px] ${
                  state.me?.email_verified
                    ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300'
                    : 'border-amber-500/30 bg-amber-500/10 text-amber-200'
                }`}
              >
                Email {state.me?.email_verified ? 'verified' : 'not verified'}
              </span>
              <span className="rounded-full border border-ink-700 bg-ink-900 px-2 py-0.5 text-[9px] text-ink-400">
                Status: {state.me?.account_status ?? (state.me?.is_active === false ? 'inactive' : 'active')}
              </span>
              <span className="rounded-full border border-ink-700 bg-ink-900 px-2 py-0.5 text-[9px] text-ink-400">
                Identity: {state.me?.identity === 'customer' || !state.me?.identity ? 'Customer account' : state.me.identity}
              </span>
            </div>
            <dl className="grid grid-cols-1 gap-1 rounded-xl border border-ink-800 bg-ink-900/30 p-2.5 text-[10px] text-ink-400 sm:grid-cols-2">
              <div className="min-w-0">
                <dt>Account created</dt>
                <dd className="break-words text-ink-300">
                  {state.me?.created_at ? formatDateTime(state.me.created_at) : 'Not available'}
                </dd>
              </div>
              <div className="min-w-0">
                <dt>Email verified</dt>
                <dd className="break-words text-ink-300">
                  {state.me?.email_verified_at
                    ? formatDateTime(state.me.email_verified_at)
                    : state.me?.email_verified
                      ? 'Verified'
                      : 'Not verified'}
                </dd>
              </div>
            </dl>
            {error && (
              <p role="alert" className="text-[10px] text-rose-300">
                {error}
              </p>
            )}
            {notice && <p className="text-[10px] text-emerald-300">{notice}</p>}
            <div className="flex flex-wrap gap-2">
              <button
                type="submit"
                disabled={busy || fullName.trim().length < 2}
                className="sp-btn-primary px-3 py-1.5 text-[10px]"
              >
                {busy ? <Loader2 className="h-3 w-3 animate-spin" /> : <CheckCircle2 className="h-3 w-3" />}
                Save changes
              </button>
              <button
                type="button"
                onClick={() => void session.logout()}
                className="sp-btn-secondary px-3 py-1.5 text-[10px]"
              >
                <LogOut className="h-3 w-3" /> Sign out
              </button>
            </div>
          </form>

          <div className="min-w-0 space-y-3">
            <div className="rounded-xl border border-ink-800 bg-ink-950/40 p-3">
              <h2 className="text-xs font-semibold text-ink-200">Appearance</h2>
              <p className="mt-1 text-[10px] leading-relaxed text-ink-500">
                Choose the portal theme. Your preference is stored on your backend account and
                restored whenever you sign in.
              </p>
              <div className="mt-2 flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => void chooseTheme('dark')}
                  disabled={themeBusy}
                  aria-pressed={theme === 'dark'}
                  className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-[10px] disabled:opacity-60 ${
                    theme === 'dark'
                      ? 'border-brand-500/40 bg-brand-500/15 text-brand-200'
                      : 'border-ink-700 text-ink-300 hover:bg-ink-800'
                  }`}
                >
                  <Moon className="h-3 w-3" /> Dark
                </button>
                <button
                  type="button"
                  onClick={() => void chooseTheme('light')}
                  disabled={themeBusy}
                  aria-pressed={theme === 'light'}
                  className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-[10px] disabled:opacity-60 ${
                    theme === 'light'
                      ? 'border-brand-500/40 bg-brand-500/15 text-brand-200'
                      : 'border-ink-700 text-ink-300 hover:bg-ink-800'
                  }`}
                >
                  <Sun className="h-3 w-3" /> Light
                </button>
              </div>
              {themeError && (
                <p role="alert" className="mt-2 text-[10px] text-rose-300">
                  {themeError}
                </p>
              )}
              {themeNotice && (
                <p className="mt-2 text-[10px] text-emerald-300">{themeNotice}</p>
              )}
            </div>

            <div className="rounded-xl border border-ink-800 bg-ink-950/40 p-3">
              <h2 className="flex items-center gap-1.5 text-xs font-semibold text-ink-200">
                <ShieldCheck className="h-3.5 w-3.5 text-brand-400" /> Security and verification
              </h2>
              <ul className="mt-2 space-y-1 text-[10px] leading-relaxed text-ink-400">
                <li>Account session and email verification are separate from company relationships.</li>
                <li>Company customer codes are checked only by the backend and never displayed or auto-filled.</li>
                <li>Admin/company staff tools are not available in the customer portal.</li>
              </ul>
            </div>
          </div>
        </div>

        <div className="mt-3 grid grid-cols-1 gap-3 lg:grid-cols-2">
          <div className="min-w-0 space-y-2 rounded-xl border border-ink-800 bg-ink-950/40 p-3">
            <h2 className="flex items-center gap-1.5 text-xs font-semibold text-ink-200">
              <Clock className="h-3.5 w-3.5 text-brand-400" /> Active sessions
            </h2>
            <p className="text-[10px] leading-relaxed text-ink-500">
              Devices currently signed in to your account. Signing out other sessions keeps this
              device signed in.
            </p>
            {sessionsError && (
              <p role="alert" className="text-[10px] text-rose-300">
                {sessionsError}
              </p>
            )}
            {sessions.length === 0 ? (
              <p className="text-[10px] text-ink-500">No active session details available.</p>
            ) : (
              <ul className="space-y-1.5">
                {sessions.map((item) => (
                  <li
                    key={item.id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-ink-800 bg-ink-900/30 px-2.5 py-2 text-[10px]"
                  >
                    <div className="min-w-0">
                      <div className="break-words text-ink-300">
                        {item.current ? 'This device (current session)' : 'Signed-in session'}
                      </div>
                      <div className="break-words text-[9px] text-ink-500">
                        {item.created_at ? formatDateTime(item.created_at) : 'Session active'}
                      </div>
                    </div>
                    {item.current ? (
                      <span className="rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-[9px] text-emerald-300">
                        Current
                      </span>
                    ) : (
                      <button
                        type="button"
                        onClick={() => void revokeSession(item.id)}
                        disabled={sessionsBusy}
                        className="sp-btn-secondary px-2.5 py-1 text-[9px]"
                      >
                        Sign out this session
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            )}
            <button
              type="button"
              onClick={() => void revokeOtherSessions()}
              disabled={sessionsBusy || otherSessionCount === 0}
              className="sp-btn-secondary px-3 py-1.5 text-[10px]"
            >
              <LogOut className="h-3 w-3" /> Sign out other sessions
            </button>
            {sessionsNotice && <p className="text-[10px] text-emerald-300">{sessionsNotice}</p>}
          </div>

          <div className="min-w-0 space-y-2 rounded-xl border border-ink-800 bg-ink-950/40 p-3">
            <h2 className="flex items-center gap-1.5 text-xs font-semibold text-ink-200">
              <Activity className="h-3.5 w-3.5 text-brand-400" /> Account activity
            </h2>
            <p className="text-[10px] leading-relaxed text-ink-500">
              Recent safe account events. Tokens, passwords and private company data are never
              included.
            </p>
            {activityError && (
              <p role="alert" className="text-[10px] text-rose-300">
                {activityError}
              </p>
            )}
            {activity.length === 0 ? (
              <p className="text-[10px] text-ink-500">No account activity available.</p>
            ) : (
              <ul className="max-h-56 space-y-1.5 overflow-y-auto pr-1">
                {activity.map((event) => (
                  <li
                    key={event.id}
                    className="min-w-0 rounded-lg border border-ink-800 bg-ink-900/30 px-2.5 py-2 text-[10px]"
                  >
                    <div className="break-words text-ink-300">{event.label}</div>
                    {event.detail && (
                      <div className="break-words text-[9px] text-ink-500">{event.detail}</div>
                    )}
                    <div className="break-words text-[9px] text-ink-600">
                      {formatDateTime(event.created_at)}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>

        <form
          onSubmit={savePassword}
          className="mt-3 min-w-0 space-y-2 rounded-xl border border-ink-800 bg-ink-950/40 p-3"
        >
          <h2 className="text-xs font-semibold text-ink-200">Change password</h2>
          <p className="text-[10px] leading-relaxed text-ink-500">
            Enter your current password to confirm the change. Other signed-in devices will be
            signed out.
          </p>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
            <div className="min-w-0">
              <label
                className="block text-[10px] text-ink-400"
                htmlFor="customer-current-password"
              >
                Current password
              </label>
              <input
                id="customer-current-password"
                type="password"
                autoComplete="current-password"
                value={currentPassword}
                onChange={(event) => setCurrentPassword(event.target.value)}
                className="mt-1 w-full rounded-xl border border-ink-700 bg-ink-950/70 px-3 py-2 text-[11px] text-ink-100 outline-none focus:border-brand-400/60"
              />
            </div>
            <div className="min-w-0">
              <label className="block text-[10px] text-ink-400" htmlFor="customer-new-password">
                New password
              </label>
              <input
                id="customer-new-password"
                type="password"
                autoComplete="new-password"
                minLength={8}
                maxLength={1024}
                value={newPassword}
                onChange={(event) => setNewPassword(event.target.value)}
                className="mt-1 w-full rounded-xl border border-ink-700 bg-ink-950/70 px-3 py-2 text-[11px] text-ink-100 outline-none focus:border-brand-400/60"
              />
            </div>
            <div className="min-w-0">
              <label
                className="block text-[10px] text-ink-400"
                htmlFor="customer-confirm-new-password"
              >
                Confirm new password
              </label>
              <input
                id="customer-confirm-new-password"
                type="password"
                autoComplete="new-password"
                minLength={8}
                maxLength={1024}
                value={confirmPassword}
                onChange={(event) => setConfirmPassword(event.target.value)}
                className="mt-1 w-full rounded-xl border border-ink-700 bg-ink-950/70 px-3 py-2 text-[11px] text-ink-100 outline-none focus:border-brand-400/60"
              />
            </div>
          </div>
          {passwordError && (
            <p role="alert" className="text-[10px] text-rose-300">
              {passwordError}
            </p>
          )}
          {passwordNotice && <p className="text-[10px] text-emerald-300">{passwordNotice}</p>}
          <button
            type="submit"
            disabled={passwordBusy || !currentPassword || !newPassword || !confirmPassword}
            className="sp-btn-primary px-3 py-1.5 text-[10px]"
          >
            {passwordBusy ? (
              <Loader2 className="h-3 w-3 animate-spin" />
            ) : (
              <ShieldCheck className="h-3 w-3" />
            )}
            Update password
          </button>
        </form>
      </div>
    </section>
  );
}
