import type {
  ActivityListResponse,
  DashboardAnalytics,
  DashboardSummary,
} from '../types.ts';
import type { AuthorizedRequest } from './n8nService.ts';

export class DashboardServiceError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'DashboardServiceError';
  }
}

export const ACTIVITY_TYPES = [
  'all',
  'company',
  'membership',
  'agent',
  'knowledge',
  'automation',
  'integration',
  'webhook',
  'approval',
] as const;

export type ActivityType = (typeof ACTIVITY_TYPES)[number];

/** Activity types only owner/admin may request (mirrors the backend). */
export const SENSITIVE_ACTIVITY_TYPES: readonly ActivityType[] = ['company', 'membership'];

export interface ActivityQuery {
  limit?: number;
  offset?: number;
  days?: number;
  type?: ActivityType;
}

function toServiceError(error: unknown, fallback: string): DashboardServiceError {
  if (error instanceof DashboardServiceError) return error;
  if (error instanceof Error && error.message) return new DashboardServiceError(error.message);
  return new DashboardServiceError(fallback);
}

function boundedDays(days: number | undefined, fallback = 30): number {
  const value = days ?? fallback;
  if (!Number.isInteger(value) || value < 1 || value > 90) {
    throw new DashboardServiceError('Date range must be between 1 and 90 days.');
  }
  return value;
}

/** Tenant-scoped operational summary derived from real persisted data. */
export async function getDashboardSummary(
  request: AuthorizedRequest,
  days = 30,
): Promise<DashboardSummary> {
  const window = boundedDays(days);
  try {
    return await request<DashboardSummary>(`/api/dashboard/summary?days=${window}`, {
      method: 'GET',
    });
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not load the dashboard.');
  }
}

export async function getDashboardAnalytics(
  request: AuthorizedRequest,
  days = 30,
): Promise<DashboardAnalytics> {
  const window = boundedDays(days);
  try {
    return await request<DashboardAnalytics>(
      `/api/dashboard/analytics?days=${window}`,
      { method: 'GET' },
    );
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not load analytics.');
  }
}

export async function listActivity(
  request: AuthorizedRequest,
  query: ActivityQuery = {},
): Promise<ActivityListResponse> {
  const limit = query.limit ?? 20;
  if (!Number.isInteger(limit) || limit < 1 || limit > 100) {
    throw new DashboardServiceError('Limit must be between 1 and 100.');
  }
  const offset = query.offset ?? 0;
  if (!Number.isInteger(offset) || offset < 0 || offset > 1000) {
    throw new DashboardServiceError('Offset must be between 0 and 1000.');
  }
  const days = query.days ?? 30;
  if (!Number.isInteger(days) || days < 1 || days > 365) {
    throw new DashboardServiceError('Activity window must be between 1 and 365 days.');
  }
  const type = query.type ?? 'all';
  if (!ACTIVITY_TYPES.includes(type)) {
    throw new DashboardServiceError('Unknown activity type filter.');
  }
  const params = new URLSearchParams({
    limit: String(limit),
    offset: String(offset),
    days: String(days),
    type,
  });
  try {
    const data = await request<ActivityListResponse>(
      `/api/dashboard/activity?${params.toString()}`,
      { method: 'GET' },
    );
    return {
      events: Array.isArray(data?.events) ? data.events : [],
      limit: data?.limit ?? limit,
      offset: data?.offset ?? offset,
      has_more: Boolean(data?.has_more),
    };
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not load activity.');
  }
}
