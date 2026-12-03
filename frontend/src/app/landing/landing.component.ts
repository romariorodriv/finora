import { ChangeDetectionStrategy, Component, EventEmitter, Output } from '@angular/core';
import { PublicChatComponent } from './public-chat.component';
import { LandingPreviewComponent } from './landing-preview.component';
import { IconComponent } from '../shared/icon.component';
@Component({
  selector: 'app-landing',
  imports: [IconComponent, LandingPreviewComponent, PublicChatComponent],
  templateUrl: './landing.component.html',
  styleUrl: './landing.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush
})
export class LandingComponent {
  @Output() accessRequested = new EventEmitter<'login' | 'register'>();
  readonly year = new Date().getFullYear();
}
