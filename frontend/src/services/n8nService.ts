import { WebhookRequestPayload, WebhookResponsePayload } from '../types';

export class N8NServiceError extends Error {
  constructor(message: string, public isConfigError: boolean = false) {
    super(message);
    this.name = 'N8NServiceError';
  }
}

export const sendSupportMessage = async (payload: WebhookRequestPayload): Promise<WebhookResponsePayload> => {
  const apiBaseUrl = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000';
  const endpoint = `${apiBaseUrl.replace(/\/$/, '')}/api/support/message`;

  try {
    const response = await fetch(endpoint, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Accept': 'application/json',
      },
      body: JSON.stringify(payload),
    });

    if (!response.ok) {
      throw new Error(`Server responded with status ${response.status}: ${response.statusText}`);
    }

    const data = await response.json();
    
    let parsedResponse: WebhookResponsePayload = {
      success: data.success ?? true,
      category: data.category || payload.category,
      context_type: data.context_type || data.contextType,
      context: data.context || {},
      assistant_instructions: data.assistant_instructions || data.assistantInstructions,
      requires_human_review: data.requires_human_review || data.requiresHumanReview || false,
      response: data.response || data.output || data.message || 'No response received.',
    };

    return parsedResponse;
  } catch (error: any) {
    if (error instanceof N8NServiceError) {
      throw error;
    }
    throw new N8NServiceError(
      error.message || 'Failed to communicate with support gateway. Please check your connection.'
    );
  }
};
