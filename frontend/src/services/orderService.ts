import type { AuthorizedRequest } from './n8nService.ts';

export type StaffOrderStatus =
  | 'draft'
  | 'quotation_requested'
  | 'quotation_sent'
  | 'pending_payment'
  | 'in_progress'
  | 'completed'
  | 'cancelled';

export interface StaffOrderItem {
  id: number;
  service_id?: number | null;
  package_id?: number | null;
  service_name: string;
  package_name?: string | null;
  quantity: number;
  unit_price_cents: number;
  line_total_cents: number;
  currency: string;
  duration?: string | null;
  features: string[];
  deliverables: string[];
  is_quote_based: boolean;
}

export interface StaffOrderEvent {
  id: number;
  actor_type: string;
  event_type: string;
  from_status?: string | null;
  to_status?: string | null;
  note?: string | null;
  created_at?: string | null;
}

export interface StaffOrder {
  id: number;
  order_ref: string;
  company_id: number;
  company_name: string;
  customer_email?: string;
  customer_name?: string;
  status: StaffOrderStatus;
  currency: string;
  subtotal_cents: number;
  total_cents: number;
  requirements: Record<string, string | number | boolean | string[]>;
  customer_notes?: string | null;
  internal_notes?: string | null;
  quotation_ref?: string | null;
  quotation_amount_cents?: number | null;
  quotation_notes?: string | null;
  quotation_sent_at?: string | null;
  payment_status: string;
  submitted_at?: string | null;
  confirmed_at?: string | null;
  cancelled_at?: string | null;
  completed_at?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
  items: StaffOrderItem[];
  events: StaffOrderEvent[];
}

export const ORDER_STATUSES: readonly StaffOrderStatus[] = [
  'draft',
  'quotation_requested',
  'quotation_sent',
  'pending_payment',
  'in_progress',
  'completed',
  'cancelled',
];

export const ORDER_STATUS_LABELS: Record<StaffOrderStatus, string> = {
  draft: 'Draft',
  quotation_requested: 'Quotation requested',
  quotation_sent: 'Quotation sent',
  pending_payment: 'Pending manual payment',
  in_progress: 'In progress',
  completed: 'Completed',
  cancelled: 'Cancelled',
};

export const PAYMENT_STATUS_LABELS: Record<string, string> = {
  not_applicable: 'No payment requested',
  manual_payment_pending: 'Manual/offline payment pending',
  manual_or_offline: 'Manual/offline payment arranged',
};

/** Next statuses a staff member may set through the status endpoint. */
export function nextStaffStatuses(status: StaffOrderStatus): StaffOrderStatus[] {
  switch (status) {
    case 'pending_payment':
      return ['in_progress', 'cancelled'];
    case 'in_progress':
      return ['completed', 'cancelled'];
    case 'draft':
    case 'quotation_requested':
    case 'quotation_sent':
      return ['cancelled'];
    default:
      return [];
  }
}

export class OrderServiceError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'OrderServiceError';
  }
}

function toServiceError(error: unknown, fallback: string): OrderServiceError {
  if (error instanceof OrderServiceError) return error;
  if (error instanceof Error && error.message) return new OrderServiceError(error.message);
  return new OrderServiceError(fallback);
}

export async function listStaffOrders(
  request: AuthorizedRequest,
  statusFilter?: StaffOrderStatus | '',
): Promise<StaffOrder[]> {
  const query = statusFilter ? `?status_filter=${encodeURIComponent(statusFilter)}` : '';
  try {
    const data = await request<{ orders: StaffOrder[] }>(`/api/orders${query}`, {
      method: 'GET',
    });
    return data.orders ?? [];
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not load orders.');
  }
}

export async function getStaffOrder(
  request: AuthorizedRequest,
  orderId: number,
): Promise<StaffOrder> {
  try {
    return await request<StaffOrder>(`/api/orders/${orderId}`, { method: 'GET' });
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not load this order.');
  }
}

export async function updateStaffOrderStatus(
  request: AuthorizedRequest,
  orderId: number,
  status: StaffOrderStatus,
  note?: string,
): Promise<StaffOrder> {
  try {
    return await request<StaffOrder>(`/api/orders/${orderId}/status`, {
      method: 'POST',
      body: JSON.stringify({ status, note: note?.trim() || undefined }),
    });
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not update the order status.');
  }
}

export async function sendStaffQuotation(
  request: AuthorizedRequest,
  orderId: number,
  amountCents: number,
  notes?: string,
  send = true,
): Promise<StaffOrder> {
  try {
    return await request<StaffOrder>(`/api/orders/${orderId}/quotation`, {
      method: 'POST',
      body: JSON.stringify({
        quotation_amount_cents: amountCents,
        quotation_notes: notes?.trim() || undefined,
        send,
      }),
    });
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not save the quotation.');
  }
}

export async function updateStaffOrderNotes(
  request: AuthorizedRequest,
  orderId: number,
  internalNotes: string,
): Promise<StaffOrder> {
  try {
    return await request<StaffOrder>(`/api/orders/${orderId}/notes`, {
      method: 'PUT',
      body: JSON.stringify({ internal_notes: internalNotes.trim() }),
    });
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not save internal notes.');
  }
}
