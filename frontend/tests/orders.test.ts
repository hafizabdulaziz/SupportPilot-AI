import test from 'node:test';
import assert from 'node:assert/strict';
import {
  ORDER_STATUSES,
  OrderServiceError,
  getStaffOrder,
  listStaffOrders,
  nextStaffStatuses,
  sendStaffQuotation,
  updateStaffOrderNotes,
  updateStaffOrderStatus,
  type StaffOrder,
} from '../src/services/orderService.ts';
import { canManageOrders, canReadOrders } from '../src/services/permissions.ts';
import type { AuthorizedRequest } from '../src/services/n8nService.ts';

const ORDER: StaffOrder = {
  id: 7,
  order_ref: 'ORD-1007',
  company_id: 2,
  company_name: 'Webora Digital',
  status: 'quotation_requested',
  currency: 'USD',
  subtotal_cents: 0,
  total_cents: 0,
  requirements: { goals: 'New shop website' },
  customer_notes: 'Launch in spring',
  internal_notes: null,
  quotation_ref: null,
  quotation_amount_cents: null,
  quotation_notes: null,
  payment_status: 'not_applicable',
  items: [
    {
      id: 11,
      service_id: 3,
      package_id: null,
      service_name: 'Custom Web Platform',
      package_name: null,
      quantity: 1,
      unit_price_cents: 0,
      line_total_cents: 0,
      currency: 'USD',
      duration: '6-8 weeks',
      features: ['Discovery workshop'],
      deliverables: ['Launch checklist'],
      is_quote_based: true,
    },
  ],
  events: [],
};

test('order status transitions mirror the backend lifecycle', () => {
  assert.deepEqual(nextStaffStatuses('draft'), ['cancelled']);
  assert.deepEqual(nextStaffStatuses('quotation_requested'), ['cancelled']);
  assert.deepEqual(nextStaffStatuses('quotation_sent'), ['cancelled']);
  assert.deepEqual(nextStaffStatuses('pending_payment'), ['in_progress', 'cancelled']);
  assert.deepEqual(nextStaffStatuses('in_progress'), ['completed', 'cancelled']);
  assert.deepEqual(nextStaffStatuses('completed'), []);
  assert.deepEqual(nextStaffStatuses('cancelled'), []);
  assert.equal(ORDER_STATUSES.length, 7);
});

test('order permissions allow all roles to read but only owner/admin/agent to manage', () => {
  for (const role of ['owner', 'admin', 'agent', 'analyst']) {
    assert.equal(canReadOrders(role), true);
  }
  assert.equal(canReadOrders('unknown'), false);
  assert.equal(canReadOrders(null), false);

  assert.equal(canManageOrders('owner'), true);
  assert.equal(canManageOrders('admin'), true);
  assert.equal(canManageOrders('agent'), true);
  assert.equal(canManageOrders('analyst'), false);
  assert.equal(canManageOrders(undefined), false);
});

test('listStaffOrders sends the status filter and unwraps the orders array', async () => {
  const seen: { path: string; method?: string }[] = [];
  const request = (async (path: string, init?: RequestInit) => {
    seen.push({ path, method: init?.method });
    return { orders: [ORDER] };
  }) as AuthorizedRequest;

  const orders = await listStaffOrders(request, 'quotation_requested');
  assert.equal(orders.length, 1);
  assert.equal(orders[0].order_ref, 'ORD-1007');
  assert.deepEqual(seen, [
    { path: '/api/orders?status_filter=quotation_requested', method: 'GET' },
  ]);
});

test('listStaffOrders without a filter calls the plain collection route', async () => {
  let seenPath = '';
  const request = (async (path: string) => {
    seenPath = path;
    return { orders: [] };
  }) as AuthorizedRequest;

  assert.deepEqual(await listStaffOrders(request), []);
  assert.equal(seenPath, '/api/orders');
});

test('order service methods use the expected endpoints and payloads', async () => {
  const calls: { path: string; method?: string; body?: unknown }[] = [];
  const request = (async (path: string, init?: RequestInit) => {
    calls.push({
      path,
      method: init?.method,
      body: init?.body ? JSON.parse(String(init.body)) : undefined,
    });
    if (path === '/api/orders/7' && init?.method === 'GET') return ORDER;
    if (path === '/api/orders/7/status' && init?.method === 'POST') {
      return { ...ORDER, status: 'in_progress', payment_status: 'manual_or_offline' };
    }
    if (path === '/api/orders/7/quotation' && init?.method === 'POST') {
      return {
        ...ORDER,
        status: 'quotation_sent',
        quotation_ref: 'QUO-1007',
        quotation_amount_cents: 125000,
      };
    }
    if (path === '/api/orders/7/notes' && init?.method === 'PUT') {
      return { ...ORDER, internal_notes: 'Call on Monday' };
    }
    throw new Error(`unexpected ${init?.method} ${path}`);
  }) as AuthorizedRequest;

  const detail = await getStaffOrder(request, 7);
  assert.equal(detail.order_ref, 'ORD-1007');
  const moved = await updateStaffOrderStatus(request, 7, 'in_progress', '  Payment arranged  ');
  assert.equal(moved.status, 'in_progress');
  const quoted = await sendStaffQuotation(request, 7, 125000, ' Valid 30 days ', true);
  assert.equal(quoted.quotation_amount_cents, 125000);
  const noted = await updateStaffOrderNotes(request, 7, ' Call on Monday ');
  assert.equal(noted.internal_notes, 'Call on Monday');

  assert.deepEqual(calls, [
    { path: '/api/orders/7', method: 'GET', body: undefined },
    {
      path: '/api/orders/7/status',
      method: 'POST',
      body: { status: 'in_progress', note: 'Payment arranged' },
    },
    {
      path: '/api/orders/7/quotation',
      method: 'POST',
      body: {
        quotation_amount_cents: 125000,
        quotation_notes: 'Valid 30 days',
        send: true,
      },
    },
    {
      path: '/api/orders/7/notes',
      method: 'PUT',
      body: { internal_notes: 'Call on Monday' },
    },
  ]);
});

test('staff order errors are wrapped with a safe OrderServiceError', async () => {
  const request = (async () => {
    throw new Error('Insufficient permissions for this order operation.');
  }) as AuthorizedRequest;

  await assert.rejects(
    () => updateStaffOrderStatus(request, 7, 'completed'),
    (error: unknown) =>
      error instanceof OrderServiceError &&
      error.message.includes('Insufficient permissions'),
  );
});
