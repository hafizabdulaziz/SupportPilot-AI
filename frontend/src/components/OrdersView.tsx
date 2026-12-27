import React, { useEffect, useState } from 'react';
import {
  CheckCircle2,
  ClipboardList,
  FileText,
  Loader2,
  RefreshCw,
  ShieldCheck,
  XCircle,
} from 'lucide-react';
import type { AuthorizedRequest } from '../services/n8nService';
import {
  ORDER_STATUSES,
  ORDER_STATUS_LABELS,
  PAYMENT_STATUS_LABELS,
  nextStaffStatuses,
  OrderServiceError,
  getStaffOrder,
  listStaffOrders,
  sendStaffQuotation,
  updateStaffOrderNotes,
  updateStaffOrderStatus,
  type StaffOrder,
  type StaffOrderStatus,
} from '../services/orderService';
import {
  Badge,
  EmptyState,
  ErrorBanner,
  PageHeader,
  SectionCard,
  Spinner,
} from './ui/primitives';
import { eventLabel } from '../customer/ui';

interface OrdersViewProps {
  request: AuthorizedRequest;
  canManage: boolean;
}

function errorText(error: unknown, fallback: string): string {
  if (error instanceof OrderServiceError) return error.message;
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

function money(cents: number, currency: string): string {
  const amount = (cents / 100).toLocaleString(undefined, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  return currency === 'USD' ? `$${amount}` : `${currency} ${amount}`;
}

function formatDate(value?: string | null): string {
  if (!value) return '';
  const date = new Date(value.endsWith('Z') || value.includes('+') ? value : `${value}Z`);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function humanize(value: string): string {
  const text = value.replace(/[_-]+/g, ' ').trim();
  return text ? text.charAt(0).toUpperCase() + text.slice(1) : value;
}

function statusTone(status: StaffOrderStatus): 'neutral' | 'success' | 'warning' | 'danger' | 'brand' {
  if (status === 'completed') return 'success';
  if (status === 'cancelled') return 'danger';
  if (status === 'in_progress') return 'brand';
  if (status === 'pending_payment' || status === 'quotation_requested' || status === 'quotation_sent') {
    return 'warning';
  }
  return 'neutral';
}

function actionLabel(status: StaffOrderStatus): string {
  switch (status) {
    case 'in_progress':
      return 'Move to in progress';
    case 'completed':
      return 'Mark completed';
    case 'cancelled':
      return 'Cancel order';
    default:
      return ORDER_STATUS_LABELS[status];
  }
}

function formatRequirement(value: unknown): string {
  if (Array.isArray(value)) return value.map((item) => String(item)).join(', ');
  if (typeof value === 'boolean') return value ? 'Yes' : 'No';
  return value === null || value === undefined ? '' : String(value);
}

export const OrdersView: React.FC<OrdersViewProps> = ({ request, canManage }) => {
  const [orders, setOrders] = useState<StaffOrder[]>([]);
  const [listLoading, setListLoading] = useState(true);
  const [listError, setListError] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState<StaffOrderStatus | ''>('');
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [detail, setDetail] = useState<StaffOrder | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [statusNote, setStatusNote] = useState('');

  const loadList = async (filter: StaffOrderStatus | '' = statusFilter) => {
    setListLoading(true);
    setListError(null);
    try {
      const loaded = await listStaffOrders(request, filter);
      setOrders(loaded);
    } catch (error: unknown) {
      setListError(errorText(error, 'Could not load orders.'));
    } finally {
      setListLoading(false);
    }
  };

  const loadDetail = async (orderId: number) => {
    setDetailLoading(true);
    setDetailError(null);
    try {
      setDetail(await getStaffOrder(request, orderId));
    } catch (error: unknown) {
      setDetailError(errorText(error, 'Could not load this order.'));
    } finally {
      setDetailLoading(false);
    }
  };

  useEffect(() => {
    void loadList(statusFilter);
    // Reload only when the filter changes; the view is remounted per company.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [statusFilter]);

  useEffect(() => {
    setActionError(null);
    setStatusNote('');
    if (selectedId !== null) void loadDetail(selectedId);
    else setDetail(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedId]);

  const applyUpdated = (updated: StaffOrder) => {
    setDetail(updated);
    setOrders((current) =>
      current.map((order) => (order.id === updated.id ? updated : order)),
    );
  };

  const handleStatus = async (target: StaffOrderStatus) => {
    if (!detail || busy) return;
    setBusy(`status:${target}`);
    setActionError(null);
    try {
      const updated = await updateStaffOrderStatus(
        request,
        detail.id,
        target,
        statusNote.trim() || undefined,
      );
      applyUpdated(updated);
      setStatusNote('');
    } catch (error: unknown) {
      setActionError(errorText(error, 'Could not update the order status.'));
    } finally {
      setBusy(null);
    }
  };

  const nextStatuses = detail && canManage ? nextStaffStatuses(detail.status) : [];
  const canQuote =
    detail && canManage && ['quotation_requested', 'quotation_sent'].includes(detail.status);

  return (
    <div className="mx-auto w-full max-w-[1500px] space-y-4 p-4 sm:p-5 lg:p-6">
      <PageHeader
        eyebrow="Operations"
        title="Customer orders & quotations"
        description="Review customer order requests, send manual quotations and move orders through fulfilment. Payment is manual/offline; there is no payment gateway."
        actions={
          <button
            type="button"
            onClick={() => {
              void loadList();
              if (selectedId !== null) void loadDetail(selectedId);
            }}
            className="sp-btn-secondary px-3 py-1.5 text-[11px]"
          >
            <RefreshCw className="h-3.5 w-3.5" /> Refresh
          </button>
        }
      />

      <div className="flex flex-wrap items-center gap-2">
        <label className="text-[11px] text-ink-400" htmlFor="order-status-filter">
          Status
        </label>
        <select
          id="order-status-filter"
          value={statusFilter}
          onChange={(event) => setStatusFilter(event.target.value as StaffOrderStatus | '')}
          className="rounded-lg border border-ink-700 bg-ink-950/70 px-2.5 py-1.5 text-[11px] text-ink-100 outline-none focus:border-brand-400/60"
        >
          <option value="">All statuses</option>
          {ORDER_STATUSES.map((status) => (
            <option key={status} value={status}>
              {ORDER_STATUS_LABELS[status]}
            </option>
          ))}
        </select>
      </div>

      {listError && <ErrorBanner message={listError} onRetry={() => void loadList()} />}

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,420px)_minmax(0,1fr)]">
        <SectionCard
          title={
            <>
              <ClipboardList className="h-4 w-4 text-brand-400" /> Orders
            </>
          }
          description={`${orders.length} order${orders.length === 1 ? '' : 's'} in this company`}
          bodyClassName="space-y-2"
        >
          {listLoading && <Spinner label="Loading orders…" />}
          {!listLoading && orders.length === 0 && (
            <EmptyState
              title="No orders yet"
              description="Customer portal drafts and quotation requests appear here once customers confirm them."
            />
          )}
          {!listLoading &&
            orders.map((order) => (
              <button
                key={order.id}
                type="button"
                onClick={() => setSelectedId(order.id)}
                className={`w-full rounded-xl border p-3 text-left transition-colors ${
                  selectedId === order.id
                    ? 'border-brand-500/50 bg-brand-500/10'
                    : 'border-ink-800 bg-ink-950/40 hover:border-ink-700'
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-mono text-[11px] text-brand-200">{order.order_ref}</span>
                  <Badge tone={statusTone(order.status)}>
                    {ORDER_STATUS_LABELS[order.status]}
                  </Badge>
                </div>
                <div className="mt-1 text-[11px] font-medium text-ink-100">
                  {order.items[0]
                    ? order.items[0].package_name
                      ? `${order.items[0].package_name} (${order.items[0].service_name})`
                      : order.items[0].service_name
                    : 'Order request'}
                </div>
                <div className="mt-0.5 flex flex-wrap items-center justify-between gap-2 text-[10px] text-ink-500">
                  <span>{formatDate(order.created_at)}</span>
                  <span className="font-mono text-ink-300">
                    {order.quotation_amount_cents !== null &&
                    order.quotation_amount_cents !== undefined
                      ? money(order.quotation_amount_cents, order.currency)
                      : order.items.some((item) => item.is_quote_based)
                        ? 'Quote-based'
                        : money(order.total_cents, order.currency)}
                  </span>
                </div>
              </button>
            ))}
        </SectionCard>

        <div className="space-y-3">
          {selectedId === null && (
            <EmptyState
              icon={FileText}
              title="Select an order"
              description="Choose an order from the list to view requirements, send a quotation or update its status."
            />
          )}
          {selectedId !== null && detailLoading && <Spinner label="Loading order details…" />}
          {selectedId !== null && detailError && (
            <ErrorBanner
              message={detailError}
              onRetry={() => selectedId !== null && void loadDetail(selectedId)}
            />
          )}
          {detail && !detailLoading && (
            <>
              <SectionCard
                title={
                  <span className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-brand-200">{detail.order_ref}</span>
                    <Badge tone={statusTone(detail.status)}>
                      {ORDER_STATUS_LABELS[detail.status]}
                    </Badge>
                  </span>
                }
                description={`${detail.company_name} · ${
                  detail.customer_name || 'Customer'
                }${detail.customer_email ? ` <${detail.customer_email}>` : ''} · created ${formatDate(
                  detail.created_at,
                )}`}
                actions={
                  <span className="text-[10px] text-ink-400">
                    {PAYMENT_STATUS_LABELS[detail.payment_status] ?? humanize(detail.payment_status)}
                  </span>
                }
              >
                <div className="space-y-3">
                  <p className="flex items-start gap-1.5 rounded-xl border border-amber-500/20 bg-amber-500/5 px-3 py-2 text-[10px] leading-relaxed text-amber-100/80">
                    <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-300" />
                    <span>
                      Payment is manual/offline. Staff status changes never mark a payment as
                      received or capture funds.
                    </span>
                  </p>

                  {!canManage && (
                    <p className="text-[10px] text-ink-500">
                      Your role can view orders and history but cannot update status, quotations or
                      internal notes.
                    </p>
                  )}

                  <div className="space-y-2">
                    {detail.items.map((item) => (
                      <div
                        key={item.id}
                        className="rounded-xl border border-ink-800 bg-ink-950/40 p-3"
                      >
                        <div className="flex flex-wrap items-start justify-between gap-2">
                          <div>
                            <div className="text-[12px] font-medium text-ink-100">
                              {item.package_name ?? item.service_name}
                            </div>
                            <div className="text-[10px] text-ink-500">
                              {item.package_name ? `${item.service_name} · ` : ''}
                              {item.duration || 'No duration supplied'}
                            </div>
                          </div>
                          <div className="text-right">
                            <div className="font-mono text-[11px] text-brand-200">
                              {item.is_quote_based
                                ? 'Quote-based'
                                : money(item.line_total_cents, item.currency)}
                            </div>
                            <div className="text-[9px] text-ink-500">Qty {item.quantity}</div>
                          </div>
                        </div>
                        {item.features.length > 0 && (
                          <div className="mt-2 flex flex-wrap gap-1">
                            {item.features.slice(0, 8).map((feature) => (
                              <span
                                key={feature}
                                className="rounded-full border border-ink-800 bg-ink-900 px-2 py-0.5 text-[9px] text-ink-400"
                              >
                                {feature}
                              </span>
                            ))}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>

                  {nextStatuses.length > 0 && (
                    <div className="rounded-xl border border-ink-800 bg-ink-950/40 p-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <label
                          htmlFor="order-status-note"
                          className="text-[10px] uppercase tracking-wider text-ink-500"
                        >
                          Update status{' '}
                          {canQuote && detail.status === 'quotation_requested'
                            ? '(send a quotation first)'
                            : ''}
                        </label>
                        <span className="rounded border border-ink-800 bg-ink-900/60 px-1.5 py-0.5 text-[8px] uppercase tracking-wider text-ink-500">
                          Timeline note: optional
                        </span>
                      </div>
                      <input
                        id="order-status-note"
                        value={statusNote}
                        onChange={(event) => setStatusNote(event.target.value)}
                        maxLength={2000}
                        placeholder="e.g. Manual payment arranged offline; work starting Monday"
                        className="mt-2 w-full rounded-lg border border-ink-700 bg-ink-950/70 px-2.5 py-1.5 text-[10px] text-ink-100 placeholder-ink-500 outline-none focus:border-brand-400/60"
                      />
                      <p className="mt-1 text-[9px] leading-relaxed text-ink-500">
                        Optional note added to the customer's status history. Leave blank to use
                        the standard update message for this status.
                      </p>
                      <div className="mt-2 flex flex-wrap gap-2">
                        {nextStatuses.map((target) => (
                          <button
                            key={target}
                            type="button"
                            disabled={busy !== null}
                            onClick={() => void handleStatus(target)}
                            className={
                              target === 'cancelled'
                                ? 'sp-btn-secondary px-2.5 py-1.5 text-[10px]'
                                : 'sp-btn-primary px-2.5 py-1.5 text-[10px]'
                            }
                          >
                            {busy === `status:${target}` ? (
                              <Loader2 className="h-3 w-3 animate-spin" />
                            ) : target === 'cancelled' ? (
                              <XCircle className="h-3 w-3" />
                            ) : (
                              <CheckCircle2 className="h-3 w-3" />
                            )}
                            {actionLabel(target)}
                          </button>
                        ))}
                      </div>
                    </div>
                  )}

                  {actionError && <ErrorBanner message={actionError} />}
                </div>
              </SectionCard>

              {canQuote && (
                <QuotationEditor
                  key={`quote-${detail.id}-${detail.quotation_amount_cents ?? 'none'}-${detail.status}`}
                  request={request}
                  order={detail}
                  onUpdated={(updated) => {
                    applyUpdated(updated);
                    setActionError(null);
                  }}
                  onError={(message) => setActionError(message)}
                />
              )}

              <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
                <SectionCard title="Requirements & customer notes">
                  {Object.keys(detail.requirements ?? {}).length === 0 ? (
                    <p className="text-[11px] text-ink-500">No requirement answers were provided.</p>
                  ) : (
                    <dl className="space-y-2">
                      {Object.entries(detail.requirements).map(([key, value]) => (
                        <div
                          key={key}
                          className="rounded-lg border border-ink-800 bg-ink-950/40 px-3 py-2"
                        >
                          <dt className="text-[9px] uppercase tracking-wider text-ink-500">
                            {humanize(key)}
                          </dt>
                          <dd className="mt-0.5 whitespace-pre-wrap text-[10px] text-ink-300">
                            {formatRequirement(value) || '—'}
                          </dd>
                        </div>
                      ))}
                    </dl>
                  )}
                  {detail.customer_notes && (
                    <div className="mt-3">
                      <div className="text-[9px] uppercase tracking-wider text-ink-500">
                        Customer notes
                      </div>
                      <p className="mt-1 whitespace-pre-wrap rounded-lg border border-ink-800 bg-ink-950/40 p-2 text-[10px] text-ink-300">
                        {detail.customer_notes}
                      </p>
                    </div>
                  )}
                  {detail.quotation_ref && (
                    <div className="mt-3 rounded-lg border border-amber-500/20 bg-amber-500/5 p-2.5 text-[10px] text-amber-100/80">
                      <div className="font-mono">{detail.quotation_ref}</div>
                      {detail.quotation_amount_cents !== null &&
                        detail.quotation_amount_cents !== undefined && (
                          <div className="mt-0.5 font-mono text-brand-200">
                            {money(detail.quotation_amount_cents, detail.currency)}
                          </div>
                        )}
                      {detail.quotation_notes && (
                        <p className="mt-1 whitespace-pre-wrap">{detail.quotation_notes}</p>
                      )}
                    </div>
                  )}
                </SectionCard>

                <SectionCard title="Status history">
                  <ol className="space-y-2">
                    {detail.events.map((event) => (
                      <li
                        key={event.id}
                        className="rounded-lg border border-ink-800 bg-ink-950/40 p-2.5"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2 text-[10px]">
                          <span className="font-medium text-ink-200">
                            {eventLabel(event.event_type)}
                            {event.to_status
                              ? ` → ${ORDER_STATUS_LABELS[event.to_status as StaffOrderStatus] ?? humanize(event.to_status)}`
                              : ''}
                          </span>
                          <span className="text-[9px] text-ink-500">
                            {formatDate(event.created_at)}
                          </span>
                        </div>
                        <div className="mt-0.5 text-[9px] uppercase tracking-wider text-ink-500">
                          by {event.actor_type}
                        </div>
                        {event.note && (
                          <p className="mt-1 text-[10px] leading-relaxed text-ink-400">
                            {event.note}
                          </p>
                        )}
                      </li>
                    ))}
                  </ol>
                </SectionCard>
              </div>

              {canManage && (
                <NotesEditor
                  key={`notes-${detail.id}-${detail.updated_at ?? ''}`}
                  request={request}
                  order={detail}
                  onUpdated={(updated) => {
                    applyUpdated(updated);
                    setActionError(null);
                  }}
                  onError={(message) => setActionError(message)}
                />
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
};

function QuotationEditor({
  request,
  order,
  onUpdated,
  onError,
}: {
  request: AuthorizedRequest;
  order: StaffOrder;
  onUpdated: (order: StaffOrder) => void;
  onError: (message: string) => void;
}) {
  const [amount, setAmount] = useState(
    order.quotation_amount_cents !== null && order.quotation_amount_cents !== undefined
      ? (order.quotation_amount_cents / 100).toFixed(2)
      : '',
  );
  const [notes, setNotes] = useState(order.quotation_notes ?? '');
  const [send, setSend] = useState(order.status === 'quotation_requested');
  const [busy, setBusy] = useState(false);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (busy) return;
    const parsed = Number(amount);
    if (!Number.isFinite(parsed) || parsed < 0) {
      onError('Enter a valid quotation amount.');
      return;
    }
    const cents = Math.round(parsed * 100);
    setBusy(true);
    try {
      const updated = await sendStaffQuotation(
        request,
        order.id,
        cents,
        notes || undefined,
        send,
      );
      onUpdated(updated);
    } catch (error: unknown) {
      onError(errorText(error, 'Could not save the quotation.'));
    } finally {
      setBusy(false);
    }
  };

  return (
    <SectionCard
      title={
        order.status === 'quotation_sent'
          ? 'Revise manual quotation'
          : 'Prepare manual quotation'
      }
      description="The price is sent to the customer for explicit acceptance. No payment is taken online."
    >
      <form onSubmit={submit} className="space-y-3">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-[180px_1fr]">
          <label className="block">
            <span className="text-[10px] font-medium text-ink-300">
              Amount ({order.currency})
            </span>
            <input
              type="number"
              min="0"
              step="0.01"
              value={amount}
              onChange={(event) => setAmount(event.target.value)}
              required
              className="mt-1 w-full rounded-lg border border-ink-700 bg-ink-950/70 px-2.5 py-1.5 text-[11px] text-ink-100 outline-none focus:border-brand-400/60"
            />
          </label>
          <label className="block">
            <span className="text-[10px] font-medium text-ink-300">Quotation notes</span>
            <textarea
              value={notes}
              onChange={(event) => setNotes(event.target.value)}
              rows={2}
              placeholder="Scope, assumptions, validity and manual payment instructions…"
              className="mt-1 w-full resize-y rounded-lg border border-ink-700 bg-ink-950/70 px-2.5 py-1.5 text-[11px] text-ink-100 placeholder-ink-500 outline-none focus:border-brand-400/60"
            />
          </label>
        </div>
        <label className="inline-flex min-h-9 items-center gap-2 text-[10px] text-ink-300">
          <input
            type="checkbox"
            checked={send}
            onChange={(event) => setSend(event.target.checked)}
          />
          Send to customer now (moves the order to Quotation sent)
        </label>
        <div className="flex justify-end">
          <button
            type="submit"
            disabled={busy}
            className="sp-btn-primary px-3 py-1.5 text-[10px]"
          >
            {busy ? (
              <Loader2 className="h-3 w-3 animate-spin" />
            ) : (
              <FileText className="h-3 w-3" />
            )}
            {send ? 'Send quotation' : 'Save draft quotation'}
          </button>
        </div>
      </form>
    </SectionCard>
  );
}

function NotesEditor({
  request,
  order,
  onUpdated,
  onError,
}: {
  request: AuthorizedRequest;
  order: StaffOrder;
  onUpdated: (order: StaffOrder) => void;
  onError: (message: string) => void;
}) {
  const [notes, setNotes] = useState(order.internal_notes ?? '');
  const [busy, setBusy] = useState(false);
  const trimmed = notes.trim();
  const unchanged = trimmed === (order.internal_notes ?? '').trim();
  const canSave = Boolean(trimmed) && !unchanged && !busy;

  const save = async () => {
    if (!canSave) return;
    setBusy(true);
    try {
      onUpdated(await updateStaffOrderNotes(request, order.id, trimmed));
    } catch (error: unknown) {
      onError(errorText(error, 'Could not save internal notes.'));
    } finally {
      setBusy(false);
    }
  };

  return (
    <SectionCard
      title="Internal notes"
      description="Optional. Visible to staff only; never shown to customers."
    >
      <label htmlFor="internal-notes" className="block">
        <span className="flex flex-wrap items-center gap-1.5 text-[10px] font-medium text-ink-300">
          Internal notes
          <span className="rounded border border-ink-800 bg-ink-900/60 px-1.5 py-0.5 text-[8px] uppercase tracking-wider text-ink-500">
            Optional
          </span>
        </span>
        <textarea
          id="internal-notes"
          value={notes}
          onChange={(event) => setNotes(event.target.value)}
          rows={3}
          maxLength={4000}
          placeholder="e.g. Call customer before starting; manual payment arranged offline"
          className="mt-1 w-full resize-y rounded-lg border border-ink-700 bg-ink-950/70 px-2.5 py-1.5 text-[11px] text-ink-100 placeholder-ink-500 outline-none focus:border-brand-400/60"
        />
      </label>
      <div className="mt-2 flex flex-wrap items-center justify-end gap-2">
        {!trimmed && (
          <span className="text-[9px] text-ink-500">Add a note to enable saving.</span>
        )}
        <button
          type="button"
          disabled={!canSave}
          onClick={() => void save()}
          className="sp-btn-secondary px-3 py-1.5 text-[10px]"
        >
          {busy && <Loader2 className="h-3 w-3 animate-spin" />}
          Save notes
        </button>
      </div>
    </SectionCard>
  );
}
