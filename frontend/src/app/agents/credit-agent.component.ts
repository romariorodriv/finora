import { Component, DestroyRef, inject, Input } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { finalize } from 'rxjs';
import { environment } from '../../environments/environment';
import { ApiService } from '../core/services/api.service';
import { CreditDemo, CreditInspection, CreditObjective, CreditSearchResult } from '../core/models/api.models';

@Component({
  selector: 'app-credit-agent',
  standalone: true,
  imports: [FormsModule],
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
  busy = false;
  status = '';
  error = '';
  result: CreditSearchResult | null = null;
  inspection: CreditInspection | null = null;
  demo: CreditDemo | null = null;
  reviewed = false;
  testFill = false;
  demoAuthorized = false;
  objective: CreditObjective | null = null;

  get valid(): boolean {
    return Number.isInteger(this.amount) && this.amount! > 0 && this.amount! <= 100000000 &&
      Number.isInteger(this.term) && this.term! > 0 && this.term! <= 360;
  }

  search(fresh = false) {
    if (!this.valid || this.busy) return;
    this.objective = {amount: this.amount!, term_months: this.term!};
    this.result = null; this.inspection = null; this.reviewed = false; this.testFill = false;
    this.begin('Buscando páginas públicas de crédito…');
    this.api.searchCredit(fresh ? {...this.objective, fresh: true} : this.objective).pipe(
      takeUntilDestroyed(this.destroy), finalize(() => this.busy = false)
    ).subscribe({
      next: result => { this.result = result; this.status = result.candidates.length
        ? (result.discovery_source === 'MEMORY'
          ? 'Encontré canales revisados anteriormente. Podemos volver a comprobarlos; ninguna entidad ha evaluado tu solicitud.'
          : 'Encontré páginas para revisar. Ninguna entidad ha evaluado tu solicitud.')
        : 'No encontré páginas utilizables en esta búsqueda.'; },
      error: err => this.failed(err)
    });
  }

  inspect() {
    if (this.busy || !this.reviewed || !this.result?.search_id) return;
    const id = this.result.search_id;
    // The ticket can only be used once, even if the request fails.
    this.result = {...this.result, search_id: null};
    this.reviewed = false;
    this.begin('Revisando las páginas públicas autorizadas…');
    this.api.inspectCredit(id, this.localDemo && this.testFill).pipe(takeUntilDestroyed(this.destroy),
      finalize(() => this.busy = false)).subscribe({
      next: result => { this.inspection = result; this.status = result.fill_test?.status === 'FILLED_PENDING_REVIEW'
        ? 'Formulario rellenado con datos ficticios y verificado sin conexión.'
        : result.requirements ? 'Encontré campos para revisar. Puedes continuar en la página de la entidad.'
        : 'No pude confirmar un formulario utilizable en esta revisión.'; },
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
      : code === 'CREDIT_RESEARCH_DISABLED' ? 'La inspección de páginas aún no está habilitada en este servidor.'
      : code === 'LOCAL_RESEARCH_DISABLED' ? 'Esta prueba solo está disponible en el servidor local habilitado.'
      : code === 'CREDIT_BROWSER_UNAVAILABLE' ? 'No se pudo iniciar el navegador. Puedes abrir las páginas encontradas directamente.'
      : 'No se pudo completar la operación. No se ha enviado ninguna solicitud real.';
  }
}

