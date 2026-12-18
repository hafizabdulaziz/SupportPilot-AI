import type {
  ConversationDetailOut,
  ConversationListResponse,
  ConversationOut,
  UserMemoryListResponse,
  UserMemoryOut,
} from '../types.ts';
import type { AuthorizedRequest } from './n8nService.ts';

export class ConversationServiceError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'ConversationServiceError';
  }
}

function toServiceError(error: unknown, fallback: string): ConversationServiceError {
  if (error instanceof ConversationServiceError) return error;
  if (error instanceof Error && error.message) return new ConversationServiceError(error.message);
  return new ConversationServiceError(fallback);
}

function conversationPath(id: string): string {
  const clean = (id || '').trim();
  if (!/^[0-9a-fA-F-]{32,36}$/.test(clean)) {
    throw new ConversationServiceError('Invalid conversation identifier.');
  }
  return `/api/conversations/${encodeURIComponent(clean)}`;
}

/** Lists only the signed-in user's conversations in the current company. */
export async function listConversations(
  request: AuthorizedRequest,
  options: { limit?: number; offset?: number } = {},
): Promise<ConversationListResponse> {
  const limit = Math.min(100, Math.max(1, Math.trunc(options.limit ?? 50)));
  const offset = Math.min(5000, Math.max(0, Math.trunc(options.offset ?? 0)));
  try {
    const data = await request<ConversationListResponse>(
      `/api/conversations?limit=${limit}&offset=${offset}`,
      { method: 'GET' },
    );
    return {
      conversations: Array.isArray(data?.conversations) ? data.conversations : [],
      has_more: Boolean(data?.has_more),
    };
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not load conversations.');
  }
}

export async function createConversation(
  request: AuthorizedRequest,
  title?: string,
): Promise<ConversationOut> {
  const body: { title?: string } = {};
  if (title && title.trim()) body.title = title.trim().slice(0, 200);
  try {
    return await request<ConversationOut>('/api/conversations', {
      method: 'POST',
      body: JSON.stringify(body),
    });
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not create a conversation.');
  }
}

export async function getConversation(
  id: string,
  request: AuthorizedRequest,
): Promise<ConversationDetailOut> {
  try {
    return await request<ConversationDetailOut>(conversationPath(id), { method: 'GET' });
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not load the conversation.');
  }
}

export async function renameConversation(
  id: string,
  title: string,
  request: AuthorizedRequest,
): Promise<ConversationOut> {
  const clean = title.trim();
  if (!clean) throw new ConversationServiceError('Conversation title cannot be blank.');
  try {
    return await request<ConversationOut>(conversationPath(id), {
      method: 'PATCH',
      body: JSON.stringify({ title: clean.slice(0, 200) }),
    });
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not rename the conversation.');
  }
}

export async function deleteConversation(
  id: string,
  request: AuthorizedRequest,
): Promise<void> {
  try {
    await request<{ success: boolean }>(conversationPath(id), { method: 'DELETE' });
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not delete the conversation.');
  }
}

// ---------------------------------------------------------------------------
// Explicit user memory
// ---------------------------------------------------------------------------

export async function listMemories(
  request: AuthorizedRequest,
): Promise<UserMemoryOut[]> {
  try {
    const data = await request<UserMemoryListResponse>('/api/memory', { method: 'GET' });
    return Array.isArray(data?.memories) ? data.memories : [];
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not load saved memory.');
  }
}

export async function saveMemory(
  key: string,
  value: string,
  request: AuthorizedRequest,
): Promise<UserMemoryOut> {
  const cleanKey = key.trim().toLowerCase();
  const cleanValue = value.trim();
  if (!/^[a-z0-9][a-z0-9_.-]{0,79}$/.test(cleanKey)) {
    throw new ConversationServiceError(
      'Memory key must start with a letter or digit and use lowercase letters, digits, dots, dashes or underscores.',
    );
  }
  if (!cleanValue) throw new ConversationServiceError('Memory value is required.');
  try {
    return await request<UserMemoryOut>('/api/memory', {
      method: 'POST',
      body: JSON.stringify({ key: cleanKey, value: cleanValue.slice(0, 2000) }),
    });
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not save memory.');
  }
}

export async function deleteMemory(
  id: number,
  request: AuthorizedRequest,
): Promise<void> {
  if (!Number.isInteger(id) || id <= 0) {
    throw new ConversationServiceError('Invalid memory identifier.');
  }
  try {
    await request<{ success: boolean }>(`/api/memory/${id}`, { method: 'DELETE' });
  } catch (error: unknown) {
    throw toServiceError(error, 'Could not delete memory.');
  }
}
