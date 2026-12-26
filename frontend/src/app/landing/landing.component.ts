import { ChangeDetectionStrategy, Component, EventEmitter, Output } from '@angular/core';
import { IconComponent } from '../shared/icon.component';
import { countCampaignLanding } from '../core/services/preview-context';
import { countEvent } from '../core/services/events';
import { ElementRef, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { saveGoal, takeGoal } from '../core/services/credit-context';
@Component({
  selector: 'app-landing',
  imports: [IconComponent, FormsModule],
  templateUrl: './landing.component.html',
  styleUrl: './landing.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush
})
export class LandingComponent {
  readonly agents = [
    {
      id: 'credit',
      name: 'Sarela Credit',
      category: 'Créditos en Perú',
      href: '/sarela-credit.html',
      description: 'Investiga préstamos personales en Perú por monto y plazo. Sarela Credit reúne páginas de entidades financieras para que compares requisitos, costos y condiciones en la fuente original.',
    },
    {
      id: 'moneycambio',
      name: 'Sarela FX',
      category: 'Cambio de moneda · beta',
      href: '/sarela-moneycambio.html',
      description: 'Compara precios publicados de casas de cambio y configura alertas cuando una cotización observada alcance tu objetivo. Consulta las fuentes antes de cambiar dinero.',
    },
  ];
  readonly featured = this.agents[0];

  @Output() accessRequested = new EventEmitter<'login' | 'register'>();
  amount: number | null = null;
  term: number | null = null;
  invalid = false;
  private host = inject(ElementRef<HTMLElement>);
  private observer?: IntersectionObserver;
  ngAfterViewInit() {
    countEvent('landing_view');
    countCampaignLanding();
    if (typeof IntersectionObserver === 'undefined') return;
    this.observer = new IntersectionObserver(entries => {
      if (entries.some(entry => entry.isIntersecting)) {
        countEvent('credit_demo_view');
        this.observer?.disconnect();
      }
    });
    this.observer.observe(this.host.nativeElement.querySelector('.sample')!);
  }
  ngOnDestroy() { this.observer?.disconnect(); }
  moneyLogin() {
    takeGoal();
    this.navigateToPreview('/sarela-moneycambio.html#consulta');
  }
  login() {
    takeGoal();
    if (this.amount !== null || this.term !== null) saveGoal(this.amount, this.term);
    this.accessRequested.emit('login');
  }
  navigateToPreview(url: string) { location.assign(url); }
  start() {
    this.invalid = !saveGoal(this.amount, this.term);
    if (!this.invalid) {
      countEvent('credit_cta_click');
      this.navigateToPreview('/sarela-credit.html#consulta');
    }
  }
}

