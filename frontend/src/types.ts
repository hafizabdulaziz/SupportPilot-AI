export interface Message {
  id: string;
  sender: 'user' | 'assistant';
  text: string;
  timestamp: Date;
  status?: 'sending' | 'sent' | 'error';
  category?: string;
  contextType?: string;
  context?: Record<string, any>;
  requiresHumanReview?: boolean;
}

export interface Conversation {
  id: string;
  title: string;
  messages: Message[];
  updatedAt: Date;
  customerId?: string;
  orderId?: string;
}

export interface WebhookRequestPayload {
  category: string;
  customer_message: string;
  customer_id?: string;
  order_id?: string;
}

export interface WebhookResponsePayload {
  success?: boolean;
  category?: string;
  context_type?: string;
  context?: Record<string, any>;
  assistant_instructions?: string;
  requires_human_review?: boolean;
  response?: string; // Fallback text property if webhook returns direct text
  message?: string;
}
