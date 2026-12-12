import { Component, Input, Output, EventEmitter, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { IconComponent } from '../shared/icon.component';
import { BrainState } from './brain-state.service';
import { Task, states } from './brain-api.service';

@Component({
  selector: 'app-task-card',
  imports: [CommonModule, IconComponent],
  templateUrl: './task-card.component.html',
  styleUrl: './task-card.component.css'
})
export class TaskCardComponent {
  @Input({required:true}) id = '';
  @Input() selection = '';
  @Input() linked = false;
  @Output() credit = new EventEmitter<Task>();
  @Output() action = new EventEmitter<string>();
  readonly state = inject(BrainState);
  readonly labels = states;
  expanded = false;

  toggle(task: Task) {
    this.expanded = !this.expanded;
    if (this.expanded && !task.result) this.state.detail(task.id);
  }

  stage(task: Task) {
    if (task.status !== 'RUNNING') return '';
    const phases = ['Preparando resultados', 'Investigando productos y requisitos', 'Buscando fuentes de crédito'];
    return phases.find(label => task.activity?.[label] === 'INVESTIGATING') || '';
  }
}
