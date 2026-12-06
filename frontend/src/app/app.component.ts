import { DebtAgentComponent } from './agents/debt-agent.component';
import { ViewChild } from '@angular/core';
import { CreditAgentComponent } from './agents/credit-agent.component';
import { Router, RouterOutlet, NavigationEnd } from '@angular/router';
import { LandingComponent } from './landing/landing.component';
import { IconComponent } from './shared/icon.component';
import { FocusTrapDirective } from './shared/focus-trap.directive';
import { CommonModule } from '@angular/common';
import { Component, HostListener, OnInit, OnDestroy } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { finalize, Subscription, timer } from 'rxjs';
import { ApiService } from './core/services/api.service';
import { AuthService } from './core/services/auth.service';
import {
  calculateDailySpending,
  calculateMerchantDistribution,
  calculateMacroCategoryDistribution,
  CategorySpendingPoint,
  DailySpendingPoint,
  generateFinancialInsight
} from './core/dashboard.utils';
import {
  CategoryDetailResponse,
  DashboardResponse,
  FeedbackRequest,
  GmailStatus,
  GmailSyncResponse,
  MerchantDetailResponse,
  TransactionRequest,
  TransactionResponse
} from './core/models/api.models';

@Component({
  selector: 'app-root',
  imports: [CommonModule, FormsModule, IconComponent, FocusTrapDirective, LandingComponent, RouterOutlet, CreditAgentComponent, DebtAgentComponent],
  templateUrl: './app.component.html',
  styleUrls: ['./dashboard/dashboard.styles.css', './app.component.css', './agents/agent-workspace.styles.css', './dashboard/dashboard-theme.css']
})
export class AppComponent implements OnInit, OnDestroy {
  view: 'dashboard' | 'movements' | 'import' | 'feedback' | 'admin' | 'credit' | 'debt' | 'agents' | 'ai' | 'activity' | 'goals' | 'privacy' = 'dashboard';
  readonly futureAgents: {name:string;icon:import('./shared/icon.component').IconName;description:string}[] = [
    {name:'Sarela Housing',icon:'home',description:'Investiga alternativas de vivienda.'},
    {name:'Sarela Savings',icon:'calendar',description:'Organiza tus metas de ahorro.'},
    {name:'Sarela Invest',icon:'trend',description:'Investiga información de inversiones.'}
  ];
  dashboardLoading = false;
  dashboardError = '';
  transactionsLoading = false;
  movementTotal = 0;
  movementEditorOpen = false;
  movementMoreFiltersOpen = false;
  movementError = '';
  private movementsRequest?: Subscription;
  selectedCurrency = '';
  private routeSubscription?: Subscription;
  publicView: 'landing' | 'access' = 'landing';
  authSubmitting = false;
  savingTransaction = false;
  deletingTransactionIds = new Set<number>();
  authMode: 'login' | 'register' = 'login';
  linkRequired = false;
  linkPassword = '';
  // Temporary frontend rollout gate; backend availability is still required when enabled.
  readonly gmailRolloutEnabled = false;
  // Keep unfinished products in the codebase but out of the current Credit-only release.
  readonly otherProductsEnabled = false;
  get gmailEnabled(): boolean { return this.gmailRolloutEnabled && !!this.gmail && this.gmail.status !== 'DISABLED'; }
  gmailConsentOpen = false;
  gmailConsentLoading = false;
  gmailJobError = '';
  gmailReview?: import('./core/models/api.models').GmailReviewPage;
  deletionMessage = '';
  deletingAccount = false;
  private gmailPoll?: Subscription;
  private onboardingRequested = false;
  private autoOpenSummary = false;
  private pendingGmailResult: string | null = null;
  txForm: TransactionRequest = this.emptyTransaction();
  editingId: number | null = null;
  feedbackForm: FeedbackRequest = this.emptyFeedback();
  feedbackSubmitting = false;
  feedbackSubmitted = false;
  feedbackError = '';
  dashboard?: DashboardResponse;
  transactions: TransactionResponse[] = [];
  categories: string[] = [];
  gmail?: GmailStatus;
  syncResult?: GmailSyncResponse;
  error = '';
  toast = '';
  syncingGmail = false;
  gmailUpdateStatus = '';
  selectedCategory?: CategoryDetailResponse;
  selectedMerchant?: MerchantDetailResponse;
  loadingCategory = false;
  loadingMerchant = false;
  movementFilters = {
    search: '',
    from: '',
    to: '',
    category: '',
    type: '',
    currency: ''
  };
  movementPage = 1;
  readonly movementPageSize = 12;
  private readonly chartColors = ['#0f3d30', '#2f7d62', '#6fc39b', '#b6d7c4', '#dfe8e2'];
  private readonly merchantColors = ['#173c34', '#5f927d', '#9ec7b2', '#d3e2d9', '#eef2ef', '#c8d4cc'];

  constructor(public readonly auth: AuthService, private readonly api: ApiService, private readonly router: Router) {
    this.routeSubscription=router.events.subscribe(event=>{if(event instanceof NavigationEnd){if(event.urlAfterRedirects.startsWith('/admin'))this.view='admin';else if(this.view==='admin')this.view='dashboard';if(!this.auth.user)this.syncPublicView();}});
  }

  ngOnInit(): void {
    this.syncPublicView();
    const params = new URLSearchParams(location.search);
    if (params.get('accountDeleted') === '1') this.showToast('Cuenta eliminada. Puedes volver a registrarte con Google cuando quieras.');
    params.delete('accountDeleted');
    const authResult = params.get('auth');
    const gmailResult = params.get('gmail');
    this.linkRequired = authResult === 'link_required';
    this.onboardingRequested = authResult === 'connected';
    this.autoOpenSummary = gmailResult === 'connected';
    if (this.linkRequired || authResult === 'failed' || authResult === 'cancelled') this.publicView = 'access';
    if (authResult === 'failed') this.error = 'No pudimos verificar el acceso con Google. Intenta nuevamente.';
    if (authResult === 'cancelled') this.error = 'No autorizaste el acceso. Puedes intentarlo cuando quieras.';
    if (location.pathname === '/admin') this.view = 'admin';
    if (this.gmailRolloutEnabled && gmailResult) {
      // Defer presentation until the server confirms availability.
      this.pendingGmailResult = gmailResult;
    }
    params.delete('auth'); params.delete('gmail');
    history.replaceState({}, '', location.pathname + (params.toString() ? '?' + params.toString() : '') + location.hash);
    if (this.auth.user) this.loadApp();
    else if (!this.linkRequired) this.auth.restoreSession().subscribe({
      next: profile => { if (profile) this.loadApp(); },
      // A public landing must remain available even when the API cannot check the session.
      error: () => { this.error = 'No pudimos comprobar tu sesión. Revisa la conexión e intenta nuevamente.'; }
    });
  }

  ngOnDestroy(): void { this.movementsRequest?.unsubscribe(); this.gmailPoll?.unsubscribe(); this.routeSubscription?.unsubscribe(); }

  continueWithGoogle(): void {
    if (this.authSubmitting) return;
    this.authSubmitting = true; this.error = '';
    this.auth.googleStart().pipe(finalize(() => this.authSubmitting = false)).subscribe({
      next: result => location.assign(result.authorizationUrl),
      error: error => this.error = this.message(error)
    });
  }

  linkGoogleAccount(): void {
    if (this.authSubmitting || !this.linkPassword) return;
    this.authSubmitting = true; this.error = '';
    this.auth.linkGoogle(this.linkPassword).pipe(finalize(() => { this.authSubmitting = false; this.linkPassword = ''; })).subscribe({
      next: () => this.auth.refreshCurrent().subscribe({
        next: () => { this.linkRequired = false; this.onboardingRequested = true; this.loadApp(); },
        error: error => this.error = this.message(error)
      }),
      error: error => this.error = this.message(error)
    });
  }

  openAccess(mode: 'login' | 'register'): void {
    this.authMode = mode;
    this.publicView = 'access';
    this.error = '';
    history.replaceState({}, '', location.pathname + location.search + (mode === 'register' ? '#registro' : '#acceso'));
    window.scrollTo({top: 0, behavior: 'instant'});
  }

  returnToLanding(): void {
    this.publicView = 'landing';
    this.error = '';
    history.replaceState({}, '', location.pathname + location.search);
    window.scrollTo({top: 0, behavior: 'instant'});
  }

  @HostListener('window:hashchange')
  syncPublicView(): void {
    if (this.auth.user) return;
    const hash = location.hash;
    this.publicView = hash === '#acceso' || hash === '#registro' ? 'access' : 'landing';
    if (this.publicView === 'access') this.authMode = hash === '#registro' ? 'register' : 'login';
  }

  logout(): void {
    this.auth.logout().subscribe({
      next: () => {
        this.gmailPoll?.unsubscribe();
        this.movementsRequest?.unsubscribe(); this.movementTotal = 0; this.movementError = ''; this.resetMovementFilters(false);
        this.selectedCurrency = ''; this.dashboard = undefined; this.transactions = [];
        this.selectedCategory = undefined; this.selectedMerchant = undefined;
        this.gmail = undefined; this.syncResult = undefined;
        void this.router.navigateByUrl('/');
        this.returnToLanding(); this.view = 'dashboard';
      },
      error: error => this.showToast('No se pudo cerrar la sesión: ' + this.message(error))
    });
  }

  openAdmin(): void { void this.router.navigateByUrl('/admin'); }

  @ViewChild(CreditAgentComponent) creditAgent?: CreditAgentComponent;
  goalDraft='';
  goalHint='';
  routeGoal():void {
    const message=this.goalDraft.trim();
    if(!message)return;
    const debt=/deud|cuota|refinanci|moros|consolid/i.test(message);
    const credit=/pr[eé]stamo|cr[eé]dito|financiamiento|dinero/i.test(message);
    if(debt){this.go('debt');this.goalDraft='';this.goalHint='';}
    else if(credit){this.go('credit');if(this.creditAgent&&!this.creditAgent.job&&!this.creditAgent.busy&&!this.creditAgent.chatting){this.creditAgent.draft=message;this.creditAgent.send();}this.goalDraft='';this.goalHint='';}
    else {this.goalHint='¿Quieres buscar un crédito o organizar tus deudas? Elige una opción.';}
  }
  go(view: typeof this.view): void {
    if (view === 'import' && !this.gmailEnabled) return;
    if (!this.otherProductsEnabled && (view === 'movements' || view === 'agents' || view === 'ai' || view === 'goals')) view = 'credit';
    if (this.router.url.startsWith('/admin')) void this.router.navigateByUrl('/');
    this.view = view;
    if (view === 'movements') {
      this.loadTransactions();
    }
    if (view === 'import') {
      this.loadGmail();
    }
    if (view === 'feedback') {
      this.feedbackError = '';
    }
  }

  saveTransaction(): void {
    if (this.savingTransaction) return;
    this.savingTransaction = true;
    const action = this.editingId
      ? this.api.updateTransaction(this.editingId, this.txForm)
      : this.api.createTransaction(this.txForm);
    action.pipe(finalize(() => this.savingTransaction = false)).subscribe({
      next: () => {
        this.showToast(this.editingId ? 'Movimiento actualizado' : 'Movimiento guardado');
        this.cancelEdit();
        this.movementEditorOpen = false;
        this.loadDashboard();
        this.loadTransactions();
      },
      error: e => this.showToast(this.message(e))
    });
  }

  editTransaction(tx: TransactionResponse): void {
    this.movementEditorOpen = true;
    this.editingId = tx.id;
    this.txForm = {
      description: tx.description,
      amount: Number(tx.amount),
      date: tx.date,
      category: tx.category,
      type: tx.type,
      merchant: tx.merchant || tx.description,
      recurring: tx.recurring
    };
  }

  deleteTransaction(id: number): void {
    if (this.deletingTransactionIds.has(id)) return;
    this.deletingTransactionIds.add(id);
    this.api.deleteTransaction(id).pipe(finalize(() => this.deletingTransactionIds.delete(id))).subscribe({
      next: () => {
        this.showToast('Movimiento eliminado');
        this.loadDashboard();
        this.loadTransactions();
      },
      error: e => this.showToast(this.message(e))
    });
  }

  cancelEdit(): void {
    this.editingId = null;
    this.txForm = this.emptyTransaction();
  }

  connectGmail(): void { if (this.gmailEnabled) this.gmailConsentOpen = true; }

  dismissGmailConsent(): void {
    this.gmailConsentOpen = false;
    if (this.auth.user?.userId) localStorage.setItem(`sarela:gmail-onboarding-dismissed:${this.auth.user.userId}`, '1');
  }

  authorizeGmail(): void {
    if (!this.gmailEnabled || this.gmailConsentLoading) return;
    this.gmailConsentLoading = true;
    this.api.gmailAuthorizationUrl().pipe(finalize(() => this.gmailConsentLoading = false)).subscribe({
      next: r => location.assign(r.authorizationUrl),
      error: e => this.showToast(this.message(e))
    });
  }

  syncGmail(): void {
    if (!this.gmailEnabled || this.syncingGmail || this.importActive()) {
      return;
    }
    this.syncingGmail = true;
    this.gmailUpdateStatus = 'Actualizando tus movimientos...';
    this.api.gmailSync().pipe(finalize(() => this.syncingGmail = false)).subscribe({
      next: job => {
        this.syncResult = job;
        this.gmailUpdateStatus = job.message;
        this.gmailConsentOpen = false;
        this.loadGmailJob();
      },
      error: e => {
        if (e?.error?.code === 'GMAIL_RECONNECT_REQUIRED') {
          this.gmailUpdateStatus = 'Vuelve a conectar Gmail para continuar.';
          if (this.gmail) this.gmail = {...this.gmail, connected: false, status: 'REAUTHORIZATION_REQUIRED'};
          this.loadGmail();
        } else {
          this.gmailUpdateStatus = this.message(e);
        }
        this.showToast(this.message(e));
      }
    });
  }

  disconnectGmail(): void {
    this.api.gmailDisconnect().subscribe({
      next: () => {
        this.showToast('Gmail desconectado');
        this.loadGmail();
      },
      error: e => this.showToast(this.message(e))
    });
  }

  submitFeedback(): void {
    this.feedbackError = '';
    if (!this.feedbackForm.rating || this.feedbackForm.rating < 1 || this.feedbackForm.rating > 5) {
      this.feedbackError = 'Elige una calificacion del 1 al 5.';
      return;
    }
    if (!this.feedbackForm.understoodSpending) {
      this.feedbackError = 'Cuéntanos si Sarela te ayudó a entender tus gastos.';
      return;
    }
    this.feedbackSubmitting = true;
    this.api.sendFeedback(this.feedbackForm).pipe(finalize(() => this.feedbackSubmitting = false)).subscribe({
      next: () => {
        this.feedbackSubmitted = true;
        this.feedbackForm = this.emptyFeedback();
        this.showToast('Gracias por tu opinion');
      },
      error: e => this.feedbackError = this.message(e)
    });
  }

  money(value: number | string | undefined, currency?: string): string {
    const unit=currency||this.dashboard?.currency||'PEN';
    const amount=Number(value||0);
    if(unit==='UNK')return `${amount.toLocaleString('es-PE',{minimumFractionDigits:2,maximumFractionDigits:2})} (moneda no registrada)`;
    if(unit==='PEN')return `S/ ${amount.toLocaleString('es-PE',{minimumFractionDigits:2,maximumFractionDigits:2})}`;
    try{return new Intl.NumberFormat('es-PE',{style:'currency',currency:unit}).format(amount);}catch{return `${amount} ${unit}`;}
  }

  hasDailySpending(): boolean {
    return Boolean(this.dashboard && this.dashboard.expenses > 0 && Object.keys(this.dashboard.daily).length > 0);
  }

  dailyPoints(): DailySpendingPoint[] {
    return calculateDailySpending(this.dashboard?.daily ?? {}, 30);
  }

  linePoints(): string {
    const points = this.dailyPoints();
    if (!points.length) {
      return '';
    }
    const max = Math.max(...points.map(point => point.value), 1);
    return points.map((point, index) => {
      const x = points.length === 1 ? 50 : (index / (points.length - 1)) * 100;
      const y = 100 - (point.value / max) * 82 - 8;
      return `${x},${y}`;
    }).join(' ');
  }

  trackSpendingPoint(index: number, item: CategorySpendingPoint): string {
    return item.macroCategory || item.merchant || item.name;
  }

  categoryDistribution(): CategorySpendingPoint[] {
    return calculateMacroCategoryDistribution(this.dashboard?.macroCategories, this.chartColors);
  }

  merchantDistribution(): CategorySpendingPoint[] {
    return calculateMerchantDistribution(this.dashboard?.merchants, this.merchantColors);
  }

  donutStyle(items: CategorySpendingPoint[]): Record<string, string> {
    if (!items.length) {
      return {};
    }
    let cursor = 0;
    const stops = items.map(item => {
      const start = cursor;
      cursor += item.percentage;
      return `${item.color} ${start}% ${cursor}%`;
    });
    return { background: `conic-gradient(${stops.join(', ')})` };
  }

  financialInsightTitle(): string {
    return this.dashboard?.insightTitle || 'Una senal para este mes';
  }

  financialInsight(): string {
    return this.dashboard?.insightBody || generateFinancialInsight(this.categoryDistribution(), this.dashboard?.expenses ?? 0);
  }

  openCategory(item: CategorySpendingPoint): void {
    if (!item.macroCategory) {
      return;
    }
    this.loadingCategory = true;
    this.api.categoryDetail(item.macroCategory).pipe(finalize(() => this.loadingCategory = false)).subscribe({
      next: detail => this.selectedCategory = detail,
      error: e => this.showToast(this.message(e))
    });
  }

  openMerchant(item: CategorySpendingPoint): void {
    if (!item.merchant || item.merchant === '__OTHER_MERCHANTS__') {
      return;
    }
    this.loadingMerchant = true;
    this.api.merchantDetail(item.merchant).pipe(finalize(() => this.loadingMerchant = false)).subscribe({
      next: detail => this.selectedMerchant = detail,
      error: e => this.showToast(this.message(e))
    });
  }

  closeCategory(): void {
    this.selectedCategory = undefined;
  }

  closeMerchant(): void {
    this.selectedMerchant = undefined;
  }

  closeDrawer(): void {
    this.selectedCategory = undefined;
    this.selectedMerchant = undefined;
  }

  @HostListener('document:keydown.escape')
  onEscape(): void {
    this.closeDrawer();
  }

  averageTicket(): number {
    return this.dashboard?.averageTicket ?? 0;
  }

  pagedTransactions(): TransactionResponse[] { return this.transactions; }

  movementTotalPages(): number {
    return Math.max(1, Math.ceil(this.movementTotal / this.movementPageSize));
  }

  updateMovementFilters(): void {
    this.movementPage = 1;
    this.loadTransactions();
  }

  resetMovementFilters(reload = true): void {
    this.movementFilters = { search: '', from: '', to: '', category: '', type: '', currency: '' };
    this.movementPage = 1;
    if(reload) this.loadTransactions();
  }

  hasMovementFilters(): boolean { return Object.values(this.movementFilters).some(Boolean); }
  selectMovementType(type: string): void {
    this.movementFilters.type = type;
    this.updateMovementFilters();
  }
  openMovementEditor(): void {
    this.cancelEdit();
    this.movementEditorOpen = true;
  }
  closeMovementEditor(): void {
    this.cancelEdit();
    this.movementEditorOpen = false;
  }
  movementMerchantInitial(tx: TransactionResponse): string {
    return (this.movementTitle(tx).trim().charAt(0) || 'S').toLocaleUpperCase('es-PE');
  }

  previousMovementPage(): void {
    this.movementPage = Math.max(1, this.movementPage - 1);
    this.loadTransactions();
  }

  nextMovementPage(): void {
    this.movementPage = Math.min(this.movementTotalPages(), this.movementPage + 1);
    this.loadTransactions();
  }

  movementTitle(tx: TransactionResponse): string {
    return tx.merchant?.trim() || tx.description;
  }

  movementDate(date: string): string {
    return new Intl.DateTimeFormat('es-PE', { day: 'numeric', month: 'short' })
      .format(new Date(`${date}T12:00:00`));
  }

  lastSyncLabel(): string {
    if (!this.gmail?.lastSyncAt) {
      return 'Aun no has actualizado tus movimientos';
    }
    const syncDate = new Date(this.gmail.lastSyncAt);
    const today = new Date();
    if (syncDate.toDateString() === today.toDateString()) {
      return `Hoy, ${new Intl.DateTimeFormat('es-PE', { timeStyle: 'short' }).format(syncDate)}`;
    }
    return new Intl.DateTimeFormat('es-PE', {
      dateStyle: 'medium',
      timeStyle: 'short'
    }).format(new Date(this.gmail.lastSyncAt));
  }

  monthLabel(): string {
    const month = this.dashboard?.month;
    if (!month || !/^\d{4}-\d{2}$/.test(month)) return 'Este mes';
    return new Intl.DateTimeFormat('es-PE', { month: 'long', year: 'numeric' }).format(new Date(`${month}-15T12:00:00`));
  }

  private loadApp(): void {
    this.auth.refreshCurrent().subscribe({next:()=>{if(new URLSearchParams(location.search).get('returnUrl')==='/admin'&&this.auth.isAdmin)void this.router.navigateByUrl('/admin');},error:()=>{}});
    history.replaceState({}, '', location.pathname + location.search);
    if (this.otherProductsEnabled) {
      this.loadDashboard();
      this.loadCategories();
    }
    this.loadGmail();
  }

  loadDashboard(): void {
    this.dashboardLoading = true;
    this.dashboardError = '';
    this.api.dashboard(this.selectedCurrency||undefined).pipe(finalize(() => this.dashboardLoading = false)).subscribe({
      next: d => {this.dashboard = d;this.selectedCurrency=d.currency||'';},
      error: e => this.dashboardError = this.message(e)
    });
  }

  loadTransactions(): void {
    this.movementsRequest?.unsubscribe();
    this.movementError = '';
    this.transactions = [];
    this.movementTotal = 0;
    if(this.movementFilters.from && this.movementFilters.to && this.movementFilters.from > this.movementFilters.to) {
      this.movementError = 'La fecha inicial no puede ser posterior a la fecha final.';
      return;
    }
    this.transactionsLoading = true;
    this.movementsRequest = this.api.transactionHistory(this.movementFilters, this.movementPage - 1, this.movementPageSize)
      .pipe(finalize(() => this.transactionsLoading = false)).subscribe({
        next: result => {
          this.movementTotal = result.total;
          if(this.movementPage > this.movementTotalPages()) {
            this.movementPage = this.movementTotalPages(); this.loadTransactions(); return;
          }
          this.transactions = result.items;
        },
        error: e => this.movementError = this.message(e)
      });
  }

  private loadCategories(): void {
    this.api.categories().subscribe({
      next: c => {
        this.categories = c;
        if (!this.txForm.category) {
          this.txForm.category = c[0] || 'Otros';
        }
      },
      error: e => this.showToast(this.message(e))
    });
  }

  private loadGmail(): void {
    if (!this.gmailRolloutEnabled) return;
    this.api.gmailStatus().subscribe({
      next: status => {
        this.gmail = status;
        if (!this.gmailEnabled) {
          this.gmailConsentOpen = false; this.onboardingRequested = false; this.autoOpenSummary = false;
          this.pendingGmailResult = null; this.syncResult = undefined; this.gmailPoll?.unsubscribe();
          if (this.view === 'import') this.view = 'dashboard';
          return;
        }
        if (this.pendingGmailResult) {
          this.view = 'import';
          this.showToast(this.pendingGmailResult === 'connected' ? 'Gmail conectado. La importación está en cola.' : 'No se completó la conexión.');
          this.pendingGmailResult = null;
        }
        if (this.onboardingRequested) {
          this.onboardingRequested = false;
          const id = this.auth.user?.userId;
          const dismissed = id ? localStorage.getItem(`sarela:gmail-onboarding-dismissed:${id}`) === '1' : false;
          if (!status.connected && status.configured && !dismissed) this.gmailConsentOpen = true;
          this.view = 'dashboard';
        }
        if (status.connected) this.loadGmailJob();
      },
      error: error => this.showToast(this.message(error))
    });
  }

  loadGmailJob(): void {
    if (!this.gmailEnabled) return;
    this.gmailPoll?.unsubscribe();
    this.api.gmailSyncStatus().subscribe({
      next: job => {
        const previous = this.syncResult;
        this.syncResult = job; this.gmailJobError = ''; this.gmailUpdateStatus = job.message;
        if (this.importActive()) this.gmailPoll = timer(3000).subscribe(() => this.loadGmailJob());
        else if (job.status === 'COMPLETED' || job.status === 'PARTIAL') {
          if (previous?.status !== job.status || previous?.runId !== job.runId) this.loadDashboard();
          if (this.autoOpenSummary && job.status === 'COMPLETED') { this.view = 'dashboard'; this.autoOpenSummary = false; }
        }
        if (job.errorCode === 'GMAIL_RECONNECT_REQUIRED') this.api.gmailStatus().subscribe({next: state => this.gmail = state});
      },
      error: error => this.gmailJobError = 'No pudimos consultar el progreso: ' + this.message(error)
    });
  }

  importActive(): boolean { return this.syncResult?.status === 'PENDING' || this.syncResult?.status === 'IMPORTING'; }
  importProcessingLabel(): string {
    if (!this.syncResult) return 'Preparando la importación';
    if (this.syncResult.status === 'PENDING') return 'Esperando inicio del análisis';
    if (this.syncResult.status === 'IMPORTING') return 'Buscando e interpretando notificaciones';
    if (this.syncResult.status === 'COMPLETED') return 'Análisis finalizado';
    if (this.syncResult.status === 'PARTIAL') return 'Análisis parcial: revisa los pendientes';
    if (this.syncResult.status === 'ERROR') return 'No pudimos completar el análisis';
    return this.importStatusLabel();
  }
  waitingForImport(): boolean {
    return this.gmailEnabled && !!this.gmail?.connected && this.syncResult?.status !== 'COMPLETED' && !(this.dashboard?.transactions?.length);
  }
  importStatusLabel(): string {
    return ({NOT_STARTED:'Sin iniciar',PENDING:'Pendiente',IMPORTING:'Importando',COMPLETED:'Completada',PARTIAL:'Parcial',ERROR:'Error',CANCELLED:'Detenida'} as Record<string,string>)[this.syncResult?.status || 'NOT_STARTED'];
  }
  importDate(value?: string): string { return value ? new Intl.DateTimeFormat('es-PE',{dateStyle:'medium',timeStyle:'short'}).format(new Date(value)) : '—'; }
  loadGmailReview(page=0): void { if (!this.gmailEnabled) return; this.api.gmailReview(page).subscribe({next: result => this.gmailReview = result,error: error => this.showToast(this.message(error))}); }
  requestDataDeletion(): void {
    if (this.deletingAccount) return;
    const answer = window.prompt('Eliminar tu cuenta borrará tus movimientos y datos guardados de manera irreversible. Si regresas, crearás una cuenta nueva sin recuperar el historial. Escribe ELIMINAR para confirmar:');
    if (answer !== 'ELIMINAR') return;
    this.deletingAccount = true;
    this.api.requestDataDeletion().pipe(finalize(() => this.deletingAccount = false)).subscribe({
      next: () => window.location.replace('/?accountDeleted=1'),
      error: error => this.showToast(this.message(error))
    });
  }

  private emptyTransaction(): TransactionRequest {
    return {
      description: '',
      amount: 0,
      date: new Date().toISOString().slice(0, 10),
      category: '',
      type: 'EXPENSE',
      merchant: '',
      recurring: false
    };
  }

  private emptyFeedback(): FeedbackRequest {
    return {
      rating: 0,
      understoodSpending: '',
      liked: '',
      improvement: '',
      wantedFeature: ''
    };
  }

  private showToast(message: string): void {
    this.toast = message;
    setTimeout(() => this.toast = '', 2600);
  }

  gmailConnectionLabel(): string {
    if (!this.gmail) {
      return 'Consultando estado';
    }
    if (!this.gmail.configured) {
      return 'No disponible';
    }
    if (this.gmail.status === 'REAUTHORIZATION_REQUIRED') return 'Reconexión necesaria';
    if (!this.gmail.connected) {
      return 'No conectado';
    }
    if (this.syncingGmail) {
      return 'Actualizando';
    }
    return this.gmail.status === 'CONNECTED' ? 'Conectado' : this.gmail.status;
  }

  gmailStatusCopy(): string {
    if (!this.gmail) {
      return 'Estamos consultando la conexion.';
    }
    if (!this.gmail.configured) {
      return 'La integracion todavia no esta configurada para este entorno.';
    }
    if (this.gmail.status === 'REAUTHORIZATION_REQUIRED') {
      return 'La autorización de Gmail venció o fue revocada. Vuelve a conectar Gmail para continuar.';
    }
    if (!this.gmail.connected) {
      return 'Conecta Gmail cuando quieras importar movimientos desde notificaciones bancarias.';
    }
    return `Cuenta: ${this.gmail.email || 'Gmail'} | Ultima actualizacion: ${this.lastSyncLabel()}`;
  }

  private message(error: any): string {
    if (error?.status === 0) {
      return 'No pudimos conectarnos con Sarela. Intenta nuevamente.';
    }
    return error?.error?.message || 'Algo salio mal. Intenta nuevamente.';
  }

}
