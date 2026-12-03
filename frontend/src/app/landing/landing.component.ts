import { ChangeDetectionStrategy, Component, EventEmitter, Output } from '@angular/core';
import { PublicChatComponent } from './public-chat.component';
@Component({
  selector: 'app-landing',
  imports: [PublicChatComponent],
  templateUrl: './landing.component.html',
  styleUrl: './landing.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush
})
export class LandingComponent {
  @Output() accessRequested = new EventEmitter<'login' | 'register'>();
}
