import test from 'node:test';
import assert from 'node:assert/strict';
import { AuthSession } from '../src/auth/session.ts';
import type { AuthApi } from '../src/auth/api.ts';
import type { MeResponse } from '../src/auth/types.ts';
import {
  clearConversations,
  clearSupportpilotConversationStorage,
  CONVERSATION_STORAGE_PREFIX,
  conversationStorageKey,
  loadConversations,
  saveConversations,
} from '../src/services/conversationStorage.ts';
import type { Conversation } from '../src/types.ts';

class FakeStorage implements Storage {
  private readonly data = new Map<string, string>();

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

  keys(): string[] {
    return [...this.data.keys()];
  }
}

const CONVERSATION: Conversation = {
  id: 'conv-1',
  title: 'Support chat',
  updatedAt: new Date('2026-01-01T00:00:00Z'),
  messages: [
    {
      id: 'm1',
      sender: 'user',
      text: 'Where is my order?',
      timestamp: new Date('2026-01-01T00:00:00Z'),
    },
  ],
};

const ME: MeResponse = {
  user_id: 1,
  email: 'agent@example.com',
  company_id: 1,
  company_name: 'Acme',
  role: 'agent',
  memberships: [],
};

function makeApi(overrides: Partial<AuthApi> = {}): AuthApi {
  const base: AuthApi = {
    rawRequest: async () => new Response('{}', { status: 200 }),
    login: async () => ({ access_token: 'token-1', company_id: 1 }),
    refresh: async () => ({ access_token: 'token-1', company_id: 1 }),
    me: async () => ({ ...ME }),
    logout: async () => ({ success: true }),
    switchCompany: async () => ({ access_token: 'token-2', company_id: 2 }),
  };
  return { ...base, ...overrides };
}

function installLocalStorage(storage: Storage): () => void {
  Object.defineProperty(globalThis, 'localStorage', {
    value: storage,
    configurable: true,
  });
  return () => {
    delete (globalThis as { localStorage?: Storage }).localStorage;
  };
}

test('normal conversation persistence during an active session is unchanged', () => {
  const storage = new FakeStorage();
  saveConversations(1, [CONVERSATION], storage);
  const loaded = loadConversations(1, storage);
  assert.equal(loaded.length, 1);
  assert.equal(loaded[0].messages[0].text, 'Where is my order?');
  assert.notEqual(storage.getItem(conversationStorageKey(1)), null);
  // Company scoping is preserved.
  assert.deepEqual(loadConversations(2, storage), []);
});

test('cleanup removes every company conversation key, the legacy key, and nothing else', () => {
  const storage = new FakeStorage();
  storage.setItem(conversationStorageKey(1), 'a');
  storage.setItem(conversationStorageKey(2), 'b');
  storage.setItem(`${CONVERSATION_STORAGE_PREFIX}99`, 'c');
  storage.setItem('nexus_support_conversations_v1', 'legacy');
  storage.setItem('unrelated-app-key', 'keep');
  storage.setItem('another:company:1', 'keep-too');

  const removed = clearSupportpilotConversationStorage(storage);
  assert.equal(removed, 4);
  assert.deepEqual(storage.keys().sort(), ['another:company:1', 'unrelated-app-key']);
});

test('single-company cleanup only removes that company', () => {
  const storage = new FakeStorage();
  storage.setItem(conversationStorageKey(1), 'a');
  storage.setItem(conversationStorageKey(2), 'b');
  clearConversations(1, storage);
  assert.equal(storage.getItem(conversationStorageKey(1)), null);
  assert.equal(storage.getItem(conversationStorageKey(2)), 'b');
});

test('logout clears conversations even when the logout API is unavailable', async () => {
  const storage = new FakeStorage();
  storage.setItem(conversationStorageKey(1), JSON.stringify([CONVERSATION]));
  storage.setItem(conversationStorageKey(2), JSON.stringify([CONVERSATION]));
  storage.setItem('unrelated-app-key', 'keep');
  const restore = installLocalStorage(storage);
  try {
    const session = new AuthSession(
      makeApi({
        logout: async () => {
          throw new Error('network down');
        },
      }),
    );
    await session.login('agent@example.com', 'Password123!');
    assert.equal(session.getState().accessToken, 'token-1');
    const confirmed = await session.logout();
    assert.equal(confirmed, false);
    assert.equal(session.getState().status, 'unauthenticated');
    assert.deepEqual(storage.keys(), ['unrelated-app-key']);
  } finally {
    restore();
  }
});

test('a later session never sees the previous session conversations', async () => {
  const storage = new FakeStorage();
  storage.setItem(conversationStorageKey(1), JSON.stringify([CONVERSATION]));
  const restore = installLocalStorage(storage);
  try {
    const first = new AuthSession(makeApi());
    await first.login('agent@example.com', 'Password123!');
    await first.logout();

    const second = new AuthSession(makeApi());
    await second.login('agent@example.com', 'Password123!');
    assert.deepEqual(loadConversations(1, storage), []);
    assert.equal(second.getState().status, 'authenticated');
  } finally {
    restore();
  }
});
