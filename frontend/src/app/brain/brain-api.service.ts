import { Injectable, inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { environment } from '../../environments/environment';

export interface Conversation { id: string; title: string; updatedAt: string }
export interface ChatRequest { requestId: string; message: string; taskId?: string }
export interface Turn extends ChatRequest {
  reply: string;
  agent?: string;
  operation: string;
  taskIds: string[];
  createdAt: string;
}
export const states = {
  CREATED: 'Creada', QUEUED: 'Pendiente', RUNNING: 'En ejecución',
  WAITING_FOR_USER: 'Requiere atención', COMPLETED: 'Finalizada',
  FAILED: 'Fallida', CANCELLED: 'Cancelada', EXPIRED: 'Vencida'
};
export interface Task {
  id: string;
  agent: string;
  status: keyof typeof states;
  objective: { amount?: number; term_months?: number; debts?: {balance:number}[] };
  createdAt: string;
  updatedAt: string;
  quality?: string;
  progress: number;
  activity?: Record<string, string>;
  cancellable: boolean;
  resumable: boolean;
  result?: { reply?: string; message?: string; total?: number; results?: unknown[] };
}

@Injectable({providedIn:'root'})
export class BrainApi {
  private http = inject(HttpClient);
  private brain = environment.apiBaseUrl + '/brain';
  private tasks = environment.apiBaseUrl + '/agents/tasks';

  history(page: number) {
    return this.http.get<Conversation[]>(this.brain + '/conversations', {params:{page}});
  }
  create() {
    return this.http.post<Conversation>(this.brain + '/conversations', {});
  }
  messages(id: string, page: number) {
    return this.http.get<Turn[]>(this.brain + '/conversations/' + id + '/messages', {params:{page}});
  }
  send(conversationId: string, input: ChatRequest) {
    return this.http.post<Turn>(this.brain + '/chat', {conversationId, ...input});
  }
  activity(page: number, agent: string, status: string) {
    return this.http.get<Task[]>(this.tasks, {params:{page, ...(agent && {agent}), ...(status && {status})}});
  }
  task(id: string) {
    return this.http.get<Task>(this.tasks + '/' + id);
  }
}
