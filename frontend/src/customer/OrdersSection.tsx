import React, { useState } from 'react';
import {
  ArrowLeft,
  CheckCircle2,
  ClipboardList,
  FileText,
  Loader2,
  RefreshCw,
  ShieldCheck,
  XCircle,
} from 'lucide-react';
import type { CustomerAuthSession } from './session.ts';
import type {
  CustomerOrder,
  CustomerOrderSummary,
} from './types.ts';
import {
  ErrorPanel,
  LoadingPanel,
  errorText,
  eventLabel,
  formatDateTime,
  money,
  panelClass,
  paymentLabel,
  statusClass,
  statusLabel,
  useAsyncData,
} from './ui.tsx';

function humanizeKey(key: string): string {
  const text = key.replace(/[_-]+/g, ' ').trim();
  return text ? text.charAt(0).toUpperCase() + text.slice(1) : key;
}

function formatRequirementValue(value: unknown): string {
  if (Array.isArray(value)) return value.map((item) => String(item)).join(', ');
  if (typeof value === 'boolean') return value ? 'Yes' : 'No';
  if (value === null || value === undefined) return '';
  return String(value);
}

function orderHeadline(order: CustomerOrderSummary): string {
  return order.item_summary || 'Order request';
}

function orderAmount(order: CustomerOrderSummary): string {
  if (order.quotation_amount_cents !== null && order.quotation_amount_cents !== undefined) {
    return money(order.quotation_amount_cents, order.currency);
  }
  if (order.total_cents <= 0) return 'Quote-based — awaiting quotation';
  return money(order.total_cents, order.currency);
}

export type OrdersPreset = 'all' | 'orders' | 'quotes' | 'payments';

const PRESET_COPY: Record<
  OrdersPreset,
  { title: string; subtitle: string; empty: string }
> = {
  all: {
    title: 'Your orders and quotation requests',
    subtitle:
      'Drafts are not submitted until you confirm them. Payment is arranged manually/offline with the company; no online payment is taken here.',
    empty:
      'You have no orders or quotation requests yet. Open a company, choose a package, or ask the company assistant to prepare a draft.',
  },
  orders: {
    title: 'Your orders',
    subtitle:
      'Track drafts and submitted orders here. Orders are only submitted after your explicit confirmation; payment is manual/offline.',
    empty:
      'You have no orders yet. Open a company, choose a package, or ask the company assistant to prepare a draft.',
  },
  quotes: {
    title: 'Quotations',
    subtitle:
      'Quotation requests and manual quotations from companies. Accepting a quotation never takes an online payment.',
    empty:
      'You have no quotation requests or quotations yet. Choose a quote-based service or ask a company assistant for a quotation.',
  },
  payments: {
    title: 'Manual payments',
    subtitle:
      'Payment status comes only from backend order records. No online payment gateway is connected; payment is arranged manually/offline with the company.',
    empty: 'No payment records exist for your orders yet.',
  },
};

function matchesPreset(order: CustomerOrderSummary, preset: OrdersPreset): boolean {
  if (preset === 'quotes') {
    return (
      ['quotation_requested', 'quotation_sent'].includes(order.status) ||
      (order.quotation_amount_cents !== null && order.quotation_amount_cents !== undefined)
    );
  }
  if (preset === 'payments') {
    return (
      ['pending_payment', 'in_progress', 'completed'].includes(order.status) ||
      order.payment_status !== 'not_applicable'
    );
  }
  return true;
}

export function OrdersSection({
  session,
  preset = 'all',
}: {
  session: CustomerAuthSession;
  preset?: OrdersPreset;
}) {
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const list = useAsyncData(
    () => session.request<CustomerOrderSummary[]>('/api/customer/orders'),
    'customer-orders',
  );
  const copy = PRESET_COPY[preset];
  const orders = (list.data ?? []).filter((order) => matchesPreset(order, preset));

  if (selectedId !== null) {
    return (
      <OrderDetailView
        session={session}
        orderId={selectedId}
        onBack={() => {
          setSelectedId(null);
          list.reload();
        }}
      />
    );
  }

  return (
    <section className="space-y-3">
      <div className={`${panelClass} flex flex-wrap items-center justify-between gap-2 p-4`}>
        <div>
          <h2 className="flex items-center gap-1.5 text-sm font-semibold text-ink-100">
            <ClipboardList className="h-4 w-4 text-brand-400" /> {copy.title}
          </h2>
          <p className="mt-1 text-[10px] leading-relaxed text-ink-500">{copy.subtitle}</p>
        </div>
        <button
          type="button"
          onClick={list.reload}
          className="sp-btn-secondary px-2.5 py-1.5 text-[10px]"
        >
          <RefreshCw className="h-3 w-3" /> Refresh
        </button>
      </div>

      {list.status === 'loading' && <LoadingPanel label="Loading your orders…" />}
      {list.status === 'error' && (
        <ErrorPanel message={list.error ?? 'Could not load your orders.'} onRetry={list.reload} />
      )}
      {list.status === 'success' && orders.length === 0 && (
        <div className={`${panelClass} p-6 text-center text-[11px] text-ink-400`}>
          {copy.empty}
        </div>
      )}
      {list.status === 'success' && orders.length > 0 && (
        <div className="space-y-2">
          {orders.map((order) => (
            <article key={order.id} className={`${panelClass} p-4`}>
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
                  <p className="mt-1 text-sm font-medium text-ink-100">{orderHeadline(order)}</p>
                  <p className="text-[10px] text-ink-500">
                    {order.company_name}
                    {order.created_at ? ` · created ${formatDateTime(order.created_at)}` : ''}
                  </p>
                </div>
                <div className="min-w-0 text-right">
                  <div className="break-words font-mono text-[12px] text-brand-200">
                    {orderAmount(order)}
                  </div>
                  <div className="text-[9px] text-ink-500">{paymentLabel(order.payment_status)}</div>
                </div>
              </div>
              <div className="mt-3 flex justify-end">
                <button
                  type="button"
                  onClick={() => setSelectedId(order.id)}
                  className="sp-btn-secondary px-2.5 py-1.5 text-[10px]"
                >
                  <FileText className="h-3 w-3" /> View order
                </button>
              </div>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}

function OrderDetailView({
  session,
  orderId,
  onBack,
}: {
  session: CustomerAuthSession;
  orderId: number;
  onBack: () => void;
}) {
  const detail = useAsyncData(
    () => session.request<CustomerOrder>(`/api/customer/orders/${orderId}`),
    `customer-order-${orderId}`,
  );
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const runAction = async (action: 'confirm' | 'cancel' | 'accept') => {
    if (!detail.data || busyAction) return;
    setBusyAction(action);
    setActionError(null);
    try {
      if (action === 'confirm') {
        await session.request<CustomerOrder>(`/api/customer/orders/${orderId}/confirm`, {
          method: 'POST',
        });
      } else if (action === 'accept') {
        await session.request<CustomerOrder>(`/api/customer/orders/${orderId}/accept-quotation`, {
          method: 'POST',
        });
      } else {
        await session.request<CustomerOrder>(`/api/customer/orders/${orderId}/cancel`, {
          method: 'POST',
          body: JSON.stringify({ reason: 'Cancelled by customer in the portal.' }),
        });
      }
      detail.reload();
    } catch (error: unknown) {
      setActionError(errorText(error, 'The order action failed. Please try again.'));
    } finally {
      setBusyAction(null);
    }
  };

  if (detail.status === 'loading') return <LoadingPanel label="Loading order details…" />;
  if (detail.status === 'error' || !detail.data) {
    return (
      <div className="space-y-3">
        <button
          type="button"
          onClick={onBack}
          className="inline-flex items-center gap-1 text-[11px] text-ink-400 hover:text-ink-100"
        >
          <ArrowLeft className="h-3.5 w-3.5" /> All orders
        </button>
        <ErrorPanel message={detail.error ?? 'Could not load this order.'} onRetry={detail.reload} />
      </div>
    );
  }

  const order = detail.data;
  const requirementEntries = Object.entries(order.requirements ?? {});
  const showConfirm = order.status === 'draft';
  const showAccept = order.status === 'quotation_sent';
  const canCancel = [
    'draft',
    'quotation_requested',
    'quotation_sent',
    'pending_payment',
  ].includes(order.status);

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <button
          type="button"
          onClick={onBack}
          className="inline-flex items-center gap-1 text-[11px] text-ink-400 hover:text-ink-100"
        >
          <ArrowLeft className="h-3.5 w-3.5" /> All orders
        </button>
        <button
          type="button"
          onClick={detail.reload}
          className="sp-btn-secondary px-2.5 py-1.5 text-[10px]"
        >
          <RefreshCw className="h-3 w-3" /> Refresh
        </button>
      </div>

      <div className={`${panelClass} p-5`}>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="font-mono text-sm text-brand-200">{order.order_ref}</h2>
              <span
                className={`rounded-full border px-2 py-0.5 text-[9px] ${statusClass(order.status)}`}
              >
                {statusLabel(order.status)}
              </span>
            </div>
            <p className="mt-1 text-[11px] text-ink-400">
              {order.company_name}
              {order.created_at ? ` · created ${formatDateTime(order.created_at)}` : ''}
            </p>
          </div>
          <div className="text-right">
            {order.quotation_amount_cents !== null && order.quotation_amount_cents !== undefined ? (
              <>
                <div className="text-[9px] uppercase tracking-wider text-ink-500">
                  Manual quotation
                </div>
                <div className="font-mono text-lg text-brand-200">
                  {money(order.quotation_amount_cents, order.currency)}
                </div>
              </>
            ) : order.items.some((item) => item.is_quote_based) ? (
              <div className="text-[11px] text-ink-300">Quote-based — awaiting quotation</div>
            ) : (
              <div className="font-mono text-lg text-brand-200">
                {money(order.total_cents, order.currency)}
              </div>
            )}
            <div className="mt-0.5 text-[9px] text-ink-500">
              {order.quotation_ref
                ? `Quotation ${order.quotation_ref}`
                : order.items.some((item) => item.is_quote_based) &&
                    (order.quotation_amount_cents === null ||
                      order.quotation_amount_cents === undefined)
                  ? 'Quote-based request'
                  : 'Order total'}
            </div>
          </div>
        </div>

        <p className="mt-3 flex items-start gap-1.5 rounded-xl border border-amber-500/20 bg-amber-500/5 px-3 py-2 text-[10px] leading-relaxed text-amber-100/80">
          <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-300" />
          <span>
            {paymentLabel(order.payment_status)}. This portal does not include a payment
            gateway; any payment is discussed and arranged manually with the company.
          </span>
        </p>

        {showConfirm && (
          <div className="mt-3 space-y-2 rounded-xl border border-brand-500/25 bg-brand-500/5 p-3">
            <p className="text-[10px] leading-relaxed text-ink-300">
              This is still a draft. Nothing has been submitted or charged. Confirm only when you
              want to submit it to {order.company_name}
              {order.items.some((item) => item.is_quote_based)
                ? ' as a quotation request.'
                : ' as an order request.'}
            </p>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                disabled={busyAction !== null}
                onClick={() => void runAction('confirm')}
                className="sp-btn-primary px-3 py-1.5 text-[10px]"
              >
                {busyAction === 'confirm' ? (
                  <Loader2 className="h-3 w-3 animate-spin" />
                ) : (
                  <CheckCircle2 className="h-3 w-3" />
                )}
                Confirm and submit
              </button>
              <button
                type="button"
                disabled={busyAction !== null}
                onClick={() => void runAction('cancel')}
                className="sp-btn-secondary px-3 py-1.5 text-[10px]"
              >
                <XCircle className="h-3 w-3" /> Discard draft
              </button>
            </div>
          </div>
        )}

        {showAccept && (
          <div className="mt-3 space-y-2 rounded-xl border border-amber-500/25 bg-amber-500/5 p-3">
            <p className="text-[10px] leading-relaxed text-ink-300">
              {order.company_name} sent a manual quotation of{' '}
              <span className="font-mono text-brand-200">
                {money(order.quotation_amount_cents ?? 0, order.currency)}
              </span>
              . Accepting moves the request to manual/offline payment; no online payment is taken.
            </p>
            {order.quotation_notes && (
              <p className="whitespace-pre-wrap rounded-lg border border-ink-800 bg-ink-950/50 p-2 text-[10px] text-ink-300">
                {order.quotation_notes}
              </p>
            )}
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                disabled={busyAction !== null}
                onClick={() => void runAction('accept')}
                className="sp-btn-primary px-3 py-1.5 text-[10px]"
              >
                {busyAction === 'accept' ? (
                  <Loader2 className="h-3 w-3 animate-spin" />
                ) : (
                  <CheckCircle2 className="h-3 w-3" />
                )}
                Accept quotation
              </button>
              {canCancel && (
                <button
                  type="button"
                  disabled={busyAction !== null}
                  onClick={() => void runAction('cancel')}
                  className="sp-btn-secondary px-3 py-1.5 text-[10px]"
                >
                  <XCircle className="h-3 w-3" /> Cancel order
                </button>
              )}
            </div>
          </div>
        )}

        {order.status === 'quotation_requested' && (
          <p className="mt-3 rounded-xl border border-ink-800 bg-ink-950/40 px-3 py-2 text-[10px] leading-relaxed text-ink-300">
            Your quotation request is submitted. The company will prepare a manual quotation. No
            price is fixed and no payment has been taken yet.
          </p>
        )}

        {order.status === 'pending_payment' && (
          <p className="mt-3 rounded-xl border border-ink-800 bg-ink-950/40 px-3 py-2 text-[10px] leading-relaxed text-ink-300">
            Your request is submitted. The company will contact you about manual/offline payment and
            next steps. No online payment has been taken or confirmed.
          </p>
        )}

        {canCancel && !showConfirm && !showAccept && order.status !== 'quotation_requested' && (
          <div className="mt-3">
            <button
              type="button"
              disabled={busyAction !== null}
              onClick={() => void runAction('cancel')}
              className="sp-btn-secondary px-3 py-1.5 text-[10px]"
            >
              {busyAction === 'cancel' ? (
                <Loader2 className="h-3 w-3 animate-spin" />
              ) : (
                <XCircle className="h-3 w-3" />
              )}
              Cancel order
            </button>
          </div>
        )}

        {actionError && (
          <p role="alert" className="mt-2 text-[10px] text-rose-300">
            {actionError}
          </p>
        )}
      </div>

      <section className={`${panelClass} p-4`}>
        <h3 className="text-xs font-semibold text-ink-200">Items</h3>
        <div className="mt-2 space-y-2">
          {order.items.map((item) => (
            <div key={item.id} className="rounded-xl border border-ink-800 bg-ink-950/40 p-3">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <div className="text-[11px] font-medium text-ink-100">
                    {item.package_name ? `${item.package_name}` : item.service_name}
                  </div>
                  <div className="text-[10px] text-ink-500">
                    {item.package_name ? `${item.service_name} · ` : ''}
                    {item.duration || 'Duration confirmed by the company'}
                  </div>
                </div>
                <div className="text-right">
                  <div className="font-mono text-[11px] text-brand-200">
                    {item.is_quote_based
                      ? 'Custom quotation'
                      : money(item.line_total_cents, item.currency)}
                  </div>
                  <div className="text-[9px] text-ink-500">Quantity {item.quantity}</div>
                </div>
              </div>
              {item.features.length > 0 && (
                <ul className="mt-2 list-disc space-y-0.5 pl-4 text-[10px] text-ink-400">
                  {item.features.map((feature) => (
                    <li key={feature}>{feature}</li>
                  ))}
                </ul>
              )}
            </div>
          ))}
        </div>
      </section>

      <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
        <section className={`${panelClass} p-4`}>
          <h3 className="text-xs font-semibold text-ink-200">Requirement details</h3>
          {requirementEntries.length === 0 ? (
            <p className="mt-2 text-[10px] text-ink-500">No requirement answers were provided.</p>
          ) : (
            <dl className="mt-2 space-y-2">
              {requirementEntries.map(([key, value]) => (
                <div key={key} className="rounded-lg border border-ink-800 bg-ink-950/40 px-3 py-2">
                  <dt className="text-[9px] uppercase tracking-wider text-ink-500">
                    {humanizeKey(key)}
                  </dt>
                  <dd className="mt-0.5 whitespace-pre-wrap text-[10px] text-ink-300">
                    {formatRequirementValue(value) || '—'}
                  </dd>
                </div>
              ))}
            </dl>
          )}
          {order.customer_notes && (
            <div className="mt-3">
              <h4 className="text-[10px] font-medium text-ink-300">Your notes</h4>
              <p className="mt-1 whitespace-pre-wrap rounded-lg border border-ink-800 bg-ink-950/40 p-2 text-[10px] text-ink-400">
                {order.customer_notes}
              </p>
            </div>
          )}
        </section>

        <section className={`${panelClass} p-4`}>
          <h3 className="text-xs font-semibold text-ink-200">Status history</h3>
          <ol className="mt-2 space-y-2">
            {order.events.map((event) => (
              <li key={event.id} className="rounded-lg border border-ink-800 bg-ink-950/40 p-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2 text-[10px]">
                  <span className="font-medium text-ink-200">
                    {eventLabel(event.event_type)}
                    {event.to_status ? ` → ${statusLabel(event.to_status)}` : ''}
                  </span>
                  <span className="text-[9px] text-ink-500">
                    {formatDateTime(event.created_at)}
                  </span>
                </div>
                <div className="mt-0.5 text-[9px] uppercase tracking-wider text-ink-500">
                  by {event.actor_type}
                </div>
                {event.note && (
                  <p className="mt-1 text-[10px] leading-relaxed text-ink-400">{event.note}</p>
                )}
              </li>
            ))}
          </ol>
        </section>
      </div>
    </div>
  );
}
