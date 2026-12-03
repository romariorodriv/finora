import { Component, EventEmitter, Output, inject, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { FormsModule } from '@angular/forms';
import { environment } from '../../environments/environment';

type Message = {role: 'user' | 'assistant'; content: string};
@Component({
  selector: 'app-public-chat',
  imports: [FormsModule],
  templateUrl: './public-chat.component.html',
  styleUrl: './public-chat.component.css'
})
export class PublicChatComponent {
  @Output() registerRequested = new EventEmitter<void>();
  private http = inject(HttpClient);
  readonly messages = signal<Message[]>([]);
  readonly busy = signal(false);
  readonly error = signal('');
  readonly limited = signal(false);
  draft = '';
  send(value = this.draft) {
    const content = value.trim();
    if (!content || content.length > 2000 || this.busy() || this.limited()) return;
    const previous = this.messages();
    const next: Message[] = [...previous, {role:'user',content}];
    this.messages.set(next); this.draft=''; this.error.set(''); this.busy.set(true);
    this.http.post<{answer:string}>(environment.apiBaseUrl+'/public/chat',
      {messages:next.slice(-19)}).subscribe({
      next: result => {this.messages.update(items=>[...items,{role:'assistant',content:result.answer}]);this.busy.set(false);},
      error: err => {this.messages.set(previous);this.draft=content;this.busy.set(false);
        this.limited.set(err.status===429);
        this.error.set(err.status===429?'Límite temporal alcanzado. Puedes conocer el coach o volver mañana.':'No pudimos responder. Intenta nuevamente.');}
    });
  }
}
