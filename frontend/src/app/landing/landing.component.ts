import { ChangeDetectionStrategy, Component, EventEmitter, Output } from '@angular/core';
import { IconComponent } from '../shared/icon.component';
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
  @Output() accessRequested = new EventEmitter<'login' | 'register'>();
  amount: number | null = null;
  term: number | null = null;
  invalid = false;
  private host = inject(ElementRef<HTMLElement>);
  private observer?: IntersectionObserver;
  ngAfterViewInit() {
    countEvent('landing_view');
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
  login() {
    takeGoal();
    if (this.amount !== null || this.term !== null) saveGoal(this.amount, this.term);
    this.accessRequested.emit('login');
  }
  start() {
    this.invalid = !saveGoal(this.amount, this.term);
    if (!this.invalid) {
      countEvent('credit_cta_click');
      this.accessRequested.emit('register');
    }
  }
}
