import { ChangeDetectionStrategy, Component, EventEmitter, Output } from '@angular/core';
import { IconComponent } from '../shared/icon.component';
import { FormsModule } from '@angular/forms';
import { saveGoal } from '../core/services/credit-context';
@Component({
  selector: 'app-landing',
  imports: [IconComponent, FormsModule],
  templateUrl: './landing.component.html',
  styleUrl: './landing.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush
})
export class LandingComponent {
  @Output() accessRequested = new EventEmitter<'login' | 'register'>();
  amount: number | null = null;
  term: number | null = null;
  invalid = false;
  start() {
    this.invalid = !saveGoal(this.amount, this.term);
    if (!this.invalid) this.accessRequested.emit('register');
  }
}
