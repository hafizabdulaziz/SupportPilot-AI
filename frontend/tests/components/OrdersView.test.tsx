import React from 'react';
import { describe, expect, it } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { OrdersView } from '../../src/components/OrdersView';
import type { AuthorizedRequest } from '../../src/services/n8nService';
import type { StaffOrder } from '../../src/services/orderService';

const BASE_ORDER: StaffOrder = {
  id: 7,
  order_ref: 'ORD-1007',
  company_id: 2,
  company_name: 'Webora Digital',
  status: 'quotation_requested',
  currency: 'USD',
  subtotal_cents: 0,
  total_cents: 0,
  requirements: { project_goals: 'New shop website for local customers' },
  customer_notes: 'Launch before summer',
  internal_notes: null,
  quotation_ref: null,
  quotation_amount_cents: null,
  quotation_notes: null,
  payment_status: 'not_applicable',
  created_at: '2026-12-20T10:00:00',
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
  events: [
    {
      id: 1,
      actor_type: 'customer',
      event_type: 'confirmed',
      from_status: 'draft',
      to_status: 'quotation_requested',
      note: 'Quotation requested',
      created_at: '2026-12-20T10:05:00',
    },
  ],
};

const PAID_ORDER: StaffOrder = {
  ...BASE_ORDER,
  id: 8,
  order_ref: 'ORD-1008',
  status: 'pending_payment',
  payment_status: 'manual_payment_pending',
  requirements: {},
  items: [
    {
      ...BASE_ORDER.items[0],
      id: 12,
      package_name: 'Business Website',
      unit_price_cents: 29900,
      line_total_cents: 29900,
      is_quote_based: false,
    },
  ],
};

describe('OrdersView', () => {
  it('loads company orders, sends a manual quotation and advances a paid order', async () => {
    const calls: { path: string; method?: string; body?: unknown }[] = [];
    const request = (async (path: string, init?: RequestInit) => {
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      calls.push({ path, method: init?.method, body });
      if (path === '/api/orders') return { orders: [BASE_ORDER, PAID_ORDER] };
      if (path === '/api/orders/7') return BASE_ORDER;
      if (path === '/api/orders/8') return PAID_ORDER;
      if (path === '/api/orders/7/quotation') {
        return {
          ...BASE_ORDER,
          status: 'quotation_sent',
          quotation_ref: 'QUO-1007',
          quotation_amount_cents: 125000,
          quotation_notes: body?.quotation_notes,
        };
      }
      if (path === '/api/orders/8/status') {
        return {
          ...PAID_ORDER,
          status: 'in_progress',
          payment_status: 'manual_or_offline',
        };
      }
      throw new Error(`unexpected ${init?.method ?? 'GET'} ${path}`);
    }) as AuthorizedRequest;

    render(<OrdersView request={request} canManage />);

    expect(await screen.findByRole('heading', { name: 'Customer orders & quotations' })).toBeTruthy();
    expect(await screen.findByText('ORD-1007')).toBeTruthy();
    expect(screen.getByText('ORD-1008')).toBeTruthy();

    fireEvent.click(screen.getByText('ORD-1007'));
    expect(await screen.findByText('New shop website for local customers')).toBeTruthy();
    expect(screen.getByText('Launch before summer')).toBeTruthy();
    expect((await screen.findAllByText(/Quote-based/)).length).toBeGreaterThan(0);
    expect((await screen.findAllByText(/Payment is manual\/offline/)).length).toBeGreaterThan(0);
    expect(screen.getByText(/No payment requested/)).toBeTruthy();

    fireEvent.change(screen.getByLabelText('Amount (USD)'), { target: { value: '1250' } });
    fireEvent.change(screen.getByLabelText('Quotation notes'), {
      target: { value: 'Valid for 30 days; payment offline.' },
    });
    fireEvent.click(screen.getByRole('button', { name: /Send quotation/ }));

    await waitFor(() =>
      expect(
        calls.some(
          (call) =>
            call.path === '/api/orders/7/quotation' &&
            call.method === 'POST' &&
            call.body &&
            (call.body as { quotation_amount_cents: number }).quotation_amount_cents === 125000,
        ),
      ).toBe(true),
    );
    expect(await screen.findByText('Revise manual quotation')).toBeTruthy();
    expect(await screen.findByText('QUO-1007')).toBeTruthy();

    fireEvent.click(screen.getByText('ORD-1008'));
    expect(await screen.findByText('Business Website')).toBeTruthy();
    const move = await screen.findByRole('button', { name: /Move to in progress/ });
    fireEvent.click(move);

    await waitFor(() =>
      expect(
        calls.some(
          (call) =>
            call.path === '/api/orders/8/status' &&
            call.method === 'POST' &&
            (call.body as { status?: string })?.status === 'in_progress',
        ),
      ).toBe(true),
    );
    expect(await screen.findByRole('button', { name: /Mark completed/ })).toBeTruthy();
  });

  it('keeps internal notes optional, private to staff and disabled while empty', async () => {
    const calls: { path: string; method?: string; body?: unknown }[] = [];
    const request = (async (path: string, init?: RequestInit) => {
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      calls.push({ path, method: init?.method, body });
      if (path === '/api/orders') return { orders: [PAID_ORDER] };
      if (path === '/api/orders/8') return PAID_ORDER;
      if (path === '/api/orders/8/notes' && init?.method === 'PUT') {
        return {
          ...PAID_ORDER,
          internal_notes: body?.internal_notes,
          updated_at: '2026-12-20T11:00:00',
        };
      }
      throw new Error(`unexpected ${init?.method ?? 'GET'} ${path}`);
    }) as AuthorizedRequest;

    render(<OrdersView request={request} canManage />);
    fireEvent.click(await screen.findByText('ORD-1008'));

    expect(await screen.findByText(/Visible to staff only; never shown to customers\./)).toBeTruthy();
    expect(screen.getByText(/Payment is manual\/offline\. Staff status changes never mark a payment as received/)).toBeTruthy();
    expect(screen.getByText('Timeline note: optional')).toBeTruthy();
    expect(
      screen.getByText(/Optional note added to the customer's status history\. Leave blank/),
    ).toBeTruthy();

    const notes = screen.getByLabelText(/Internal notes/) as HTMLTextAreaElement;
    const save = screen.getByRole('button', { name: /Save notes/ }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    expect(screen.getByText('Add a note to enable saving.')).toBeTruthy();

    fireEvent.change(notes, { target: { value: '   ' } });
    expect(save.disabled).toBe(true);
    expect(screen.queryByText(/Internal notes cannot be empty/)).toBeNull();
    expect(calls.some((call) => call.path === '/api/orders/8/notes')).toBe(false);

    fireEvent.change(notes, { target: { value: '  Call customer before starting.  ' } });
    expect(save.disabled).toBe(false);
    fireEvent.click(save);

    await waitFor(() =>
      expect(
        calls.some(
          (call) =>
            call.path === '/api/orders/8/notes' &&
            call.method === 'PUT' &&
            (call.body as { internal_notes?: string })?.internal_notes ===
              'Call customer before starting.',
        ),
      ).toBe(true),
    );
    await waitFor(() => expect((screen.getByLabelText(/Internal notes/) as HTMLTextAreaElement).value).toBe('Call customer before starting.'));
    expect((screen.getByRole('button', { name: /Save notes/ }) as HTMLButtonElement).disabled).toBe(true);
  });

  it('shows a read-only notice for analysts without exposing mutation controls', async () => {
    const request = (async (path: string) => {
      if (path === '/api/orders') return { orders: [BASE_ORDER] };
      if (path === '/api/orders/7') return BASE_ORDER;
      throw new Error(`unexpected ${path}`);
    }) as AuthorizedRequest;

    render(<OrdersView request={request} canManage={false} />);
    fireEvent.click(await screen.findByText('ORD-1007'));

    expect(
      await screen.findByText(/Your role can view orders and history but cannot update status/),
    ).toBeTruthy();
    expect(screen.queryByRole('button', { name: /Send quotation/ })).toBeNull();
    expect(screen.queryByRole('button', { name: /Cancel order/ })).toBeNull();
    expect(screen.queryByLabelText(/Internal notes/)).toBeNull();
    expect(screen.queryByRole('button', { name: /Save notes/ })).toBeNull();
  });
});
