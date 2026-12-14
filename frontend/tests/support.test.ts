import test from 'node:test';
import assert from 'node:assert/strict';
import { N8NServiceError, sendSupportMessage } from '../src/services/n8nService.ts';
import type { AuthorizedRequest } from '../src/services/n8nService.ts';
import {
  conversationStorageKey,
  loadConversations,
  saveConversations,
} from '../src/services/conversationStorage.ts';
import type { ClientSupportResponse, Conversation } from '../src/types.ts';

class MemoryStorage implements Storage {
  private data = new Map<string, string>();

  get length(): number {
    return this.data.size;
  }

  clear(): void {
    this.data.clear();
  }

  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }

  key(index: number): string | null {
    return [...this.data.keys()][index] ?? null;
  }

  removeItem(key: string): void {
    this.data.delete(key);
  }

  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

function makeRequest(
  responder: (path: string, init?: RequestInit) => Promise<ClientSupportResponse>,
): { request: AuthorizedRequest; calls: { path: string; init?: RequestInit }[] } {
  const calls: { path: string; init?: RequestInit }[] = [];
  const request: AuthorizedRequest = async <T>(path: string, init?: RequestInit): Promise<T> => {
    calls.push({ path, init });
    return (await responder(path, init)) as T;
  };
  return { request, calls };
}

test('support messages go through the authenticated FastAPI gateway', async () => {
  const { request, calls } = makeRequest(async () => ({
    success: true,
    category: 'order_issue',
    response: 'Your order is being processed.',
    context_type: 'order_details',
    requires_human_review: false,
  }));

  const result = await sendSupportMessage(
    { category: 'order_issue', customer_message: 'Where is my order?', order_id: 'ORD-1042' },
    request,
  );

  assert.equal(calls.length, 1);
  assert.equal(calls[0].path, '/api/support/message');
  const body = JSON.parse(String(calls[0].init?.body));
  assert.equal(body.order_id, 'ORD-1042');
  // The browser never supplies a customer identity or company id; the
  // authenticated backend session is authoritative.
  assert.equal('customer_id' in body, false);
  assert.equal('company_id' in body, false);
  assert.equal(result.response, 'Your order is being processed.');
  assert.equal(result.context_type, 'order_details');
});

test('gateway errors are surfaced as safe service errors', async () => {
  const { request } = makeRequest(async () => {
    throw new Error('Your session has expired. Please sign in again.');
  });

  await assert.rejects(
    () => sendSupportMessage({ category: 'general_support', customer_message: 'Hello' }, request),
    (error: unknown) =>
      error instanceof N8NServiceError &&
      error.message === 'Your session has expired. Please sign in again.',
  );
});

test('conversation history is isolated per company', () => {
  const storage = new MemoryStorage();
  const conversation: Conversation = {
    id: 'conv-1',
    title: 'Order help',
    updatedAt: new Date('2026-01-02T03:04:05Z'),
    messages: [
      {
        id: 'msg-1',
        sender: 'user',
        text: 'Where is my order?',
        timestamp: new Date('2026-01-02T03:04:05Z'),
      },
    ],
  };

  saveConversations(1, [conversation], storage);

  assert.notEqual(conversationStorageKey(1), conversationStorageKey(2));
  assert.equal(loadConversations(2, storage).length, 0);

  const loaded = loadConversations(1, storage);
  assert.equal(loaded.length, 1);
  assert.equal(loaded[0].title, 'Order help');
  assert.equal(loaded[0].messages[0].text, 'Where is my order?');
  assert.ok(loaded[0].updatedAt instanceof Date);
  assert.ok(loaded[0].messages[0].timestamp instanceof Date);
});

test('corrupt conversation storage fails safe', () => {
  const storage = new MemoryStorage();
  storage.setItem(conversationStorageKey(1), '{not json');
  assert.deepEqual(loadConversations(1, storage), []);
});
