import { ChangeDetectionStrategy, Component, EventEmitter, Output, signal } from '@angular/core';
import { PublicChatComponent } from './public-chat.component';
@Component({
  selector: 'app-landing',
  imports: [PublicChatComponent],
  templateUrl: './landing.component.html',
  styleUrl: './landing.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush
})
export class LandingComponent {
  protected readonly selectedExample = signal<'debts' | 'spend'>('debts');
  protected readonly examples = {
    debts: {
      question: 'Tengo tres tarjetas. ¿Por dónde empiezo?',
      answer: 'Juntemos el saldo, el pago de este mes y la fecha de vencimiento de cada una. Así puedes ver cuánto toca pagar y qué fecha llega primero.'
    },
    spend: {
      question: '¿Cuánto gasté este mes?',
      answer: 'Ejemplo con Gmail: registraste S/ 1 248,50. De ese total, S/ 420 fueron en compras, S/ 328,50 en transporte, S/ 250 en servicios y S/ 250 en otros gastos.'
    }
  };

  @Output() accessRequested = new EventEmitter<'login' | 'register'>();
}
