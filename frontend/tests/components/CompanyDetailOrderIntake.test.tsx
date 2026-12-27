import React from 'react';
import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { CompanyDetailView } from '../../src/customer/CompanyDetailView.tsx';
import type { CustomerAuthSession } from '../../src/customer/session.ts';
import type { CompanyDetail, CustomerOrder } from '../../src/customer/types.ts';

const MARKETING_SERVICE = {
  id: 41,
  code: 'seo',
  name: 'SEO',
  description: 'Search optimization for growing businesses.',
  full_description: 'Technical and content search optimization.',
  category: 'Digital Marketing',
  features: ['Technical audit'],
  deliverables: ['SEO plan'],
  duration: '4 weeks',
  requirements: [],
  terms: 'Manual scoping with the company.',
  price_note: 'Fixed-scope package pricing.',
  is_quote_based: false,
  packages: [
    {
      id: 411,
      code: 'seo-starter',
      name: 'SEO Starter',
      description: 'Initial SEO setup and plan.',
      price_cents: 19900,
      currency: 'USD',
      service_id: 41,
      service_name: 'SEO',
      features: ['Technical audit'],
      deliverables: ['SEO plan'],
      duration: '4 weeks',
      revisions: '1 round',
      requirements: ['Website URL if available'],
      terms: 'Manual scoping with the company.',
      pricing_note: 'Fixed scope; payable manually/offline after confirmation.',
      is_quote_based: false,
    },
  ],
};

const QUESTIONS = [
  {
    key: 'website_type',
    label: 'What type of website do you need?',
    prompt: 'For example a business website or store.',
    placeholder: 'e.g. E-commerce store',
    required: true,
    categories: ['Web Development'],
  },
  {
    key: 'marketing_goal',
    label: 'What do you want to achieve?',
    prompt: 'For example more qualified leads or higher rankings.',
    placeholder: 'e.g. Increase qualified leads from Google search',
    required: true,
    categories: ['Digital Marketing'],
  },
  {
    key: 'marketing_channels',
    label: 'Current website and channels',
    prompt: 'Share what you already use.',
    placeholder: 'e.g. WordPress site and Google Ads',
    required: false,
    categories: ['Digital Marketing'],
  },
  {
    key: 'timeline',
    label: 'Target deadline / launch date',
    prompt:
      "Share a target date, a timeframe (for example 'within 8 weeks'), or 'no fixed deadline yet'. An exact date is not required.",
    placeholder: 'e.g. Within 6 weeks / no fixed deadline yet',
    required: false,
    categories: ['Digital Marketing'],
  },
];

function companyDetail(overrides: Partial<CompanyDetail> = {}): CompanyDetail {
  return {
    id: 5,
    name: 'Webora Digital',
    slug: 'webora-digital',
    tagline: 'Websites that work for growing businesses',
    description: 'Web partner for growing businesses.',
    industry: 'Web Development and Digital Marketing',
    founded_year: 2018,
    location: 'Lahore, Pakistan',
    location_status: 'city_only',
    website_url: null,
    website_status: 'not_provided',
    contact_email: null,
    email_status: 'not_provided',
    phone: null,
    phone_status: 'not_provided',
    owner_name: 'Hassan Raza',
    owner_role: 'Founder & CEO',
    owner_bio: 'Founder who leads strategy and client scoping.',
    about: 'About Webora.',
    mission: 'Mission.',
    vision: 'Vision.',
    services: [MARKETING_SERVICE],
    packages: MARKETING_SERVICE.packages,
    policies: [],
    testimonials: [],
    requirement_questions: QUESTIONS,
    ...overrides,
  };
}

const DRAFT_ORDER: CustomerOrder = {
  id: 101,
  order_ref: 'ORD-2026-0101',
  company_id: 5,
  company_name: 'Webora Digital',
  status: 'draft',
  currency: 'USD',
  subtotal_cents: 19900,
  total_cents: 19900,
  requirements: {
    marketing_goal: 'More qualified leads from Google search',
    timeline: 'No fixed deadline yet',
  },
  customer_notes: 'Call after 5pm',
  quotation_ref: null,
  quotation_amount_cents: null,
  quotation_notes: null,
  quotation_sent_at: null,
  payment_status: 'not_applicable',
  submitted_at: null,
  confirmed_at: null,
  cancelled_at: null,
  completed_at: null,
  created_at: '2026-12-27T10:00:00Z',
  updated_at: '2026-12-27T10:00:00Z',
  items: [
    {
      id: 1,
      service_id: 41,
      package_id: 411,
      service_name: 'SEO',
      package_name: 'SEO Starter',
      quantity: 1,
      unit_price_cents: 19900,
      line_total_cents: 19900,
      currency: 'USD',
      duration: '4 weeks',
      features: ['Technical audit'],
      deliverables: ['SEO plan'],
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
      note: null,
      created_at: '2026-12-27T10:00:00Z',
    },
  ],
};

function renderDetail(session: CustomerAuthSession) {
  return render(
    <CompanyDetailView
      session={session}
      companyId={5}
      summary={companyDetail()}
      onBack={vi.fn()}
      onAsk={vi.fn()}
      onSupport={vi.fn()}
    />,
  );
}

describe('Company detail contacts and service-scoped order intake', () => {
  it('shows the city-level location and one clean unavailable-contact summary', async () => {
    const session = {
      request: async () => companyDetail(),
    } as unknown as CustomerAuthSession;

    renderDetail(session);

    expect(await screen.findByText('Lahore, Pakistan')).toBeTruthy();
    expect(
      screen.getByText(
        /Website, email and phone are not published for this company\. Use .*Open company support.* to get in touch\./,
      ),
    ).toBeTruthy();
    expect(screen.queryByText(/not provided/i)).toBeNull();
    expect(screen.queryByRole('link')).toBeNull();
  });

  it('shows only questions relevant to the selected service with placeholders, clarity and draft confirmation', async () => {
    const calls: { path: string; method: string; body?: Record<string, unknown> }[] = [];
    const session = {
      request: async (path: string, init?: RequestInit) => {
        const method = init?.method ?? 'GET';
        const body = init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : undefined;
        calls.push({ path, method, body });
        if (path === '/api/customer/companies/5') return companyDetail();
        if (path === '/api/customer/orders' && method === 'POST') return DRAFT_ORDER;
        if (path === '/api/customer/orders/101/confirm' && method === 'POST') {
          return {
            ...DRAFT_ORDER,
            status: 'pending_payment',
            payment_status: 'manual_payment_pending',
            submitted_at: '2026-12-27T10:05:00Z',
            events: [
              ...DRAFT_ORDER.events,
              {
                id: 2,
                actor_type: 'customer',
                event_type: 'confirmed',
                from_status: 'draft',
                to_status: 'pending_payment',
                note: 'Order confirmed.',
                created_at: '2026-12-27T10:05:00Z',
              },
            ],
          };
        }
        throw new Error(`unexpected ${method} ${path}`);
      },
    } as unknown as CustomerAuthSession;

    renderDetail(session);
    fireEvent.click(await screen.findByRole('button', { name: /Prepare order/ }));

    // Questions are scoped to the Digital Marketing service, not the website set.
    expect(screen.queryByText('What type of website do you need?')).toBeNull();
    expect(screen.getByText('What do you want to achieve?')).toBeTruthy();
    expect(screen.getByText('Current website and channels')).toBeTruthy();
    expect(screen.getByText('Target deadline / launch date')).toBeTruthy();
    expect(screen.getByText(/An exact date is not required/)).toBeTruthy();
    expect(screen.getByPlaceholderText('e.g. Increase qualified leads from Google search')).toBeTruthy();
    expect(screen.getByPlaceholderText('e.g. Within 6 weeks / no fixed deadline yet')).toBeTruthy();
    expect(screen.getAllByText('Required').length).toBe(1);
    expect(screen.getAllByText('Optional').length).toBeGreaterThanOrEqual(3);
    expect(screen.getByPlaceholderText(/Preferred start date, budget range/)).toBeTruthy();

    // The required scope answer is enforced before any order request is sent.
    fireEvent.click(screen.getByRole('button', { name: /Prepare draft/ }));
    expect(
      await screen.findByText(/Please complete the required question: What do you want to achieve\?/),
    ).toBeTruthy();
    expect(calls.some((call) => call.path === '/api/customer/orders')).toBe(false);

    fireEvent.change(screen.getByLabelText(/What do you want to achieve\?/), {
      target: { value: 'More qualified leads from Google search' },
    });
    fireEvent.change(screen.getByLabelText(/Target deadline \/ launch date/), {
      target: { value: 'No fixed deadline yet' },
    });
    fireEvent.change(
      screen.getByPlaceholderText(/Preferred start date, budget range/),
      { target: { value: 'Call after 5pm' } },
    );
    fireEvent.click(screen.getByRole('button', { name: /Prepare draft/ }));

    await waitFor(() => expect(calls.some((call) => call.path === '/api/customer/orders')).toBe(true));
    const createCall = calls.find((call) => call.path === '/api/customer/orders');
    expect(createCall?.method).toBe('POST');
    expect(createCall?.body).toEqual({
      company_id: 5,
      package_id: 411,
      requirements: {
        marketing_goal: 'More qualified leads from Google search',
        timeline: 'No fixed deadline yet',
      },
      customer_notes: 'Call after 5pm',
      request_quotation: false,
    });

    // Creating a draft does not submit an order or take payment.
    expect(await screen.findByText(/Draft prepared\. Nothing has been ordered or charged yet\./)).toBeTruthy();
    expect(calls.some((call) => call.path === '/api/customer/orders/101/confirm')).toBe(false);

    fireEvent.click(screen.getByRole('button', { name: /Confirm and submit/ }));
    await waitFor(() =>
      expect(
        calls.some(
          (call) => call.path === '/api/customer/orders/101/confirm' && call.method === 'POST',
        ),
      ).toBe(true),
    );
    expect(
      await screen.findByText(/Submitted\. Payment is manual\/offline — no online payment has been taken\./),
    ).toBeTruthy();
  });
});
