import React from 'react';
import { describe, expect, it } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { OrdersSection } from '../../src/customer/OrdersSection.tsx';
import type { CustomerAuthSession } from '../../src/customer/session.ts';
import type { CustomerOrder, CustomerOrderSummary } from '../../src/customer/types.ts';

const SUMMARIES: CustomerOrderSummary[] = [
  {
    id: 21,
    order_ref: 'ORD-2026-0021',
    company_id: 5,
    company_name: 'Webora Digital',
    status: 'completed',
    currency: 'USD',
    total_cents: 29900,
    quotation_amount_cents: null,
    payment_status: 'manual_or_offline',
    item_summary: 'Business Website (Web Development)',
    created_at: '2026-12-20T10:00:00Z',
    updated_at: '2026-12-22T10:00:00Z',
  },
  {
    id: 22,
    order_ref: 'ORD-2026-0022',
    company_id: 3,
    company_name: 'Nexora Technologies',
    status: 'quotation_requested',
    currency: 'USD',
    total_cents: 0,
    quotation_amount_cents: null,
    payment_status: 'not_applicable',
    item_summary: 'Custom Web Platform (Software Engineering)',
    created_at: '2026-12-21T10:00:00Z',
    updated_at: '2026-12-21T10:05:00Z',
  },
];

const COMPLETED_ORDER: CustomerOrder = {
  id: 21,
  order_ref: 'ORD-2026-0021',
  company_id: 5,
  company_name: 'Webora Digital',
  status: 'completed',
  currency: 'USD',
  subtotal_cents: 29900,
  total_cents: 29900,
  requirements: {
    website_type: 'Business website',
    timeline: 'No fixed deadline yet',
  },
  customer_notes: 'Call after 5pm',
  quotation_ref: null,
  quotation_amount_cents: null,
  quotation_notes: null,
  quotation_sent_at: null,
  payment_status: 'manual_or_offline',
  submitted_at: '2026-12-20T10:05:00Z',
  confirmed_at: '2026-12-20T10:05:00Z',
  cancelled_at: null,
  completed_at: '2026-12-22T10:00:00Z',
  created_at: '2026-12-20T10:00:00Z',
  updated_at: '2026-12-22T10:00:00Z',
  items: [
    {
      id: 211,
      service_id: 41,
      package_id: 411,
      service_name: 'Web Development',
      package_name: 'Business Website',
      quantity: 1,
      unit_price_cents: 29900,
      line_total_cents: 29900,
      currency: 'USD',
      duration: '3-4 weeks',
      features: ['Lead forms', 'Analytics setup'],
      deliverables: ['Live website'],
      is_quote_based: false,
    },
  ],
  events: [
    {
      id: 1,
      actor_type: 'customer',
      event_type: 'draft_created',
      from_status: null,
      to_status: 'draft',
      note: 'Draft prepared from the customer request.',
      created_at: '2026-12-20T10:00:00Z',
    },
    {
      id: 2,
      actor_type: 'customer',
      event_type: 'confirmed',
      from_status: 'draft',
      to_status: 'pending_payment',
      note: 'Customer explicitly confirmed the order. Payment is manual/offline.',
      created_at: '2026-12-20T10:05:00Z',
    },
    {
      id: 3,
      actor_type: 'staff',
      event_type: 'status_changed',
      from_status: 'pending_payment',
      to_status: 'in_progress',
      note: 'Manual payment arranged offline.',
      created_at: '2026-12-21T09:00:00Z',
    },
    {
      id: 4,
      actor_type: 'staff',
      event_type: 'status_changed',
      from_status: 'in_progress',
      to_status: 'completed',
      note: 'Company marked the order completed.',
      created_at: '2026-12-22T10:00:00Z',
    },
  ],
};

describe('Customer orders section', () => {
  it('shows consistent amounts, payment honesty, exact answers and readable history without staff notes', async () => {
    const session = {
      request: async (path: string) => {
        if (path === '/api/customer/orders') return SUMMARIES;
        if (path === '/api/customer/orders/21') {
          return { ...COMPLETED_ORDER, internal_notes: 'Never show this to customers' };
        }
        throw new Error(`unexpected ${path}`);
      },
    } as unknown as CustomerAuthSession;

    render(<OrdersSection session={session} />);

    expect(await screen.findByText('ORD-2026-0021')).toBeTruthy();
    expect(screen.getByText('USD 299.00')).toBeTruthy();
    expect(screen.getByText('Manual/offline payment arranged with the company')).toBeTruthy();
    expect(screen.getByText('Quote-based — awaiting quotation')).toBeTruthy();
    expect(screen.getByText('No payment requested yet')).toBeTruthy();

    const viewButtons = screen.getAllByRole('button', { name: /View order/ });
    fireEvent.click(viewButtons[0]);

    expect(await screen.findByText('Requirement details')).toBeTruthy();
    expect(screen.getByText('Completed')).toBeTruthy();
    expect(screen.getByText('Order total')).toBeTruthy();
    expect(screen.getByText(/3-4 weeks/)).toBeTruthy();
    expect(screen.getByText('Lead forms')).toBeTruthy();

    // Submitted answers and optional customer notes are preserved verbatim.
    expect(screen.getByText('Website type')).toBeTruthy();
    expect(screen.getByText('Business website')).toBeTruthy();
    expect(screen.getByText('Timeline')).toBeTruthy();
    expect(screen.getByText('No fixed deadline yet')).toBeTruthy();
    expect(screen.getByText('Call after 5pm')).toBeTruthy();

    expect(screen.getByText(/^Draft prepared →/)).toBeTruthy();
    expect(screen.getByText(/^Customer confirmed →/)).toBeTruthy();
    expect(screen.getAllByText(/^Status updated →/).length).toBe(2);
    expect(screen.getByText('Manual payment arranged offline.')).toBeTruthy();
    expect(screen.getByText('Company marked the order completed.')).toBeTruthy();
    expect(
      screen.getByText(/This portal does not include a payment gateway/),
    ).toBeTruthy();

    // Internal staff notes must never be rendered in the customer portal.
    expect(screen.queryByText(/Internal notes/)).toBeNull();
    expect(screen.queryByText('Never show this to customers')).toBeNull();
  });
});
