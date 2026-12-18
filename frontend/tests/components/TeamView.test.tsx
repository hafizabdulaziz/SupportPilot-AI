import React from 'react';
import { describe, expect, it } from 'vitest';
import { act, render, screen } from '@testing-library/react';
import { TeamView } from '../../src/components/TeamView.tsx';
import type { AuthorizedRequest } from '../../src/services/n8nService.ts';
import type { CompanyInvitation, CompanyMember } from '../../src/types.ts';

const MEMBERS: CompanyMember[] = [
  {
    membership_id: 1,
    user_id: 1,
    email: 'owner@example.com',
    role: 'owner',
    status: 'active',
    is_self: true,
    created_at: '2026-01-01T00:00:00',
    updated_at: null,
  },
  {
    membership_id: 2,
    user_id: 2,
    email: 'agent@example.com',
    role: 'agent',
    status: 'active',
    is_self: false,
    created_at: '2026-01-02T00:00:00',
    updated_at: null,
  },
  {
    membership_id: 3,
    user_id: 3,
    email: 'invited@example.com',
    role: 'analyst',
    status: 'pending_invite',
    is_self: false,
    created_at: '2026-01-03T00:00:00',
    updated_at: null,
  },
];

const INVITATIONS: CompanyInvitation[] = [
  {
    membership_id: 12,
    company_id: 2,
    company_name: 'Second Co',
    role: 'agent',
    status: 'pending_invite',
    invited_at: '2026-01-04T00:00:00',
  },
];

function requestWith(
  members: CompanyMember[] = MEMBERS,
  invitations: CompanyInvitation[] = [],
): AuthorizedRequest {
  return (async (path: string) => {
    if (path === '/api/company/invitations') return { invitations };
    if (path === '/api/company/members') return { members };
    return members[0];
  }) as AuthorizedRequest;
}

describe('TeamView', () => {
  it('owner sees member roles, statuses and management controls', async () => {
    render(<TeamView request={requestWith()} currentRole="owner" currentUserId={1} />);

    expect(await screen.findByText('owner@example.com')).toBeTruthy();
    expect(screen.getByText('agent@example.com')).toBeTruthy();
    expect(screen.getByText('pending_invite')).toBeTruthy();
    expect(screen.getByLabelText('Role for agent@example.com')).toBeTruthy();
    expect(screen.getByRole('button', { name: /Send invitation/ })).toBeTruthy();
    expect(screen.getByText(/You cannot change your own role or status/)).toBeTruthy();
  });

  it('analyst gets a read-only view without administrative controls', async () => {
    render(<TeamView request={requestWith()} currentRole="analyst" currentUserId={2} />);

    await screen.findByText('agent@example.com');
    expect(screen.queryByRole('button', { name: /Send invitation/ })).toBeNull();
    expect(screen.queryByLabelText('Role for agent@example.com')).toBeNull();
    expect(screen.getByText(/Read-only view/)).toBeTruthy();
  });

  it('shows the current user invitation banner with accept/decline', async () => {
    render(
      <TeamView
        request={requestWith(MEMBERS, INVITATIONS)}
        currentRole="agent"
        currentUserId={2}
      />,
    );

    expect(await screen.findByText('Second Co')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Accept' })).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Decline' })).toBeTruthy();
    expect(screen.getByText(/No email is sent in this deployment/)).toBeTruthy();
  });

  it('shows the empty state when the company has no members', async () => {
    render(<TeamView request={requestWith([], [])} currentRole="owner" currentUserId={1} />);
    expect(await screen.findByText(/No memberships recorded/)).toBeTruthy();
  });

  it('renders a loading state while members are fetched', async () => {
    let resolveMembers: (value: unknown) => void = () => {};
    const request = (async (path: string) => {
      if (path === '/api/company/invitations') return { invitations: [] };
      if (path === '/api/company/members') {
        return new Promise((resolve) => {
          resolveMembers = resolve;
        });
      }
      return {};
    }) as AuthorizedRequest;

    render(<TeamView request={request} currentRole="owner" currentUserId={1} />);
    expect(screen.getByText('Loading team…')).toBeTruthy();

    await act(async () => {
      resolveMembers({ members: MEMBERS });
    });
    expect(await screen.findByText('owner@example.com')).toBeTruthy();
  });

  it('surfaces a member load failure with a retry action', async () => {
    const request = (async (path: string) => {
      if (path === '/api/company/invitations') return { invitations: [] };
      throw new Error('members backend offline');
    }) as AuthorizedRequest;

    render(<TeamView request={request} currentRole="owner" currentUserId={1} />);
    expect((await screen.findAllByText('members backend offline')).length).toBeGreaterThan(0);
    expect(screen.getByRole('button', { name: 'Retry' })).toBeTruthy();
    expect(screen.getByRole('button', { name: /Send invitation/ })).toBeTruthy();
  });
});
