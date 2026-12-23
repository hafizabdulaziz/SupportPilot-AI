import test from 'node:test';
import assert from 'node:assert/strict';
import type { AuthorizedRequest } from '../src/services/n8nService.ts';
import type {
  ActivityListResponse,
  CompanyInvitationListResponse,
  CompanyMember,
  CompanyMemberListResponse,
  CompanyProfile,
  DashboardAnalytics,
  DashboardSummary,
} from '../src/types.ts';
import {
  acceptInvitation,
  CompanyServiceError,
  declineInvitation,
  getCompanyProfile,
  inviteCompanyMember,
  listCompanyMembers,
  listMyInvitations,
  revokeCompanyMember,
  updateCompanyAccessCode,
  updateCompanyMember,
  updateCompanyProfile,
} from '../src/services/companyService.ts';
import {
  DashboardServiceError,
  getDashboardAnalytics,
  getDashboardSummary,
  listActivity,
} from '../src/services/dashboardService.ts';
import {
  assignableRoles,
  canManageCompany,
  canManageMemberRole,
  canManageTeam,
  canViewActivity,
  canViewCompanyAdministration,
  canViewSensitiveActivity,
  isKnownRole,
  isOwner,
} from '../src/services/permissions.ts';
import {
  asyncReducer,
  initialAsyncState,
  isAsyncEmpty,
  type AsyncState,
} from '../src/services/asyncState.ts';
import { parseApiDate } from '../src/utils/format.ts';

function makeRequest<T>(
  responder: (path: string, init?: RequestInit) => Promise<T>,
): { request: AuthorizedRequest; calls: { path: string; init?: RequestInit }[] } {
  const calls: { path: string; init?: RequestInit }[] = [];
  const request = (async (path: string, init?: RequestInit) => {
    calls.push({ path, init });
    return await responder(path, init);
  }) as AuthorizedRequest;
  return { request, calls };
}

const PROFILE: CompanyProfile = {
  id: 3,
  name: 'Acme Support',
  slug: 'acme-support',
  status: 'active',
  created_at: '2026-01-01T00:00:00',
  updated_at: '2026-01-02T00:00:00',
  my_membership_id: 11,
  my_role: 'owner',
  my_membership_status: 'active',
  member_count: 4,
};

const MEMBER: CompanyMember = {
  membership_id: 11,
  user_id: 5,
  email: 'owner@example.com',
  role: 'owner',
  status: 'active',
  is_self: true,
  created_at: '2026-01-01T00:00:00',
  updated_at: null,
};

const SUMMARY: DashboardSummary = {
  generated_at: '2026-02-01T10:00:00',
  window_days: 30,
  team: { total_members: 4, active_members: 3, pending_invites: 1, active_owners: 1 },
  agents: {
    total_executions: 10,
    completed: 8,
    failed: 1,
    timed_out: 1,
    running: 0,
    requires_human_review: 2,
    last_execution_at: '2026-02-01T09:00:00',
  },
  workflows: {
    total_executions: 5,
    completed: 3,
    failed: 1,
    timed_out: 0,
    rejected: 0,
    requires_approval: 1,
    pending_approvals: 1,
  },
  knowledge: {
    knowledge_bases: 2,
    documents: 4,
    documents_completed: 3,
    documents_processing: 1,
    documents_failed: 0,
    chunks: 20,
    retrievals: 7,
  },
  integrations: [
    {
      id: 'ollama_local',
      name: 'Local Ollama Runtime',
      status: 'configured',
      enabled: true,
      credential_configured: false,
      last_test_status: 'connected',
      last_test_error_code: null,
      last_tested_at: null,
    },
  ],
  webhooks: { active_endpoints: 1, deliveries_received: 3 },
  recent_activity: [],
  unavailable_metrics: [
    { key: 'support_conversations', reason: 'Chat history is stored in the browser.' },
  ],
};

const ANALYTICS: DashboardAnalytics = {
  window_days: 7,
  points: [
    {
      date: '2026-02-01',
      agent_executions: 2,
      agent_failures: 0,
      workflow_executions: 1,
      workflow_failures: 0,
      knowledge_retrievals: 1,
      approvals_requested: 0,
    },
  ],
};

const ACTIVITY: ActivityListResponse = {
  events: [
    {
      id: 'company:1',
      source: 'company',
      type: 'company',
      action: 'company.profile_updated',
      status: 'active',
      resource_type: 'company',
      resource_id: '3',
      actor_user_id: 5,
      actor_email: 'owner@example.com',
      summary: 'company.profile_updated',
      created_at: '2026-02-01T10:00:00',
    },
  ],
  limit: 20,
  offset: 0,
  has_more: false,
};

test('company permission helpers mirror backend role boundaries', () => {
  for (const role of ['owner', 'admin', 'agent', 'analyst']) {
    assert.equal(isKnownRole(role), true);
    assert.equal(canViewCompanyAdministration(role), true);
    assert.equal(canViewActivity(role), true);
  }
  assert.equal(isKnownRole(undefined), false);
  assert.equal(canViewCompanyAdministration('guest'), false);
  assert.equal(isOwner('owner'), true);
  assert.equal(isOwner('admin'), false);
  for (const role of ['owner', 'admin']) {
    assert.equal(canManageCompany(role), true);
    assert.equal(canManageTeam(role), true);
    assert.equal(canViewSensitiveActivity(role), true);
  }
  for (const role of ['agent', 'analyst', undefined]) {
    assert.equal(canManageCompany(role), false);
    assert.equal(canManageTeam(role), false);
    assert.equal(canViewSensitiveActivity(role), false);
  }
  assert.deepEqual(assignableRoles('owner'), ['owner', 'admin', 'agent', 'analyst']);
  assert.deepEqual(assignableRoles('admin'), ['agent', 'analyst']);
  assert.deepEqual(assignableRoles('agent'), []);
  assert.equal(canManageMemberRole('owner', 'owner'), true);
  assert.equal(canManageMemberRole('admin', 'owner'), false);
  assert.equal(canManageMemberRole('admin', 'agent'), true);
  assert.equal(canManageMemberRole('agent', 'agent'), false);
});

test('async state reducer models loading, success, empty and error states', () => {
  let state = initialAsyncState<string[]>();
  assert.equal(state.status, 'idle');
  state = asyncReducer(state, { type: 'loading' });
  assert.equal(state.status, 'loading');
  state = asyncReducer(state, { type: 'success', data: ['a'] });
  assert.equal(state.status, 'success');
  assert.deepEqual(state.data, ['a']);
  assert.equal(isAsyncEmpty(state), false);
  // Loading a refresh keeps previous data visible while clearing errors.
  state = asyncReducer(state, { type: 'loading' });
  assert.deepEqual(state.data, ['a']);
  state = asyncReducer(state, { type: 'success', data: [] });
  assert.equal(isAsyncEmpty(state), true);
  state = asyncReducer(state, { type: 'error', error: 'network down' });
  assert.equal(state.status, 'error');
  assert.equal(state.error, 'network down');
  assert.equal(state.data, null);
  state = asyncReducer(state, { type: 'reset' });
  assert.equal(state.status, 'idle');
});

test('company profile service trims and validates updates and never sends a company id', async () => {
  const { request, calls } = makeRequest<CompanyProfile>(async () => ({ ...PROFILE }));
  const loaded = await getCompanyProfile(request);
  assert.equal(calls[0].path, '/api/company');
  assert.equal(calls[0].init?.method, 'GET');
  assert.equal(loaded.id, 3);

  const updated = await updateCompanyProfile(
    { name: '  Acme Support  ', slug: '  Acme-Support  ' },
    request,
  );
  assert.equal(updated.slug, 'acme-support');
  const body = JSON.parse(String(calls[1].init?.body));
  assert.deepEqual(body, { name: 'Acme Support', slug: 'acme-support' });
  assert.equal('company_id' in body, false);

  await assert.rejects(
    () => updateCompanyProfile({ name: '   ' }, request),
    (error: unknown) => error instanceof CompanyServiceError,
  );
  await assert.rejects(
    () => updateCompanyProfile({ slug: 'Bad Slug!' }, request),
    (error: unknown) =>
      error instanceof CompanyServiceError && error.message.includes('Slug'),
  );
  await assert.rejects(() => updateCompanyProfile({}, request));
});

test('company access code rotation validates length and never sends a company id', async () => {
  const { request, calls } = makeRequest<{ success: boolean }>(async () => ({ success: true }));

  await updateCompanyAccessCode('  Webora-Owner-Code-2026  ', request);
  assert.equal(calls[0].path, '/api/company/access-code');
  assert.equal(calls[0].init?.method, 'PUT');
  const body = JSON.parse(String(calls[0].init?.body));
  assert.deepEqual(body, { access_code: 'Webora-Owner-Code-2026' });
  assert.equal('company_id' in body, false);

  await assert.rejects(
    () => updateCompanyAccessCode('too-short', request),
    (error: unknown) =>
      error instanceof CompanyServiceError && error.message.includes('12 characters'),
  );
});

test('team service uses scoped membership endpoints with safe payloads', async () => {
  const { request, calls } = makeRequest<
    CompanyMemberListResponse | CompanyMember | CompanyInvitationListResponse | { ok: boolean }
  >(async (path, init) => {
    if (path === '/api/company/members' && (!init || init.method === 'GET')) {
      return { members: [MEMBER] };
    }
    if (path === '/api/company/members') {
      return { ...MEMBER, membership_id: 12, email: 'new@example.com', role: 'analyst', status: 'pending_invite' };
    }
    if (path === '/api/company/invitations') {
      return {
        invitations: [
          {
            membership_id: 12,
            company_id: 3,
            company_name: 'Acme Support',
            role: 'analyst',
            status: 'pending_invite',
            invited_at: '2026-01-03T00:00:00',
          },
        ],
      };
    }
    if (path.endsWith('/accept') || path.endsWith('/decline')) {
      return {
        membership_id: 12,
        company_id: 3,
        company_name: 'Acme Support',
        role: 'analyst',
        status: path.endsWith('/accept') ? 'active' : 'revoked',
        invited_at: null,
      };
    }
    return MEMBER;
  });

  const members = await listCompanyMembers(request);
  assert.equal(members.length, 1);
  assert.equal(calls[0].path, '/api/company/members');

  const invited = await inviteCompanyMember(
    { email: '  NEW@Example.com ', role: 'analyst' },
    request,
  );
  assert.equal(invited.status, 'pending_invite');
  assert.deepEqual(JSON.parse(String(calls[1].init?.body)), {
    email: 'new@example.com',
    role: 'analyst',
  });

  await updateCompanyMember(12, { role: 'agent' }, request);
  assert.deepEqual(JSON.parse(String(calls[2].init?.body)), { role: 'agent' });
  await updateCompanyMember(12, { status: 'suspended' }, request);
  await revokeCompanyMember(12, request);
  assert.equal(calls[4].path, '/api/company/members/12');
  assert.equal(calls[4].init?.method, 'DELETE');

  const invitations = await listMyInvitations(request);
  assert.equal(invitations.length, 1);
  const accepted = await acceptInvitation(12, request);
  assert.equal(accepted.status, 'active');
  const declined = await declineInvitation(12, request);
  assert.equal(declined.status, 'revoked');

  for (const call of calls) {
    assert.equal(call.path.includes('company_id='), false);
    if (call.init?.body) {
      assert.equal('company_id' in JSON.parse(String(call.init.body)), false);
    }
  }

  await assert.rejects(
    () => inviteCompanyMember({ email: 'not-an-email', role: 'agent' }, request),
    (error: unknown) => error instanceof CompanyServiceError,
  );
  await assert.rejects(() => updateCompanyMember(12, {}, request));
});

test('dashboard service builds bounded tenant-scoped queries', async () => {
  const { request, calls } = makeRequest<
    DashboardSummary | DashboardAnalytics | ActivityListResponse
  >(async (path) => {
    if (path.startsWith('/api/dashboard/summary')) return SUMMARY;
    if (path.startsWith('/api/dashboard/analytics')) return ANALYTICS;
    return ACTIVITY;
  });

  const summary = await getDashboardSummary(request, 30);
  assert.equal(summary.team.active_owners, 1);
  assert.equal(calls[0].path, '/api/dashboard/summary?days=30');
  const analytics = await getDashboardAnalytics(request, 7);
  assert.equal(analytics.points.length, 1);
  assert.equal(calls[1].path, '/api/dashboard/analytics?days=7');
  const activity = await listActivity(request, { limit: 5, offset: 10, days: 7, type: 'agent' });
  assert.equal(activity.events.length, 1);
  assert.equal(
    calls[2].path,
    '/api/dashboard/activity?limit=5&offset=10&days=7&type=agent',
  );

  await assert.rejects(
    () => getDashboardSummary(request, 0),
    (error: unknown) => error instanceof DashboardServiceError,
  );
  await assert.rejects(() => getDashboardSummary(request, 91));
  await assert.rejects(() => listActivity(request, { limit: 0 }));
  await assert.rejects(() => listActivity(request, { limit: 101 }));
  await assert.rejects(() => listActivity(request, { offset: 1001 }));
  await assert.rejects(() => listActivity(request, { days: 0 }));
  await assert.rejects(
    () => listActivity(request, { type: 'unknown' as never }),
    (error: unknown) => error instanceof DashboardServiceError,
  );
});

test('dashboard service surfaces safe errors and empty activity payloads', async () => {
  const failing = (async () => {
    throw new Error('backend unavailable');
  }) as AuthorizedRequest;
  await assert.rejects(
    () => getDashboardSummary(failing, 30),
    (error: unknown) =>
      error instanceof DashboardServiceError && error.message === 'backend unavailable',
  );

  const { request } = makeRequest<ActivityListResponse>(async () => ({
    events: [],
    limit: 20,
    offset: 0,
    has_more: false,
  }));
  const empty = await listActivity(request);
  assert.deepEqual(empty.events, []);
  assert.equal(empty.has_more, false);
});

test('API timestamps without an offset are interpreted as UTC', () => {
  assert.equal(
    parseApiDate('2026-12-18T12:00:00')?.toISOString(),
    '2026-12-18T12:00:00.000Z',
  );
  assert.equal(
    parseApiDate('2026-12-18T12:00:00Z')?.toISOString(),
    '2026-12-18T12:00:00.000Z',
  );
  assert.equal(
    parseApiDate('2026-12-18T12:00:00+05:00')?.toISOString(),
    '2026-12-18T07:00:00.000Z',
  );
  assert.equal(parseApiDate(null), null);
  assert.equal(parseApiDate('not-a-date'), null);
});
