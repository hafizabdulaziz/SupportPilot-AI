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
  description: 'Web partner for growing businesses.',
  industry: 'Web Development',
  founded_year: 2018,
  location: 'Lahore, Pakistan',
  location_status: 'city_only',
  website_url: 'https://webora.test',
  website_status: 'verified',
  contact_email: 'hello@webora.test',
  email_status: 'verified',
  phone: '+1 555 0100',
  phone_status: 'verified',
  owner_name: 'Hassan Raza',
  owner_role: 'Founder & CEO',
  owner_bio: 'Founder who leads strategy and client scoping.',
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

const COMPANY_CONVERSATION = {
  id: 'company-conv-5',
  title: 'New Conversation',
  assistant_type: 'company_support',
  company_id: 5,
  company_name: 'Webora Digital',
  status: 'active',
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
  last_message_at: null,
};

function conversationResponse(url: string, init?: RequestInit): Response | null {
  if (url.startsWith('/api/customer/conversations?')) {
    return json({ conversations: [COMPANY_CONVERSATION], total: 1, has_more: false });
  }
  if (url === '/api/customer/conversations' && init?.method === 'POST') {
    return json(COMPANY_CONVERSATION, 201);
  }
  if (url.startsWith('/api/customer/conversations/') && url.endsWith('/messages')) {
    return json({ messages: [], has_more: false, next_before_id: null, total_messages: 0 });
  }
  return null;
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
        return json({ companies: [COMPANY] });
      }
      if (url === '/api/customer/relationships/5') {
        return json({ ...RELATIONSHIP, purchases: [] });
      }
      const conversation = conversationResponse(url, init);
      if (conversation) return conversation;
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
    expect(streamBodies).toHaveLength(1);
    expect(streamBodies[0].message).toBe('What services do you offer?');
    expect(streamBodies[0].conversation_id).toBe(COMPANY_CONVERSATION.id);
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
        return json({ companies: [COMPANY] });
      }
      const conversation = conversationResponse(url, init);
      if (conversation) return conversation;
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

  it('uploads, previews and removes a persistent customer avatar with initials fallback', async () => {
    const originalCreate = URL.createObjectURL;
    const originalRevoke = URL.revokeObjectURL;
    URL.createObjectURL = vi.fn(() => 'blob:avatar-preview');
    URL.revokeObjectURL = vi.fn();
    let avatarUploads = 0;
    let avatarDeletes = 0;
    const meWithAvatar = {
      ...ME,
      created_at: '2026-01-01T00:00:00Z',
      email_verified_at: '2026-01-01T00:01:00Z',
      has_avatar: true,
      avatar_updated_at: '2026-01-02T00:00:00Z',
      is_active: true,
      account_status: 'active',
      identity: 'customer',
    };
    try {
      stubFetch((url, init) => {
        if (url === '/api/customer/auth/refresh') {
          return json({ access_token: 'token', token_type: 'bearer' });
        }
        if (url === '/api/customer/auth/me' && init?.method === 'GET') return json(ME);
        if (url === '/api/customer/auth/avatar' && init?.method === 'POST') {
          avatarUploads += 1;
          return json(meWithAvatar);
        }
        if (url === '/api/customer/auth/avatar' && init?.method === 'GET') {
          return new Response(new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10]), {
            status: 200,
            headers: { 'content-type': 'image/png' },
          });
        }
        if (url === '/api/customer/auth/avatar' && init?.method === 'DELETE') {
          avatarDeletes += 1;
          return json({ ...ME, has_avatar: false, avatar_updated_at: null });
        }
        if (url === '/api/customer/orders' || url === '/api/customer/relationships') {
          return json([]);
        }
        if (url === '/api/customer/auth/sessions' || url === '/api/customer/auth/activity') {
          return json([]);
        }
        return json([], 200);
      });
      renderCustomerApp();
      await screen.findByText(/Welcome back/);
      fireEvent.click(screen.getByRole('button', { name: 'Profile' }));

      // Initials fallback is shown when no avatar exists.
      expect(await screen.findByLabelText('Initials avatar')).toBeTruthy();
      expect(screen.getByLabelText('Initials avatar').textContent).toBe('TC');
      expect(screen.getByText('Account created')).toBeTruthy();
      expect(screen.getByText(/Status: active/)).toBeTruthy();
      expect(screen.getByText(/Identity: Customer account/)).toBeTruthy();

      // Client-side validation rejects unsupported files before upload.
      const input = screen.getByLabelText('Upload avatar file') as HTMLInputElement;
      const badFile = new File(['hello'], 'avatar.txt', { type: 'text/plain' });
      fireEvent.change(input, { target: { files: [badFile] } });
      expect(await screen.findByText('Avatar must be a PNG, JPEG or WebP image.')).toBeTruthy();
      expect(avatarUploads).toBe(0);

      const pngFile = new File(['png-bytes'], 'avatar.png', { type: 'image/png' });
      fireEvent.change(input, { target: { files: [pngFile] } });
      expect(await screen.findByText('Your avatar was saved.')).toBeTruthy();
      expect(avatarUploads).toBe(1);
      expect(await screen.findByAltText('Profile avatar')).toBeTruthy();

      fireEvent.click(await screen.findByRole('button', { name: 'Remove avatar' }));
      expect(
        await screen.findByText('Your avatar was removed. Your initials are shown instead.'),
      ).toBeTruthy();
      expect(avatarDeletes).toBe(1);
      expect(await screen.findByLabelText('Initials avatar')).toBeTruthy();
    } finally {
      URL.createObjectURL = originalCreate;
      URL.revokeObjectURL = originalRevoke;
    }
  });

  it('lists active sessions and lets the customer revoke other sessions and view safe activity', async () => {
    const sessionDeletes: number[] = [];
    let revokeOthersCalls = 0;
    stubFetch((url, init) => {
      if (url === '/api/customer/auth/refresh') {
        return json({ access_token: 'token', token_type: 'bearer' });
      }
      if (url === '/api/customer/auth/me' && init?.method === 'GET') return json(ME);
      if (url === '/api/customer/orders' || url === '/api/customer/relationships') {
        return json([]);
      }
      if (
        url === '/api/customer/auth/sessions' &&
        (init?.method ?? 'GET') === 'GET'
      ) {
        return json([
          { id: 1, created_at: '2026-01-01T00:00:00Z', current: true },
          { id: 2, created_at: '2026-01-02T00:00:00Z', current: false },
        ]);
      }
      if (url === '/api/customer/auth/sessions/2' && init?.method === 'DELETE') {
        sessionDeletes.push(2);
        return json({ message: 'Session signed out.', revoked_sessions: 1 });
      }
      if (url === '/api/customer/auth/sessions/revoke-others' && init?.method === 'POST') {
        revokeOthersCalls += 1;
        return json({ message: 'Signed out 1 other session.', revoked_sessions: 1 });
      }
      if (url === '/api/customer/auth/activity') {
        return json([
          {
            id: 'account-created-1',
            kind: 'account_created',
            label: 'Account created',
            detail: 'Customer account registered.',
            created_at: '2026-01-01T00:00:00Z',
          },
        ]);
      }
      return json([], 200);
    });
    renderCustomerApp();
    await screen.findByText(/Welcome back/);
    fireEvent.click(screen.getByRole('button', { name: 'Profile' }));

    expect(await screen.findByText('This device (current session)')).toBeTruthy();
    expect(screen.getByText('Signed-in session')).toBeTruthy();
    expect(await screen.findByText('Customer account registered.')).toBeTruthy();

    fireEvent.click(screen.getByRole('button', { name: 'Sign out this session' }));
    expect(await screen.findByText('Session signed out.')).toBeTruthy();
    expect(sessionDeletes).toEqual([2]);

    fireEvent.click(screen.getByRole('button', { name: 'Sign out other sessions' }));
    await waitFor(() => expect(revokeOthersCalls).toBe(1));
  });

  it('prevents a long company website anchor from overflowing the company detail layout', async () => {
    const longWebsite = `https://webora.test/${'very-long-segment-'.repeat(20)}profile`;
    const detail: CompanyDetail = {
      ...COMPANY,
      website_url: longWebsite,
      website_status: 'verified',
      about: 'About the company',
      mission: 'Mission',
      vision: 'Vision',
      packages: [],
      services: [],
      policies: [],
      testimonials: [],
      requirement_questions: [],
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
    expect(screen.getByText('Founder & CEO')).toBeTruthy();
    expect(
      screen.getByText('Founder who leads strategy and client scoping.'),
    ).toBeTruthy();
    const emailLink = screen.getByRole('link', { name: 'hello@webora.test' });
    expect(emailLink.getAttribute('href')).toBe('mailto:hello@webora.test');
    const phoneLink = screen.getByRole('link', { name: '+1 555 0100' });
    expect(phoneLink.getAttribute('href')).toBe('tel:+1 555 0100');
  });

  it('shows honest unavailable contact states instead of placeholder links', async () => {
    const detail: CompanyDetail = {
      ...COMPANY,
      location: null,
      location_status: 'not_provided',
      website_url: null,
      website_status: 'not_provided',
      contact_email: null,
      email_status: 'not_provided',
      phone: null,
      phone_status: 'not_provided',
      about: 'About the company',
      mission: 'Mission',
      vision: 'Vision',
      packages: [],
      services: [],
      policies: [],
      testimonials: [],
      requirement_questions: [],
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

    expect(await screen.findByText('Location not provided')).toBeTruthy();
    expect(screen.getByText('Website not provided')).toBeTruthy();
    expect(screen.getByText('Email not provided')).toBeTruthy();
    expect(screen.getByText('Phone not provided')).toBeTruthy();
    expect(screen.queryByRole('link')).toBeNull();
  });
});
