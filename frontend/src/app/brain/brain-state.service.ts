import { DestroyRef, Injectable, OnDestroy, inject } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { Subscription, finalize, of, switchMap, tap, map } from 'rxjs';
import { BrainApi, ChatRequest, Conversation, Task, Turn } from './brain-api.service';

@Injectable()
export class BrainState implements OnDestroy {
  private api = inject(BrainApi);
  private destroy = inject(DestroyRef);
  private key = '';
  private nextHistory = 0;
  private nextTurns = 0;
  private pageRequest?: Subscription;
  private timer?: ReturnType<typeof setTimeout>;
  private fetching = new Set<string>();
  private watched = new Set<string>();
  private destroyed = false;
  private retry?: ChatRequest;
  private retryAt = 0;

  chats: Conversation[] = [];
  turns: Turn[] = [];
  current = '';
  draft = '';
  selectedAgent: 'auto'|'credit' = 'auto';
  focusedTask = '';
  focusTask(task: Task) { this.cards[task.id] = task; this.focusedTask = task.id; this.selectedAgent = 'auto'; }
  clearFocus() { this.focusedTask = ''; }
  chooseAgent(agent: 'auto'|'credit') { this.selectedAgent = agent; if (agent === 'credit') this.clearFocus(); }
  startCredit() { this.chooseAgent('credit'); this.draft = 'Necesito un préstamo'; }
  sending = false;
  loading = false;
  listing = false;
  moreChats = false;
  moreTurns = false;
  error = '';
  historyError = false;
  ids: string[] = [];
  cards: Record<string,Task> = {};
  failures = new Set<string>();
  page = 0;
  agent = '';
  status = '';
  busy = false;
  activityError = false;

  init(user: number|string) {
    this.key = 'sarela:chat:' + user;
    this.history();
    const saved = sessionStorage.getItem(this.key);
    if (saved && /^[a-f0-9-]{36}$/.test(saved)) this.open(saved);
    this.refresh();
  }

  history(more = false) {
    if (this.listing) return;
    this.listing = true;
    const page = more ? this.nextHistory : 0;
    this.api.history(page).pipe(takeUntilDestroyed(this.destroy), finalize(() => this.listing = false))
      .subscribe({
        next: rows => {
          this.chats = more ? [...this.chats, ...rows] : rows;
          this.moreChats = rows.length === 20;
          this.nextHistory = page + 1;
          this.historyError = false;
        },
        error: () => this.historyError = true
      });
  }

  lastLink(id: string) {
    return [...this.turns].reverse().find(turn => turn.taskIds.includes(id));
  }

  reset() {
    if (this.sending || this.loading) return;
    this.current = this.error = this.draft = '';
    this.clearFocus(); this.selectedAgent = 'auto';
    this.retry = undefined;
    this.turns = [];
    this.moreTurns = false;
    sessionStorage.removeItem(this.key);
    this.watch();
  }

  open(id: string, more = false) {
    if (this.sending || this.loading) return;
    // Keep the active conversation until its replacement has loaded.
    this.loading = true;
    const page = more ? this.nextTurns : 0;
    this.api.messages(id, page).pipe(takeUntilDestroyed(this.destroy), finalize(() => this.loading = false))
      .subscribe({
        next: rows => {
          if (!more) {
            this.turns = [];
            this.clearFocus(); this.selectedAgent = 'auto';
            this.retry = undefined;
            this.error = this.draft = '';
          }
          this.current = id;
          sessionStorage.setItem(this.key, id);
          this.turns = [...rows.reverse(), ...this.turns];
          this.moreTurns = rows.length === 20;
          this.nextTurns = page + 1;
          this.watch();
        },
        error: () => this.error = 'No pude abrir esta conversación. Vuelve a elegirla en el historial.'
      });
  }

  send(text = this.draft, taskId?: string) {
    const raw = text.trim();
    if (!raw) return;
    const explicitTask = taskId;
    taskId = taskId || (this.focusedTask || undefined);
    // Explicit specialist selection is a natural-language intent, not a second chat.
    const message = !taskId && this.selectedAgent === 'credit' ? 'Sarela Credit: ' + raw : raw;
    if (Date.now() < this.retryAt) return;
    if (this.sending || this.loading || !message || message.length > 500) return;
    this.sending = true;
    this.error = '';
    const input = this.retry?.message === message && this.retry.taskId === taskId
      ? this.retry : {message, taskId, requestId: crypto.randomUUID()};
    this.retry = input;
    const conversation = this.current ? of(this.current) : this.api.create().pipe(
      tap(chat => {
        this.current = chat.id;
        sessionStorage.setItem(this.key, chat.id);
      }),
      map(chat => chat.id)
    );
    conversation.pipe(switchMap(id => this.api.send(id, input)), takeUntilDestroyed(this.destroy),
      finalize(() => this.sending = false)).subscribe({
        next: turn => {
          if (!this.turns.some(item => item.requestId === turn.requestId)) this.turns.push(turn);
          if (!explicitTask) this.draft = '';
          if (turn.operation === 'CREATE' && turn.taskIds.length === 1) this.clearFocus();
          this.selectedAgent = 'auto';
          this.retry = undefined;
          this.history();
          this.refresh();
          for (const id of turn.taskIds) this.detail(id);
        },
        error: failure => {
          const message = failure.error?.message;
          if (failure.status === 429) {
            const wait = Math.max(1, Number(failure.headers?.get('Retry-After')) || 60);
            this.retryAt = Date.now() + wait * 1000;
            this.error = (message || 'Límite alcanzado.') + ' Vuelve a intentarlo en ' + wait + ' s.';
          } else {
            const labels: Record<number, string> = {
              0: 'No hay conexión con Sarela.', 500: 'Error interno de conversación.',
              502: 'Falló el proveedor.', 503: 'Intérprete no disponible.',
              504: 'Se agotó el tiempo de espera.'
            };
            this.error = message || labels[failure.status] || 'No se pudo enviar el mensaje.';
          }
        }
      });
  }

  refresh(page = 0) {
    this.pageRequest?.unsubscribe();
    this.busy = true;
    this.activityError = false;
    this.pageRequest = this.api.activity(page, this.agent, this.status).pipe(finalize(() => this.busy = false))
      .subscribe({
        next: rows => {
          this.page = page;
          this.ids = rows.map(row => row.id);
          for (const row of rows) {
            const old = this.cards[row.id];
            if (!old || old.updatedAt !== row.updatedAt) this.cards[row.id] = row;
          }
          this.watch();
        },
        error: () => this.activityError = true
      });
  }

  detail(id: string) {
    if (this.fetching.has(id)) return;
    this.fetching.add(id);
    this.api.task(id).pipe(takeUntilDestroyed(this.destroy), finalize(() => {
      this.fetching.delete(id);
      this.schedule();
    })).subscribe({
      next: row => {
        this.cards[id] = row;
        this.failures.delete(id);
        if (this.status && this.status !== row.status && this.ids.includes(id)) this.refresh(this.page);
      },
      error: err => {
        this.failures.add(id);
        if (err.status === 404) delete this.cards[id];
      }
    });
  }

  private watch() {
    const linked = this.turns.flatMap(turn => turn.taskIds);
    this.watched = new Set([...this.ids, ...linked]);
    for (const id of this.watched) {
      if (!this.cards[id] || (linked.includes(id) && this.cards[id].status === 'COMPLETED' && !this.cards[id].result))
        this.detail(id);
    }
    this.schedule();
  }

  private schedule() {
    clearTimeout(this.timer);
    if (this.destroyed) return;
    const active = [...this.watched].filter(id => ['RUNNING','QUEUED'].includes(this.cards[id]?.status));
    if (active.length) this.timer = setTimeout(() => {
      if (!document.hidden) active.forEach(id => this.detail(id));
      this.schedule();
    }, this.failures.size ? 6500 : 3000);
  }

  ngOnDestroy() {
    this.destroyed = true;
    this.pageRequest?.unsubscribe();
    clearTimeout(this.timer);
  }
}
