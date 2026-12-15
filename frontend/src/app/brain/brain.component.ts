import {ApplicationsComponent} from '../agents/applications.component';
import { Component, ElementRef, EventEmitter, Input, Output, ViewChild, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { IconComponent } from '../shared/icon.component';
import { BrainState } from './brain-state.service';
import { Task, states } from './brain-api.service';
import { TaskCardComponent } from './task-card.component';

@Component({
  selector: 'app-brain',
  imports: [ApplicationsComponent, CommonModule, FormsModule, IconComponent, TaskCardComponent],
  templateUrl: './brain.component.html',
  styleUrl: './brain.component.css'
})
export class BrainComponent {
  @Input() name = '';
  @Input() activity = false;
  applications=false;
  @Output() navigate = new EventEmitter<'dashboard'|'activity'|'credit'|'debt'>();
  @Output() credit = new EventEmitter<Task>();
  @ViewChild('thread') thread?: ElementRef<HTMLElement>;
  private lastRequest?: string;
  readonly state = inject(BrainState);
  readonly labels = states;

  ngAfterViewChecked() {
    const last = this.state.turns.at(-1)?.requestId;
    if (this.thread && last !== this.lastRequest) {
      this.lastRequest = last;
      const log = this.thread.nativeElement;
      const questions = log.querySelectorAll<HTMLElement>('.question');
      const latest = questions.item(questions.length - 1);
      if (latest) log.scrollTop += latest.getBoundingClientRect().top - log.getBoundingClientRect().top;
    }
  }

  enter(event: KeyboardEvent) {
    if (event.key !== 'Enter' || event.shiftKey || event.isComposing) return;
    event.preventDefault();
    this.state.send();
  }

  act(message:string, id:string) {
    if (/^cancel/i.test(message) && !confirm('¿Cancelar esta tarea?')) return;
    if (this.activity) this.navigate.emit('dashboard');
    this.state.send(message, id);
  }
}
