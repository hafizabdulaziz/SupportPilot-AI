import React from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { CustomerAuthProvider } from '../../src/customer/CustomerAuthContext.tsx';
import { CustomerApp } from '../../src/customer/CustomerApp.tsx';
import { CompanyDetailView } from '../../src/customer/CompanyDetailView.tsx';
import type { CustomerAuthSession } from '../../src/customer/session.ts';
import type { CompanyDetail } from '../../src/customer/types.ts';
import { ThemeProvider } from '../../src/theme/ThemeProvider.tsx';

const ME = {
  customer_id: 7,
  email: 'customer@example.com',
  full_name: 'Test Customer',
  email_verified: true,
  returning_customer: true,
  theme_preference: 'dark',
};

const COMPANY = {
  id: 5,
  name: 'Webora Digital',
  slug: 'webora-digital',
  tagline: 'Websites that work for growing businesses',
  description: 'Fictional demonstration web partner.',
  industry: 'Web Development',
  founded_year: 2018,
  location: 'Austin, TX',
  website: 'https://webora.example',
  support_email: 'hello@webora.example',
  support_phone: '+1 555 0100',
  owner_name: 'Hassan Raza',
  owner_role: 'Founder & Chief Executive Officer',
  owner_bio: 'Fictional founder who leads strategy and client scoping.',
  is_demo: true,
};

const RELATIONSHIP = {
  id: 11,
  company_id: 5,
  company_name: 'Webora Digital',
  status: 'active',
  code_verified: false,
  code_verified_at: null,
  created_at: '2026-01-01T00:00:00Z',
};

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

function stubFetch(handler: (url: string, init?: RequestInit) => Response | Promise<Response>) {
  const mock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const full = String(input);
    const parsed = new URL(full, 'http://localhost:8000');
    return handler(`${parsed.pathname}${parsed.search}`, init);
  });
  vi.stubGlobal('fetch', mock);
  return mock;
}

function renderCustomerApp() {
  return render(
    <ThemeProvider>
      <CustomerAuthProvider>
        <CustomerApp />
      </CustomerAuthProvider>
    </ThemeProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('Customer portal app', () => {
  it('shows all navigation sections and distinct verification states on the dashboard', async () => {
    stubFetch((url, init) => {
      if (url === '/api/customer/auth/refresh') {
        return json({ access_token: 'token', token_type: 'bearer' });
      }
      if (url === '/api/customer/auth/me' && init?.method === 'GET') return json(ME);
      if (url === '/api/customer/orders') return json([]);
      if (url === '/api/customer/relationships') return json([RELATIONSHIP]);
      return json([], 200);
    });
    renderCustomerApp();

    expect(await screen.findByText(/Welcome back, Test Customer/)).toBeTruthy();
    const nav = within(screen.getByRole('navigation', { name: 'Customer portal sections' }));
    for (const label of [
      'Dashboard',
      'Discover',
      'Services',
      'Orders',
      'Quotes',
      'Payments',
      'Deliverables',
      'Support',
      'AI assistant',
      'Notifications',
      'My companies',
      'Profile',
    ]) {
      expect(nav.getByRole('button', { name: label })).toBeTruthy();
    }

    // Relationship existence is shown separately from customer-code verification.
    expect(screen.getByText('Account session')).toBeTruthy();
    expect(screen.getAllByText('Company relationships').length).toBeGreaterThan(0);
    expect(screen.getByText('Customer codes')).toBeTruthy();
    expect(screen.getByText('0 of 1 verified')).toBeTruthy();
    expect(screen.getAllByText(/no online payment/i).length).toBeGreaterThan(0);
  });

  it('verifies a customer code explicitly in My companies and never pre-fills the code', async () => {
    const verifyBodies: unknown[] = [];
    const fetchMock = stubFetch((url, init) => {
      if (url === '/api/customer/auth/refresh') {
        return json({ access_token: 'token', token_type: 'bearer' });
      }
      if (url === '/api/customer/auth/me' && init?.method === 'GET') return json(ME);
      if (url === '/api/customer/orders') return json([]);
      if (url === '/api/customer/relationships') return json([RELATIONSHIP]);
      if (url === '/api/customer/relationships/5') {
        return json({ ...RELATIONSHIP, purchases: [] });
      }
      if (url === '/api/customer/companies/5/verify-code' && init?.method === 'POST') {
        verifyBodies.push(JSON.parse(String(init.body)));
        return json({ verified: true, company_id: 5 });
      }
      return json([], 200);
    });
    renderCustomerApp();
    await screen.findByText(/Welcome back/);

    fireEvent.click(screen.getByRole('button', { name: 'My companies' }));
    expect(await screen.findByText('Company relationship linked')).toBeTruthy();
    expect(screen.getByText('Customer code not verified')).toBeTruthy();

    const input = screen.getByLabelText(
      'Enter customer code for Webora Digital',
    ) as HTMLInputElement;
    expect(input.value).toBe('');
    expect(input.placeholder).toBe('Company customer code');

    fireEvent.change(input, { target: { value: 'web-1042' } });
    fireEvent.click(screen.getByRole('button', { name: 'Verify customer code' }));

    expect(
      await screen.findByText(
        'Customer code verified by the backend. Purchase-specific support is now available.',
      ),
    ).toBeTruthy();
    expect(verifyBodies).toEqual([{ customer_code: 'WEB-1042' }]);
    expect(screen.getAllByText('Customer code verified').length).toBeGreaterThan(0);
    expect(
      fetchMock.mock.calls.some(([inputArg]) =>
        String(inputArg).endsWith('/api/customer/companies/5/verify-code'),
      ),
    ).toBe(true);
  });

  it('keeps company support code verification explicit and never sends the code with messages', async () => {
    const streamBodies: unknown[] = [];
    const verifyBodies: unknown[] = [];
    stubFetch((url, init) => {
      if (url === '/api/customer/auth/refresh') {
        return json({ access_token: 'token', token_type: 'bearer' });
      }
      if (url === '/api/customer/auth/me' && init?.method === 'GET') return json(ME);
      if (url === '/api/customer/orders') return json([]);
      if (url === '/api/customer/relationships') return json([RELATIONSHIP]);
      if (url === '/api/customer/companies') {
        return json({ companies: [COMPANY], demo_data: true });
      }
      if (url === '/api/customer/relationships/5') {
        return json({ ...RELATIONSHIP, purchases: [] });
      }
      if (url === '/api/customer/companies/5/support/history') return json({ messages: [] });
      if (url === '/api/customer/orders?company_id=5') return json([]);
      if (url === '/api/customer/companies/5/verify-code' && init?.method === 'POST') {
        verifyBodies.push(JSON.parse(String(init.body)));
        return json({ verified: true, company_id: 5 });
      }
      if (url === '/api/customer/companies/5/support/stream' && init?.method === 'POST') {
        streamBodies.push(JSON.parse(String(init.body)));
        const lines = [
          { type: 'meta', verified: true },
          { type: 'delta', content: 'Hello from support' },
          { type: 'done', verified: true, intent: 'general' },
        ]
          .map((event) => JSON.stringify(event))
          .join('\n');
        return new Response(`${lines}\n`, {
          status: 200,
          headers: { 'content-type': 'application/x-ndjson' },
        });
      }
      return json([], 200);
    });
    renderCustomerApp();
    await screen.findByText(/Welcome back/);

    fireEvent.click(screen.getByRole('button', { name: 'Support' }));
    expect(await screen.findByText('Support and company AI')).toBeTruthy();
    fireEvent.click(await screen.findByRole('button', { name: 'Open company support' }));

    // The verification request is contextual: general support opens without it.
    expect(screen.getByText('Company relationship:')).toBeTruthy();
    expect(screen.getByText(/Not verified — general support available/)).toBeTruthy();
    expect(screen.queryByLabelText('Verify customer code for Webora Digital')).toBeNull();
    const verifyButton = await screen.findByRole('button', { name: 'Verify customer code' });
    fireEvent.click(verifyButton);

    const codeInput = (await screen.findByLabelText(
      'Verify customer code for Webora Digital',
    )) as HTMLInputElement;
    // The stored code is never auto-populated or auto-sent by the drawer.
    expect(codeInput.value).toBe('');

    fireEvent.change(codeInput, { target: { value: 'WEB-1042' } });
    fireEvent.click(screen.getByRole('button', { name: 'Verify code' }));
    expect(
      await screen.findByText(
        'Customer code verified by the backend. Purchase-specific help is now enabled.',
      ),
    ).toBeTruthy();
    expect(verifyBodies).toEqual([{ customer_code: 'WEB-1042' }]);
    await waitFor(() => {
      expect(screen.queryByLabelText('Verify customer code for Webora Digital')).toBeNull();
    });

    const messageInput = screen.getByLabelText("Ask this company's support assistant");
    fireEvent.change(messageInput, { target: { value: 'What services do you offer?' } });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));

    expect(await screen.findByText('Hello from support')).toBeTruthy();
    expect(streamBodies).toEqual([{ message: 'What services do you offer?' }]);
    expect(JSON.stringify(streamBodies)).not.toContain('WEB-1042');
    expect(JSON.stringify(streamBodies)).not.toContain('customer_code');
  });

  it('keeps a partial streamed support answer only when labelled interrupted and clears loading', async () => {
    stubFetch((url, init) => {
      if (url === '/api/customer/auth/refresh') {
        return json({ access_token: 'token', token_type: 'bearer' });
      }
      if (url === '/api/customer/auth/me' && init?.method === 'GET') return json(ME);
      if (url === '/api/customer/orders') return json([]);
      if (url === '/api/customer/relationships') return json([RELATIONSHIP]);
      if (url === '/api/customer/companies') {
        return json({ companies: [COMPANY], demo_data: true });
      }
      if (url === '/api/customer/companies/5/support/history') return json({ messages: [] });
      if (url === '/api/customer/companies/5/support/stream' && init?.method === 'POST') {
        const lines = [
          { type: 'meta', verified: false },
          { type: 'delta', content: 'The catalogue lists these services:' },
          {
            type: 'error',
            code: 'llm_incomplete',
            detail:
              'The assistant did not return a complete answer. Please retry or contact the company directly.',
          },
        ]
          .map((event) => JSON.stringify(event))
          .join('\n');
        return new Response(`${lines}\n`, {
          status: 200,
          headers: { 'content-type': 'application/x-ndjson' },
        });
      }
      return json([], 200);
    });
    renderCustomerApp();
    await screen.findByText(/Welcome back/);

    fireEvent.click(screen.getByRole('button', { name: 'Support' }));
    expect(await screen.findByText('Support and company AI')).toBeTruthy();
    fireEvent.click(await screen.findByRole('button', { name: 'Open company support' }));

    const messageInput = await screen.findByLabelText("Ask this company's support assistant");
    fireEvent.change(messageInput, { target: { value: 'List all services' } });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));

    expect(
      await screen.findByText(
        'The assistant did not return a complete answer. Please retry or contact the company directly.',
      ),
    ).toBeTruthy();
    expect(screen.getByText(/The catalogue lists these services:/)).toBeTruthy();
    expect(screen.getByText(/Response interrupted before completion/)).toBeTruthy();
    await waitFor(() => {
      expect(screen.queryByText(/Receiving answer/)).toBeNull();
      expect(screen.queryByText(/Contacting Webora Digital assistant/)).toBeNull();
    });
  });

  it('updates the profile display name through the backend', async () => {
    const patchBodies: unknown[] = [];
    stubFetch((url, init) => {
      if (url === '/api/customer/auth/refresh') {
        return json({ access_token: 'token', token_type: 'bearer' });
      }
      if (url === '/api/customer/auth/me' && init?.method === 'PATCH') {
        const body = JSON.parse(String(init.body));
        patchBodies.push(body);
        return json({ ...ME, full_name: body.full_name });
      }
      if (url === '/api/customer/auth/me' && init?.method === 'GET') return json(ME);
      if (url === '/api/customer/orders' || url === '/api/customer/relationships') {
        return json([]);
      }
      return json([], 200);
    });
    renderCustomerApp();
    await screen.findByText(/Welcome back/);

    fireEvent.click(screen.getByRole('button', { name: 'Profile' }));
    const nameInput = (await screen.findByLabelText('Full name')) as HTMLInputElement;
    expect(nameInput.value).toBe('Test Customer');
    expect(screen.getByText('customer@example.com')).toBeTruthy();
    fireEvent.change(nameInput, { target: { value: 'Updated Customer' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }));

    expect(await screen.findByText('Your profile name was updated.')).toBeTruthy();
    expect(patchBodies).toEqual([{ full_name: 'Updated Customer' }]);
  });

  it('greets a new customer without "back" using the backend greeting state', async () => {
    stubFetch((url, init) => {
      if (url === '/api/customer/auth/refresh') {
        return json({ access_token: 'token', token_type: 'bearer' });
      }
      if (url === '/api/customer/auth/me' && init?.method === 'GET') {
        return json({ ...ME, full_name: 'New Customer', returning_customer: false });
      }
      if (url === '/api/customer/orders') return json([]);
      if (url === '/api/customer/relationships') return json([]);
      return json([], 200);
    });
    renderCustomerApp();

    expect(await screen.findByText('Welcome, New Customer')).toBeTruthy();
    expect(screen.queryByText(/Welcome back/)).toBeNull();
  });

  it('changes the customer password through the backend after local validation', async () => {
    const passwordBodies: unknown[] = [];
    stubFetch((url, init) => {
      if (url === '/api/customer/auth/refresh') {
        return json({ access_token: 'token', token_type: 'bearer' });
      }
      if (url === '/api/customer/auth/change-password' && init?.method === 'POST') {
        passwordBodies.push(JSON.parse(String(init.body)));
        return json({ message: 'Your password was updated.' });
      }
      if (url === '/api/customer/auth/me' && init?.method === 'GET') return json(ME);
      if (url === '/api/customer/orders' || url === '/api/customer/relationships') {
        return json([]);
      }
      return json([], 200);
    });
    renderCustomerApp();
    await screen.findByText(/Welcome back/);

    fireEvent.click(screen.getByRole('button', { name: 'Profile' }));
    fireEvent.change(await screen.findByLabelText('Current password'), {
      target: { value: 'CurrentPass123!' },
    });
    fireEvent.change(screen.getByLabelText('New password'), {
      target: { value: 'NewCustomerPass123!' },
    });
    fireEvent.change(screen.getByLabelText('Confirm new password'), {
      target: { value: 'DifferentPass123!' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Update password' }));
    expect(await screen.findByText('New passwords do not match.')).toBeTruthy();
    expect(passwordBodies).toEqual([]);

    fireEvent.change(screen.getByLabelText('Confirm new password'), {
      target: { value: 'NewCustomerPass123!' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Update password' }));
    expect(await screen.findByText('Your password was updated.')).toBeTruthy();
    expect(passwordBodies).toEqual([
      { current_password: 'CurrentPass123!', new_password: 'NewCustomerPass123!' },
    ]);
    expect((screen.getByLabelText('Current password') as HTMLInputElement).value).toBe('');
  });

  it('persists the customer theme preference through the backend profile endpoint', async () => {
    const patchBodies: unknown[] = [];
    stubFetch((url, init) => {
      if (url === '/api/customer/auth/refresh') {
        return json({ access_token: 'token', token_type: 'bearer' });
      }
      if (url === '/api/customer/auth/me' && init?.method === 'PATCH') {
        const body = JSON.parse(String(init.body));
        patchBodies.push(body);
        return json({ ...ME, theme_preference: body.theme_preference });
      }
      if (url === '/api/customer/auth/me' && init?.method === 'GET') return json(ME);
      if (url === '/api/customer/orders' || url === '/api/customer/relationships') {
        return json([]);
      }
      return json([], 200);
    });
    renderCustomerApp();
    await screen.findByText(/Welcome back/);

    fireEvent.click(screen.getByRole('button', { name: 'Profile' }));
    const lightButtons = await screen.findAllByRole('button', { name: 'Light' });
    fireEvent.click(lightButtons[0]);
    expect(
      await screen.findByText('Your theme preference was saved to your account.'),
    ).toBeTruthy();
    expect(patchBodies).toEqual([{ theme_preference: 'light' }]);
  });

  it('prevents a long company website anchor from overflowing the company detail layout', async () => {
    const longWebsite = `https://webora.example/${'very-long-segment-'.repeat(20)}profile`;
    const detail: CompanyDetail = {
      ...COMPANY,
      website: longWebsite,
      about: 'About the company',
      mission: 'Mission',
      vision: 'Vision',
      packages: [],
      services: [],
      policies: [],
      testimonials: [],
      requirement_questions: [],
      demo_data: true,
    };
    const fakeSession = {
      request: async () => detail,
    } as unknown as CustomerAuthSession;

    render(
      <CompanyDetailView
        session={fakeSession}
        companyId={COMPANY.id}
        summary={COMPANY}
        onBack={vi.fn()}
        onAsk={vi.fn()}
        onSupport={vi.fn()}
      />,
    );

    const link = (await screen.findByRole('link', { name: new RegExp(longWebsite.slice(0, 24)) })) as HTMLAnchorElement;
    expect(link.className).toContain('min-w-0');
    expect(link.className).toContain('max-w-full');
    expect(link.querySelector('span')?.className).toContain('break-all');
    expect(link.getAttribute('href')).toBe(longWebsite);
    expect(link.getAttribute('target')).toBe('_blank');
    expect(screen.getByText('Company owner')).toBeTruthy();
    expect(screen.getByText('Hassan Raza')).toBeTruthy();
    expect(screen.getByText('Founder & Chief Executive Officer')).toBeTruthy();
    expect(
      screen.getByText('Fictional founder who leads strategy and client scoping.'),
    ).toBeTruthy();
  });
});
