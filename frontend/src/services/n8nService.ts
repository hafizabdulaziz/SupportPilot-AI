import type { WebhookRequestPayload, WebhookResponsePayload, ClientSupportResponse } from '../types.ts';

export class N8NServiceError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'N8NServiceError';
  }
}

/** Authenticated request function provided by the auth session. */
export type AuthorizedRequest = <T>(path: string, init?: RequestInit) => Promise<T>;

/**
 * Sends a support message through the authenticated FastAPI gateway.
 * The browser never talks to n8n and never holds n8n credentials.
 */
export const sendSupportMessage = async (
  payload: WebhookRequestPayload,
  request: AuthorizedRequest,
): Promise<WebhookResponsePayload> => {
  try {
    const data = await request<ClientSupportResponse>('/api/support/message', {
      method: 'POST',
      body: JSON.stringify(payload),
    });

    return {
      success: data.success ?? true,
      category: data.category || payload.category,
      context_type: data.context_type ?? undefined,
      requires_human_review: data.requires_human_review ?? false,
      response: data.response || 'No response received.',
    };
  } catch (error: unknown) {
    if (error instanceof N8NServiceError) throw error;
    throw new N8NServiceError(
      error instanceof Error
        ? error.message
        : 'Failed to communicate with support gateway. Please check your connection.',
    );
  }
};
