import { Component, DestroyRef, inject, Input } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { finalize } from 'rxjs';
import { environment } from '../../environments/environment';
import { PreviewContext, countPreviewEvent } from '../core/services/preview-context';
import { countEvent } from '../core/services/events';
import { ApiService } from '../core/services/api.service';
import { ratingReasons, CreditDemo, CreditInspection, CreditObjective, CreditSearchResult } from '../core/models/api.models';

@Component({
  selector: 'app-credit-agent',
  standalone: true,
  imports: [CommonModule, FormsModule],
  templateUrl: './credit-agent.component.html',
  styleUrls: ['./credit-agent.component.css']
})
export class CreditAgentComponent {
  private readonly api = inject(ApiService);
  private readonly destroy = inject(DestroyRef);
  readonly localDemo = !('production' in environment && environment.production);
  amount: number | null = null;
  term: number | null = null;
  @Input() set goal(value: {amount: number | null; term: number | null} | null) {
    if (value) { this.amount = value.amount; this.term = value.term; }
  }
  private previewContext: PreviewContext|null = null;
  @Input() set preview(value: PreviewContext|null) {
    if(value?.product!=='credit')return;
    this.previewContext=value;
    if(value.goal){ this.amount=value.goal.amount;this.term=value.goal.term_months;this.objective=value.goal; }
    if(value.result){this.result=value.result;this.editing=false;this.closeReview();this.status=value.result.candidates.length ? '' : 'No encontramos páginas para esta consulta.';}
  }
  busy = false;
  status = '';
  error = '';
  result: CreditSearchResult | null = null;
  inspection: CreditInspection | null = null;
  demo: CreditDemo | null = null;
  editing = false;
  reviewOpen = false;
  reviewed = false;
  testFill = false;
  demoAuthorized = false;
  objective: CreditObjective | null = null;

  get valid(): boolean {
    return Number.isInteger(this.amount) && this.amount! > 0 && this.amount! <= 100000000 &&
      Number.isInteger(this.term) && this.term! > 0 && this.term! <= 360;
  }

  candidateTitle(title: string, domain: string): string {
    const text = (title || '').trim();
    if (!text || text.toLowerCase() === domain.toLowerCase()) return 'Canal de crédito';
    const suffix = ' · ' + domain;
    return text.toLowerCase().endsWith(suffix.toLowerCase()) ? text.slice(0, -suffix.length).trim() || 'Canal de crédito' : text;
  }

  edit() {
    if (!this.result || this.busy) return;
    this.editing = true;
    this.closeReview();
  }

  cancelEdit() {
    if (this.busy) return;
    if (this.objective) {
      this.amount = this.objective.amount;
      this.term = this.objective.term_months;
    }
    this.editing = false;
  }

  openReview() {
    if (this.busy || this.editing || !this.result?.search_id || !this.result.candidates.length) return;
    this.reviewOpen = true;
  }

  closeReview() {
    this.reviewOpen = false;
    this.reviewed = false;
    this.testFill = false;
  }

  sourceClicked() { countEvent('credit_source_clicked'); }
  readonly reasons = Object.entries(ratingReasons);
  researchId: string | null = null;
  helpful: boolean | null = null;
  reason: string | null = null;
  comment = '';
  rated = false;
  saving = false;
  ratingError = '';

  sendRating() {
    const id = this.researchId;
    if (!id || this.busy || this.helpful === null || this.rated || this.saving) return;
    this.saving = true;
    this.ratingError = '';
    this.api.rateCredit(id, this.helpful, this.reason, this.comment.trim()).pipe(
      takeUntilDestroyed(this.destroy), finalize(() => { if (id === this.researchId) this.saving = false; })
    ).subscribe({
      next: () => {
        countEvent('credit_feedback_submitted');
        if (id === this.researchId) { this.rated = true; this.comment = ''; }
      },
      error: error => {
        if (id === this.researchId) this.ratingError = error.status === 409
          ? 'Esta búsqueda ya no admite otra valoración.' : 'No se pudo guardar tu opinión. Inténtalo de nuevo.';
      }
    });
  }

  search(fresh = false) {
    if (!this.valid || this.busy) return;
    if (this.objective) countEvent('credit_repeat_search');
    countEvent('credit_search_started');
    this.researchId = this.helpful = this.reason = null;
    this.rated = this.saving = false;
    this.comment = this.ratingError = '';
    this.objective = {amount: this.amount!, term_months: this.term!};
    this.result = null; this.inspection = null; this.editing = false; this.closeReview();
    this.begin('Buscando opciones de crédito…');
    this.api.searchCredit(fresh ? {...this.objective, fresh: true} : this.objective).pipe(
      takeUntilDestroyed(this.destroy), finalize(() => this.busy = false)
    ).subscribe({
      next: result => {
        countEvent(['PROVIDER_INCOMPLETE', 'NO_COMPLETED_SEARCH'].includes(result.status)
          ? 'credit_search_failed' : 'credit_search_completed');
        if(result.candidates.length)countPreviewEvent(this.previewContext,'advanced_action_completed');
        this.researchId = result.research_id ?? null;
        this.result = result; this.status = result.candidates.length
        ? ''
        : ['PROVIDER_INCOMPLETE','NO_COMPLETED_SEARCH'].includes(result.status)
          ? 'No pudimos completar la búsqueda. Inténtalo más tarde.'
          : 'No encontramos páginas para esta consulta. Prueba con otro monto o plazo.'; },
      error: err => { countEvent('credit_search_failed'); this.researchId = err.error?.research_id ?? null; this.failed(err); }
    });
  }

  inspect() {
    if (this.busy || this.editing || !this.reviewed || !this.result?.search_id) return;
    const id = this.result.search_id;
    // The ticket can only be used once, even if the request fails.
    this.result = {...this.result, search_id: null};
    const testFill = this.localDemo && this.testFill;
    this.closeReview();
    this.begin('Revisando los requisitos…');
    this.api.inspectCredit(id, testFill).pipe(takeUntilDestroyed(this.destroy),
      finalize(() => this.busy = false)).subscribe({
      next: result => { this.inspection = result; this.status = result.fill_test?.status === 'FILLED_PENDING_REVIEW'
        ? 'Formulario rellenado con datos ficticios y verificado sin conexión.'
        : ''; },
      error: err => this.failed(err)
    });
  }

  runDemo() {
    if (!this.localDemo || !this.valid || !this.demoAuthorized || this.busy) return;
    this.demoAuthorized = false; this.demo = null;
    this.begin('Ejecutando la prueba ficticia sin conexión…');
    this.api.demoCredit({amount: this.amount!, term_months: this.term!}).pipe(
      takeUntilDestroyed(this.destroy), finalize(() => this.busy = false)
    ).subscribe({
      next: result => { this.demo = result; this.status = result.fixture_submitted
        ? 'La página de prueba recibió el formulario ficticio.'
        : 'La prueba no confirmó la recepción.'; },
      error: err => this.failed(err)
    });
  }

  private begin(message: string) { this.busy = true; this.error = ''; this.status = message; }
  private failed(err: {status?: number; error?: {code?: string}}) {
    this.status = '';
    const code = err.error?.code;
    this.error = err.status === 429 ? 'Hay otra consulta en curso o acabas de buscar. Espera unos segundos.'
      : code === 'CREDIT_SEARCH_DISABLED' ? 'La búsqueda aún no está habilitada en este servidor.'
      : code === 'CREDIT_SEARCH_EXPIRED' ? 'La revisión venció. Realiza una nueva búsqueda.'
      : code === 'CREDIT_RESEARCH_DISABLED' ? 'La revisión de requisitos no está disponible por ahora.'
      : code === 'LOCAL_RESEARCH_DISABLED' ? 'Esta prueba solo está disponible en el servidor local habilitado.'
      : code === 'CREDIT_BROWSER_UNAVAILABLE' ? 'No se pudo iniciar el navegador. Puedes abrir las páginas encontradas directamente.'
      : 'No se pudo completar la operación. No se ha enviado ninguna solicitud real.';
  }
}

