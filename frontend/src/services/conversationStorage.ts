import type { Conversation, Message } from '../types.ts';

const LEGACY_STORAGE_KEY = 'nexus_support_conversations_v1';
/** Prefix of every SupportPilot-owned conversation key. */
export const CONVERSATION_STORAGE_PREFIX = `${LEGACY_STORAGE_KEY}:company:`;

/**
 * Conversation history is scoped to the authenticated company so a company
 * switch can never display another company's chat history as if it belonged
 * to the new context. The legacy unscoped key is intentionally not migrated:
 * its company cannot be proven.
 */
export function conversationStorageKey(companyId: number): string {
  return `${CONVERSATION_STORAGE_PREFIX}${companyId}`;
}

/** Resolves a storage implementation without ever throwing (SSR/tests/private mode). */
function resolveStorage(storage?: Storage): Storage | null {
  if (storage) return storage;
  try {
    return typeof localStorage === 'undefined' ? null : localStorage;
  } catch {
    return null;
  }
}

type PersistedMessage = Omit<Message, 'timestamp'> & { timestamp: string };
type PersistedConversation = Omit<Conversation, 'updatedAt' | 'messages'> & {
  updatedAt: string;
  messages: PersistedMessage[];
};

export function loadConversations(
  companyId: number,
  storage?: Storage,
): Conversation[] {
  const target = resolveStorage(storage);
  if (!target) return [];
  try {
    const saved = target.getItem(conversationStorageKey(companyId));
    if (!saved) return [];
    const parsed = JSON.parse(saved) as PersistedConversation[];
    if (!Array.isArray(parsed)) return [];
    return parsed.map((conversation) => ({
      ...conversation,
      updatedAt: new Date(conversation.updatedAt),
      messages: conversation.messages.map((message) => ({
        ...message,
        timestamp: new Date(message.timestamp),
      })),
    }));
  } catch {
    return [];
  }
}

export function saveConversations(
  companyId: number,
  conversations: Conversation[],
  storage?: Storage,
): void {
  const target = resolveStorage(storage);
  if (!target) return;
  try {
    target.setItem(conversationStorageKey(companyId), JSON.stringify(conversations));
  } catch {
    // Storage can be unavailable (private mode/quota); the chat still works.
  }
}

/** Removes one company's persisted conversations. */
export function clearConversations(companyId: number, storage?: Storage): void {
  const target = resolveStorage(storage);
  if (!target) return;
  try {
    target.removeItem(conversationStorageKey(companyId));
  } catch {
    // Fail safe: no conversation data is written back.
  }
}

/**
 * Removes every SupportPilot-owned conversation key (all companies plus the
 * legacy unscoped key). Called when authentication ends so a shared device
 * never shows the previous user's chats. Unrelated application keys are never
 * touched. Returns the number of removed keys.
 */
export function clearSupportpilotConversationStorage(storage?: Storage): number {
  const target = resolveStorage(storage);
  if (!target) return 0;
  let removed = 0;
  try {
    const keys: string[] = [];
    for (let index = 0; index < target.length; index += 1) {
      const key = target.key(index);
      if (
        key &&
        (key.startsWith(CONVERSATION_STORAGE_PREFIX) || key === LEGACY_STORAGE_KEY)
      ) {
        keys.push(key);
      }
    }
    for (const key of keys) {
      target.removeItem(key);
      removed += 1;
    }
  } catch {
    return removed;
  }
  return removed;
}
