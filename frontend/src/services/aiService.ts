import type { AIProviderStatus } from '../types.ts';
import type { AuthorizedRequest } from './n8nService.ts';

export class AIServiceError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'AIServiceError';
  }
}

/**
 * Safe LLM provider status from the backend. The browser never contacts
 * Ollama and never receives its URL or configuration.
 */
export async function getAIStatus(request: AuthorizedRequest): Promise<AIProviderStatus> {
  try {
    return await request<AIProviderStatus>('/api/ai/status', { method: 'GET' });
  } catch (error: unknown) {
    if (error instanceof Error && error.message) throw new AIServiceError(error.message);
    throw new AIServiceError('Could not load AI provider status.');
  }
}
