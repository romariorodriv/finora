import { Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { map, Observable } from 'rxjs';
import { normalizeDashboard } from '../dashboard.utils';
import { environment } from '../../../environments/environment';
import {
  AssistantAnswer, ResearchMetrics, PilotReport, AdminUsers, AdminCreditFeedback,
  CreditObjective, CreditSearchResult, CreditInspection, CreditDemo,
  CategoryDetailResponse,
  DashboardResponse,
  FeedbackRequest,
  FeedbackResponse,
  GmailAuthUrl,
  GmailStatus,
  GmailSyncResponse,
  MerchantDetailResponse,
  TransactionRequest,
  TransactionResponse
} from '../models/api.models';

@Injectable({ providedIn: 'root' })
export class ApiService {
  private dashboardCurrency = '';
  private readonly baseUrl = environment.apiBaseUrl;

  constructor(private readonly http: HttpClient) {}

  rateCredit(research_id:string, helpful:boolean, reason:string|null, comment:string) {
    return this.http.post<void>(this.baseUrl + '/credit/feedback', {research_id, helpful, reason, comment});
  }

  creditMetrics() {
    return this.http.get<ResearchMetrics>(this.baseUrl + '/credit/metrics');
  }

  adminPilot(params: Record<string,string>) {
    return this.http.get<PilotReport>(this.baseUrl + '/admin/pilot', {params});
  }

  adminCreditFeedback(offset = 0) {
    return this.http.get<AdminCreditFeedback>(this.baseUrl + '/admin/credit-feedback', {params:{offset}});
  }

  adminUsers(offset = 0) {
    return this.http.get<AdminUsers>(this.baseUrl + '/admin/users', {params: {offset}});
  }

  searchCredit(body: CreditObjective): Observable<CreditSearchResult> {
    return this.http.post<CreditSearchResult>(this.baseUrl + '/credit/search', body);
  }

  inspectCredit(search_id: string, fill_test = false): Observable<CreditInspection> {
    return this.http.post<CreditInspection>(this.baseUrl + '/credit/inspect', {search_id, confirmed: true, fill_test});
  }

  demoCredit(body: CreditObjective): Observable<CreditDemo> {
    return this.http.post<CreditDemo>(this.baseUrl + '/credit/demo', {...body, confirmed: true});
  }

  categories(): Observable<string[]> {
    return this.http.get<string[]>(`${this.baseUrl}/categories`);
  }

  dashboard(currency?:string): Observable<DashboardResponse> {
    return this.http.get<DashboardResponse>(`${this.baseUrl}/dashboard`,{params:currency?{currency}:{}}).pipe(map(response=>{
      this.dashboardCurrency=response.currency||'';return normalizeDashboard(response);
    }));
  }

  categoryDetail(macroCategory: string): Observable<CategoryDetailResponse> {
    return this.http.get<CategoryDetailResponse>(`${this.baseUrl}/dashboard/categories/${macroCategory}`,{params:this.dashboardCurrency?{currency:this.dashboardCurrency}:{}}).pipe(
      map(detail => ({
        ...detail,
        total: Number(detail.total),
        subcategories: (detail.subcategories ?? []).map(item => ({ ...item, total: Number(item.total) })),
        transactions: detail.transactions ?? []
      }))
    );
  }

  merchantDetail(merchant: string): Observable<MerchantDetailResponse> {
    return this.http.get<MerchantDetailResponse>(`${this.baseUrl}/dashboard/merchants/${encodeURIComponent(merchant)}`,{params:this.dashboardCurrency?{currency:this.dashboardCurrency}:{}}).pipe(
      map(detail => ({
        ...detail,
        total: Number(detail.total),
        transactions: detail.transactions ?? []
      }))
    );
  }

  transactionHistory(filters: {search: string; from: string; to: string; category: string; type: string; currency: string}, page: number, size: number): Observable<{items: TransactionResponse[]; total: number; page: number; totalPages: number}> {
    const params: Record<string,string> = {page: String(page),size: String(size)};
    for (const [key,value] of Object.entries(filters)) if(value) params[key] = value;
    return this.http.get<{items: TransactionResponse[]; total: number; page: number; totalPages: number}>(`${this.baseUrl}/transactions/history`,{params});
  }

  transactions(): Observable<TransactionResponse[]> {
    return this.http.get<TransactionResponse[]>(`${this.baseUrl}/transactions`);
  }

  createTransaction(request: TransactionRequest): Observable<TransactionResponse> {
    return this.http.post<TransactionResponse>(`${this.baseUrl}/transactions`, request);
  }

  updateTransaction(id: number, request: TransactionRequest): Observable<TransactionResponse> {
    return this.http.put<TransactionResponse>(`${this.baseUrl}/transactions/${id}`, request);
  }

  deleteTransaction(id: number): Observable<void> {
    return this.http.delete<void>(`${this.baseUrl}/transactions/${id}`);
  }

  importBankEmail(sender: string, content: string, date: string) {
    return this.http.post<{ transaction: TransactionResponse; confidence: number; method: string }>(
      `${this.baseUrl}/import/bank-email`,
      { sender, subject: `Notificación bancaria ${Date.now()}`, content, date }
    );
  }

  askAssistant(message: string, currency?: string): Observable<AssistantAnswer> {
    return this.http.post<AssistantAnswer>(`${this.baseUrl}/assistant`, { message, currency });
  }

  sendFeedback(request: FeedbackRequest): Observable<FeedbackResponse> {
    return this.http.post<FeedbackResponse>(`${this.baseUrl}/feedback`, request);
  }

  gmailStatus(): Observable<GmailStatus> {
    return this.http.get<GmailStatus>(`${this.baseUrl}/integrations/gmail/status`);
  }

  gmailAuthorizationUrl(): Observable<GmailAuthUrl> {
    return this.http.get<GmailAuthUrl>(`${this.baseUrl}/integrations/gmail/authorization-url`);
  }

  gmailSync(): Observable<GmailSyncResponse> {
    return this.http.post<GmailSyncResponse>(`${this.baseUrl}/integrations/gmail/sync`, {});
  }

  gmailSyncStatus(): Observable<GmailSyncResponse> {
    return this.http.get<GmailSyncResponse>(this.baseUrl + '/integrations/gmail/sync/status');
  }
  gmailReview(page=0) {
    return this.http.get<import('../models/api.models').GmailReviewPage>(this.baseUrl + '/integrations/gmail/review', {params: {page}});
  }
  requestDataDeletion() {
    return this.http.post<{status:string;message:string}>(this.baseUrl + '/account/deletion-request', {confirmed:true, confirmationText:'ELIMINAR'});
  }
  gmailDisconnect(): Observable<void> {
    return this.http.delete<void>(`${this.baseUrl}/integrations/gmail`);
  }
}

