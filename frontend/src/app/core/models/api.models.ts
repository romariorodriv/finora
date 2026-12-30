export interface AccountProfile {userId:number;name:string;email:string;role:'USER'|'ADMIN';}
export interface AuthResponse {
  role?: 'USER'|'ADMIN';
  token: string;
  userId: number;
  name: string;
  email: string;
}

export interface TransactionRequest {
  currency?: string;
  description: string;
  amount: number;
  date: string;
  category: string;
  type: string;
  merchant?: string;
  recurring: boolean;
}

export interface TransactionResponse extends TransactionRequest {
  dateSource?: string;
  categoryId?: number;
  classificationSource?: string;
  reviewStatus?: string;
  id: number;
  userId: number;
  macroCategory?: string;
  source: string;
  externalId?: string;
  createdAt: string;
}

export interface DashboardResponse {
  currency?: string;
  availableCurrencies?: string[];
  month: string;
  expenses: number;
  income: number;
  balance: number;
  expenseCount: number;
  averageTicket: number;
  dailyAverage: number;
  projection: number;
  categories: Record<string, number>;
  macroCategories?: MacroCategorySummary[];
  merchants?: MerchantSummary[];
  insightTitle?: string;
  insightBody?: string;
  daily: Record<string, number>;
  transactions?: TransactionResponse[];
  recurring?: TransactionResponse[];
}

export interface MacroCategorySummary {
  color?: string;
  macroCategory: string;
  label: string;
  total: number;
  percentage: number;
}

export interface MerchantSummary {
  merchant: string;
  label: string;
  total: number;
  percentage: number;
}

export interface SubcategorySummary {
  name: string;
  total: number;
}

export interface CategoryDetailResponse {
  macroCategory: string;
  label: string;
  total: number;
  subcategories: SubcategorySummary[];
  transactions: TransactionResponse[];
}

export interface MerchantDetailResponse {
  merchant: string;
  label: string;
  total: number;
  transactions: TransactionResponse[];
}

export interface FeedbackRequest {
  rating: number;
  understoodSpending: 'YES' | 'PARTIALLY' | 'NO' | '';
  liked?: string;
  improvement?: string;
  wantedFeature?: string;
}

export interface FeedbackResponse extends Omit<FeedbackRequest, 'understoodSpending'> {
  id: number;
  understoodSpending: 'YES' | 'PARTIALLY' | 'NO';
  createdAt: string;
}

export interface GmailStatus {
  initialSyncDays?: number;
  connected: boolean;
  configured: boolean;
  email?: string;
  status: string;
  lastSyncAt?: string;
}

export interface GmailAuthUrl {
  authorizationUrl: string;
  configured: boolean;
}

export interface GmailSyncResponse {
  runId?: string;
  status: 'NOT_STARTED'|'PENDING'|'IMPORTING'|'COMPLETED'|'PARTIAL'|'ERROR'|'CANCELLED';
  periodFrom?: string; periodUntil?: string;
  startedAt?: string; completedAt?: string; updatedAt?: string; nextAttemptAt?: string;
  messagesFound: number; messagesProcessed: number; transactionsCreated: number;
  duplicatesSkipped: number; reviewRequired: number; unsupported: number; rejected: number; failed: number;
  retryCount: number; errorCode?: string; message: string; stale: boolean; hasMorePages: boolean;
}
export interface GmailReviewPage {
  items: {id: number; subject: string; status: string; receivedAt?: string; reason?: string}[];
  total: number; page: number; totalPages: number;
}

export interface AssistantAnswer {
  answer: string;
  suggestions: string[];
  mode: string;
}


export interface CreditObjective {amount: number; term_months: number; fresh?: boolean;}
export interface CreditCandidate {domain: string; title: string; url: string;}
export interface CreditSearchResult {
  research_id?: string | null;
  status: string; candidates: CreditCandidate[]; search_id: string | null;
  discovery_source?: 'MEMORY' | 'WEB_SEARCH';
  api_requests: number; total_tokens: number | null; submitted: false;
}
export interface CreditField {field_id: number; kind: string; label: string; requiredness: string; options?: string[];}
export interface CreditRequirements {
  missing_data: CreditField[]; available_data: CreditField[]; consents_to_review: CreditField[];
  manual_review: CreditField[]; ignored_marketing: CreditField[];
}
export interface CreditInspection {
  status: string; source: string | null; requirements: CreditRequirements | null;
  attempts: {url: string; status: string}[]; pages_attempted: number;
  fill_test?: {status: string; filled_fields: {field_id: number; kind: string; verified: boolean}[]; network_frozen: boolean} | null;
  api_requests: number; total_tokens: number | null; submitted: false;
}
export interface CreditDemo {
  status: string; fixture_submitted: boolean; submitted: false; synthetic_data: true;
  filled_fields: {field_id: number; kind: string; verified: boolean}[];
  review_fields: CreditField[]; api_requests: number; total_tokens: number | null;
}


export const ratingReasons = {
  found:'Encontré la información que necesitaba',
  incomplete:'La información estaba incompleta',
  irrelevant:'Las alternativas no eran relevantes',
  slow:'La búsqueda tardó demasiado',
  different:'Esperaba otro resultado',
  incorrect:'Resultado incorrecto',
  other:'Otro motivo'
};
export interface ResearchSummary {
  total:number; failed:number; positive:number; negative:number; average_ms:number|null;
}
export interface ResearchMetrics {
  summary:ResearchSummary;
  days:(ResearchSummary & {day:string})[];
  reasons:{reason:string; hits:number}[];
  events:{event:string; hits:number}[];
}


export type PilotProduct = 'credit' | 'fx' | 'home';
export interface PilotEvent {
  product: PilotProduct; utm_source: string; utm_medium: string; utm_campaign: string;
  event: string; hits: number;
}
export interface PilotFeedback {
  created_at: string; product: PilotProduct; utm_source: string; utm_medium: string;
  utm_campaign: string; utm_content: string; helpful: boolean; reason: string|null; comment: string|null;
}
export interface PilotReport {
  start: string; end: string; events: PilotEvent[]; feedback: PilotFeedback[];
  has_more_feedback: boolean; options: {utm_source:string;utm_campaign:string}[];
}
export interface AdminUsers {
  total: number; users: {email:string;role:string;created_at:string}[]; has_more:boolean;
}
export interface AdminCreditFeedback {
  start:string; end:string;
  feedback:{created_at:string;helpful:boolean;reason:string|null;comment:string|null}[];
  has_more:boolean;
}
