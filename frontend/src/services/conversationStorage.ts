import type { Conversation, Message } from '../types.ts';

const LEGACY_STORAGE_KEY = 'nexus_support_conversations_v1';

/**
 * Conversation history is scoped to the authenticated company so a company
 * switch can never display another company's chat history as if it belonged
 * to the new context. The legacy unscoped key is intentionally not migrated:
 * its company cannot be proven.
 */
export function conversationStorageKey(companyId: number): string {
  return `${LEGACY_STORAGE_KEY}:company:${companyId}`;
}

type PersistedMessage = Omit<Message, 'timestamp'> & { timestamp: string };
type PersistedConversation = Omit<Conversation, 'updatedAt' | 'messages'> & {
  updatedAt: string;
  messages: PersistedMessage[];
};

export function loadConversations(
  companyId: number,
  storage: Storage = localStorage,
): Conversation[] {
  try {
    const saved = storage.getItem(conversationStorageKey(companyId));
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
  storage: Storage = localStorage,
): void {
  try {
    storage.setItem(conversationStorageKey(companyId), JSON.stringify(conversations));
  } catch {
    // Storage can be unavailable (private mode/quota); the chat still works.
  }
}
