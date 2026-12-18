/** Customer-platform contracts (backend/app/schemas.py). */

export interface CustomerMe {
  customer_id: number;
  email: string;
  full_name: string;
  email_verified: boolean;
  created_at?: string | null;
}

export interface CustomerAuthResponse {
  access_token: string;
  token_type: string;
}

export interface CustomerRegisterResponse {
  message: string;
  email: string;
  verification_required: boolean;
}

export interface CustomerMessageResponse {
  message: string;
}

export interface CompanySummary {
  id: number;
  name: string;
  slug: string;
  tagline?: string | null;
  description?: string | null;
  industry?: string | null;
  founded_year?: number | null;
  is_demo: boolean;
}

export interface CompanyDirectory {
  companies: CompanySummary[];
  demo_data: boolean;
}

export interface CompanyPackage {
  id: number;
  code: string;
  name: string;
  description?: string | null;
  price_cents: number;
  currency: string;
  service_id: number;
  service_name: string;
}

export interface CompanyService {
  id: number;
  code: string;
  name: string;
  description?: string | null;
  category?: string | null;
  packages: CompanyPackage[];
}

export interface CompanyPolicy {
  id: number;
  kind: string;
  title: string;
  content: string;
}

export interface CompanyDetail extends CompanySummary {
  packages: CompanyPackage[];
  services: CompanyService[];
  policies: CompanyPolicy[];
  demo_data: boolean;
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
}

export interface CustomerRelationship {
  id: number;
  company_id: number;
  company_name: string;
  customer_code: string;
  status: string;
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
  customer_code?: string | null;
}

export interface SupportResponse {
  response: string;
  verified: boolean;
  conversation_id: string;
  company_id: number;
  company_name: string;
}

export interface SupportMessage {
  role: string;
  content: string;
  created_at?: string | null;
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
