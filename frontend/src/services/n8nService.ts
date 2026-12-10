import { WebhookRequestPayload, WebhookResponsePayload } from '../types';

export class N8NServiceError extends Error {
  constructor(message: string, public isConfigError: boolean = false) {
    super(message);
    this.name = 'N8NServiceError';
  }
}

export const sendSupportMessage = async (payload: WebhookRequestPayload): Promise<WebhookResponsePayload> => {
  const webhookUrl = import.meta.env.VITE_N8N_WEBHOOK_URL;

  if (!webhookUrl || webhookUrl.trim() === '' || webhookUrl.includes('your-n8n-webhook-url')) {
    throw new N8NServiceError(
      'Development Configuration Notice: VITE_N8N_WEBHOOK_URL is not configured. Please set a valid n8n webhook URL in your frontend/.env file to connect to your workflow.',
      true
    );
  }

  try {
    const response = await fetch(webhookUrl, {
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
    
    // Adaptable response parsing to handle various n8n webhook output structures
    let parsedResponse: WebhookResponsePayload = {
      success: true,
      category: data.category || payload.category,
      context_type: data.context_type || data.contextType,
      context: data.context || {},
      assistant_instructions: data.assistant_instructions || data.assistantInstructions,
      requires_human_review: data.requires_human_review || data.requiresHumanReview || false,
      response: data.response || data.output || data.message || (typeof data === 'string' ? data : JSON.stringify(data)),
    };

    return parsedResponse;
  } catch (error: any) {
    if (error instanceof N8NServiceError) {
      throw error;
    }
    throw new N8NServiceError(
      error.message || 'Failed to communicate with n8n webhook. Please check your network connection and webhook URL.'
    );
  }
};
