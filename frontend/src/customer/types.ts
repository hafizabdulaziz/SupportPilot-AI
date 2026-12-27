/** Customer-platform contracts (backend/app/schemas.py). */

export type CustomerTheme = 'dark' | 'light';

export interface CustomerMe {
  customer_id: number;
  email: string;
  full_name: string;
  email_verified: boolean;
  email_verified_at?: string | null;
  /** Backend-persisted greeting state: false for a new account, true after a later sign-in. */
  returning_customer: boolean;
  /** Backend-persisted portal theme preference. */
  theme_preference: CustomerTheme;
  /** Persistent database-backed profile avatar (never container disk). */
  has_avatar?: boolean;
  avatar_updated_at?: string | null;
  is_active?: boolean;
  account_status?: string;
  identity?: string;
  created_at?: string | null;
}

export interface CustomerSessionInfo {
  id: number;
  created_at?: string | null;
  current: boolean;
}

export interface CustomerActivityEvent {
  id: string;
  kind: string;
  label: string;
  detail?: string | null;
  created_at: string;
}

export interface CustomerAuthResponse {
  access_token: string;
  token_type: string;
}

export interface CustomerRegisterResponse {
  message: string;
  email: string;
  verification_required: boolean;
  resend_cooldown_seconds?: number | null;
}

export interface CustomerMessageResponse {
  message: string;
  resend_cooldown_seconds?: number | null;
}

export interface CompanySummary {
  id: number;
  name: string;
  slug: string;
  tagline?: string | null;
  description?: string | null;
  industry?: string | null;
  founded_year?: number | null;
  location?: string | null;
  location_status?: 'verified' | 'city_only' | 'not_provided';
  website_url?: string | null;
  website_status?: 'verified' | 'not_provided';
  contact_email?: string | null;
  email_status?: 'verified' | 'not_provided';
  phone?: string | null;
  phone_status?: 'verified' | 'not_provided';
  // Legacy aliases mirror the safe contact values above.
  website?: string | null;
  support_email?: string | null;
  support_phone?: string | null;
  owner_name?: string | null;
  owner_role?: string | null;
  owner_bio?: string | null;
}

export interface CompanyDirectory {
  companies: CompanySummary[];
}

export interface CompanyPackage {
  id: number;
  code: string;
  name: string;
  description?: string | null;
  price_cents: number | null;
  currency: string;
  service_id: number;
  service_name: string;
  features: string[];
  deliverables: string[];
  duration?: string | null;
  revisions?: string | null;
  requirements: string[];
  terms?: string | null;
  pricing_note?: string | null;
  is_quote_based: boolean;
}

export interface CompanyService {
  id: number;
  code: string;
  name: string;
  description?: string | null;
  full_description?: string | null;
  category?: string | null;
  features: string[];
  deliverables: string[];
  duration?: string | null;
  requirements: string[];
  terms?: string | null;
  price_note?: string | null;
  is_quote_based: boolean;
  packages: CompanyPackage[];
}

export interface CompanyPolicy {
  id: number;
  kind: string;
  title: string;
  content: string;
}

export interface CompanyTestimonial {
  id: number;
  author_name: string;
  author_role?: string | null;
  title: string;
  content: string;
  rating?: number | null;
}

export interface CompanyRequirementQuestion {
  key: string;
  label: string;
  prompt: string;
  /** Short example shown inside the answer box. */
  placeholder?: string;
  /** True only for the primary scope question; deadline and notes stay optional. */
  required?: boolean;
  /** Show this question only for matching service categories. */
  categories?: string[];
  /** Show this question only for matching service codes. */
  services?: string[];
}

export interface CompanyDetail extends CompanySummary {
  about?: string | null;
  mission?: string | null;
  vision?: string | null;
  packages: CompanyPackage[];
  services: CompanyService[];
  policies: CompanyPolicy[];
  testimonials: CompanyTestimonial[];
  requirement_questions: CompanyRequirementQuestion[];
}

export interface DiscoveryRecommendation {
  company_id: number;
  company_name: string;
  score: number;
  matched_services: string[];
  matched_packages: string[];
}

export interface DiscoveryResponse {
  answer: string;
  recommendations: DiscoveryRecommendation[];
  model?: string | null;
  latency_ms?: number | null;
}

export interface CustomerRelationship {
  id: number;
  company_id: number;
  company_name: string;
  status: string;
  /** True only after an explicit backend verify-code check (never implied by relationship). */
  code_verified: boolean;
  code_verified_at?: string | null;
  created_at?: string | null;
}

export interface CustomerPurchase {
  id: number;
  purchase_ref: string;
  service_name: string;
  amount_cents: number;
  currency: string;
  status: string;
  details?: string | null;
  purchased_at: string;
}

export interface CustomerRelationshipDetail extends CustomerRelationship {
  purchases: CustomerPurchase[];
}

export interface CodeVerifyResponse {
  verified: boolean;
  company_id: number;
}

export interface SupportResponse {
  response: string;
  verified: boolean;
  conversation_id: string;
  company_id: number;
  company_name: string;
  intent?: string | null;
  order?: CustomerOrder | null;
  model?: string | null;
  latency_ms?: number | null;
  actions?: string[];
}

export interface SupportMessage {
  role: string;
  content: string;
  created_at?: string | null;
  intent?: string | null;
  order_ref?: string | null;
}

export interface CustomerOrderItem {
  id: number;
  service_id?: number | null;
  package_id?: number | null;
  service_name: string;
  package_name?: string | null;
  quantity: number;
  unit_price_cents: number;
  line_total_cents: number;
  currency: string;
  duration?: string | null;
  features: string[];
  deliverables: string[];
  is_quote_based: boolean;
}

export interface CustomerOrderEvent {
  id: number;
  actor_type: string;
  event_type: string;
  from_status?: string | null;
  to_status?: string | null;
  note?: string | null;
  created_at?: string | null;
}

export interface CustomerOrder {
  id: number;
  order_ref: string;
  company_id: number;
  company_name: string;
  status: string;
  currency: string;
  subtotal_cents: number;
  total_cents: number;
  requirements: Record<string, string | number | boolean | string[]>;
  customer_notes?: string | null;
  quotation_ref?: string | null;
  quotation_amount_cents?: number | null;
  quotation_notes?: string | null;
  quotation_sent_at?: string | null;
  payment_status: string;
  submitted_at?: string | null;
  confirmed_at?: string | null;
  cancelled_at?: string | null;
  completed_at?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
  items: CustomerOrderItem[];
  events: CustomerOrderEvent[];
}

export interface CustomerOrderSummary {
  id: number;
  order_ref: string;
  company_id: number;
  company_name: string;
  status: string;
  currency: string;
  total_cents: number;
  quotation_amount_cents?: number | null;
  payment_status: string;
  item_summary: string;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface SupportStreamEvent {
  type: 'meta' | 'delta' | 'done' | 'error';
  content?: string;
  conversation_id?: string;
  intent?: string | null;
  verified?: boolean;
  order?: CustomerOrder | null;
  model?: string | null;
  latency_ms?: number | null;
  actions?: string[];
  code?: string;
  detail?: string;
}

export class CustomerRequestTimeoutError extends Error {
  constructor(message = 'The request took too long. Please try again.') {
    super(message);
    this.name = 'CustomerRequestTimeoutError';
  }
}

export class CustomerRequestAbortedError extends Error {
  constructor(message = 'Request cancelled.') {
    super(message);
    this.name = 'CustomerRequestAbortedError';
  }
}

export type CustomerAuthStatus =
  | 'initializing'
  | 'unauthenticated'
  | 'authenticated';

export interface CustomerAuthState {
  status: CustomerAuthStatus;
  accessToken: string | null;
  me: CustomerMe | null;
  error: string | null;
  isBusy: boolean;
}
