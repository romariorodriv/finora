import { IconComponent } from '../shared/icon.component';
import { providerLogo, fallbackLogo } from './fx-logos';
import { CommonModule } from '@angular/common';
import { HttpClient } from '@angular/common/http';
import { Component, ElementRef, ViewChild, DestroyRef, inject, OnInit, Input } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { finalize } from 'rxjs';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { PreviewContext, countPreviewEvent } from '../core/services/preview-context';
import { environment } from '../../environments/environment';

type Side = 'BUY' | 'SELL';
type Channel = 'APP' | 'EMAIL';
interface Quote {
  company: string;
  url: string;
  rate: string;
  counter_amount: string;
  observed_at: string;
}
interface Comparison {
  status: string;
  quotes: Quote[];
  unavailable: string[];
  sources_checked: number;
}
interface Alert {
  id: string;
  currency: string;
  counter: string;
  side: Side;
  condition: 'LTE' | 'GTE';
  target: string;
  channel: Channel;
  state: 'ACTIVE' | 'TRIGGERED' | 'CANCELLED' | 'EXPIRED';
  delivery: 'NONE' | 'PENDING' | 'SENT' | 'FAILED';
  expires_at: string;
  observed_rate?: string;
  company?: string;
  source_url?: string;
  observed_at?: string;
  last_checked_at?: string;
}
interface Capabilities {
  enabled: boolean;
  alerts: boolean;
  email: boolean;
  discovery: boolean;
  whatsapp: boolean;
}

@Component({
  selector: 'app-money-agent',
  standalone: true,
  imports: [CommonModule, FormsModule, IconComponent],
  templateUrl: './money-agent.component.html',
  styleUrl: './money-agent.component.css',
})
export class MoneyAgentComponent implements OnInit {
  private http = inject(HttpClient);
  private destroy = inject(DestroyRef);
  private base = environment.apiBaseUrl + '/money';
  caps?: Capabilities;
  currency = 'USD';
  counter = 'PEN';
  side: Side = 'BUY';
  amount = 100;
  condition: 'LTE' | 'GTE' = 'LTE';
  target: number | null = null;
  channel: Channel = 'APP';
  result?: Comparison;
  sources: { url: string; domain: string; title: string }[] = [];
  alerts: Alert[] = [];
  busy = false;
  alertBusy = false;
  loadingAlerts = false;
  error = '';
  alertError = '';
  notice = '';
  tab: 'COMPARE' | 'ALERTS' = 'COMPARE';
  private previewContext: PreviewContext | null = null;
  @Input() set preview(value: PreviewContext | null) {
    if (value?.product !== 'fx') return;
    this.previewContext = value;
    if (value.goal) {
      this.currency = value.goal.currency;
      this.counter = value.goal.counter;
      this.side = value.goal.side;
      this.amount = value.goal.amount;
      this.condition = this.side === 'BUY' ? 'LTE' : 'GTE';
    }
    if (value.result) this.showResults(value.result, true);
  }
  readonly currencyKeys = ['currency', 'counter'] as const;
  readonly currencies = ['USD', 'PEN', 'EUR', 'GBP', 'BRL', 'CAD', 'MXN'];
  focusTarget = false;
  readonly logo = providerLogo;
  readonly fallback = fallbackLogo;
  restored = false;
  discovering = false;
  discoveryError = '';
  private query?: { currency: string; counter: string; side: Side };
  @ViewChild('destination') set destination(el: ElementRef<HTMLElement> | undefined) {
    if (el && (this.tab === 'COMPARE' || this.focusTarget)) {
      el.nativeElement.focus({ preventScroll: true });
      el.nativeElement.scrollIntoView({ block: 'start' });
    }
  }
  private showResults(response: Comparison, restored = false) {
    const direction = this.side === 'BUY' ? 1 : -1;
    const quotes = [...response.quotes].sort(
      (a, b) =>
        direction * (Number(a.counter_amount) - Number(b.counter_amount) || Number(a.rate) - Number(b.rate)),
    );
    this.result = { ...response, quotes };
    this.restored = restored;
  }
  get spread() {
    const quotes = this.result?.quotes;
    return quotes?.length ? this.difference(quotes[quotes.length - 1], quotes[0]) : 0;
  }
  openAlerts(fromResults = false) {
    if (this.tab === 'ALERTS') return;
    this.query = { ...this.pair(), side: this.side };
    this.focusTarget = fromResults;
    this.tab = 'ALERTS';
    this.condition = this.side === 'BUY' ? 'LTE' : 'GTE';
    this.notice = '';
    if (fromResults) this.target = null;
    else this.loadAlerts();
  }
  openCompare() {
    if (this.query) Object.assign(this, this.query);
    this.query = undefined;
    this.tab = 'COMPARE';
  }
  edit() {
    this.result = undefined;
    this.error = '';
    this.discoveryError = '';
    this.sources = [];
  }
  difference(q: Quote, best: Quote) {
    return (
      Math.abs(Math.round(Number(q.counter_amount) * 100) - Math.round(Number(best.counter_amount) * 100)) /
      100
    );
  }
  age(q: Quote) {
    const minutes = Math.max(0, Math.floor((Date.now() - Date.parse(q.observed_at)) / 60000));
    return minutes ? minutes + ' min' : 'menos de 1 min';
  }

  ngOnInit() {
    this.http
      .get<Capabilities>(this.base + '/capabilities')
      .pipe(takeUntilDestroyed(this.destroy))
      .subscribe({
        next: (caps) => {
          this.caps = caps;
          if (caps.alerts) this.loadAlerts();
        },
        error: () => (this.error = 'No se pudo comprobar la disponibilidad del agente.'),
      });
  }
  get validPair() {
    return (
      /^[A-Z]{3}$/.test(this.currency) && /^[A-Z]{3}$/.test(this.counter) && this.currency !== this.counter
    );
  }
  get validAmount() {
    return (
      Number.isFinite(this.amount) &&
      this.amount > 0 &&
      this.amount <= 1000000 &&
      Math.abs(this.amount * 100 - Math.round(this.amount * 100)) < 0.00001
    );
  }
  get validTarget() {
    return (
      this.target !== null && Number.isFinite(this.target) && this.target >= 0.000001 && this.target <= 100000
    );
  }
  normalize() {
    this.currency = this.currency.toUpperCase().trim();
    this.counter = this.counter.toUpperCase().trim();
    if (this.tab === 'COMPARE') {
      this.edit();
      this.sources = [];
    }
  }
  chooseSide(side: Side) {
    this.side = side;
    this.condition = side === 'BUY' ? 'LTE' : 'GTE';
    if (this.tab === 'COMPARE') this.edit();
  }
  pair() {
    return { currency: this.currency, counter: this.counter };
  }
  compare() {
    if (!this.caps?.enabled || !this.validPair || !this.validAmount || this.busy) return;
    this.busy = true;
    this.edit();
    this.sources = [];
    this.http
      .post<Comparison>(this.base + '/compare', { ...this.pair(), side: this.side, amount: this.amount })
      .pipe(
        takeUntilDestroyed(this.destroy),
        finalize(() => (this.busy = false)),
      )
      .subscribe({
        next: (r) => {
          this.showResults(r);
          if (r.quotes.length) countPreviewEvent(this.previewContext, 'advanced_action_completed');
        },
        error: () => (this.error = 'No pudimos consultar las cotizaciones. Inténtalo nuevamente.'),
      });
  }
  discover() {
    if (this.tab !== 'COMPARE' || !this.result || !this.caps?.discovery || !this.validPair || this.busy) return;
    this.busy = true;
    this.discovering = true;
    this.discoveryError = '';
    this.sources = [];
    this.http
      .post<{ sources: { url: string; domain: string; title: string }[] }>(
        this.base + '/discover',
        this.pair(),
      )
      .pipe(
        takeUntilDestroyed(this.destroy),
        finalize(() => {
          this.busy = false;
          this.discovering = false;
        }),
      )
      .subscribe({
        next: (r) => {
          this.sources = r.sources;
          if (this.sources.length) countPreviewEvent(this.previewContext, 'advanced_action_completed');
          if (!r.sources.length) this.discoveryError = 'No encontramos fuentes adicionales.';
        },
        error: () =>
          (this.discoveryError =
            'No pudimos investigar fuentes nuevas. Espera unos segundos e inténtalo de nuevo.'),
      });
  }
  loadAlerts() {
    if (!this.caps?.alerts || this.loadingAlerts || this.alertBusy) return;
    this.loadingAlerts = true;
    this.alertError = '';
    this.http
      .get<Alert[]>(this.base + '/alerts')
      .pipe(
        takeUntilDestroyed(this.destroy),
        finalize(() => (this.loadingAlerts = false)),
      )
      .subscribe({
        next: (a) => (this.alerts = a),
        error: () => (this.alertError = 'No se pudieron cargar tus alertas.'),
      });
  }
  createAlert() {
    if (
      !this.caps?.alerts ||
      !this.validPair ||
      !this.validTarget ||
      this.alertBusy ||
      (this.channel === 'EMAIL' && !this.caps.email)
    )
      return;
    this.alertBusy = true;
    this.alertError = '';
    this.notice = '';
    this.http
      .post<Alert>(this.base + '/alerts', {
        ...this.pair(),
        side: this.side,
        condition: this.condition,
        target: this.target,
        channel: this.channel,
      })
      .pipe(
        takeUntilDestroyed(this.destroy),
        finalize(() => (this.alertBusy = false)),
      )
      .subscribe({
        next: (a) => {
          countPreviewEvent(this.previewContext, 'advanced_action_completed');
          this.alerts = [a, ...this.alerts];
          this.notice =
            'Alerta guardada. Se activa una sola vez cuando el precio observado cumpla tu objetivo.';
        },
        error: (e) =>
          (this.alertError =
            e.error?.code === 'MONEY_PAIR_UNSUPPORTED'
              ? 'Todavía no monitorizamos este par de monedas.'
              : e.status === 429
                ? 'Alcanzaste el límite de alertas.'
                : 'No se pudo guardar la alerta.'),
      });
  }
  cancel(id: string) {
    if (this.alertBusy) return;
    this.alertBusy = true;
    this.alertError = '';
    this.http
      .delete(this.base + '/alerts/' + encodeURIComponent(id))
      .pipe(
        takeUntilDestroyed(this.destroy),
        finalize(() => (this.alertBusy = false)),
      )
      .subscribe({
        next: () => {
          this.alerts = this.alerts.map((a) => (a.id === id ? { ...a, state: 'CANCELLED' } : a));
        },
        error: () => (this.alertError = 'No se pudo cancelar la alerta. Actualiza la lista.'),
      });
  }
  status(a: Alert) {
    if (a.state === 'TRIGGERED')
      return a.channel === 'EMAIL'
        ? {
            SENT: 'Objetivo alcanzado · correo enviado',
            FAILED: 'Objetivo alcanzado · correo falló',
            PENDING: 'Objetivo alcanzado · entrega pendiente',
            NONE: 'Objetivo alcanzado',
          }[a.delivery] || 'Objetivo alcanzado'
        : 'Objetivo alcanzado';
    return (
      { ACTIVE: 'Activa', CANCELLED: 'Cancelada', EXPIRED: 'Vencida', TRIGGERED: 'Objetivo alcanzado' }[
        a.state
      ] || a.state
    );
  }
}
