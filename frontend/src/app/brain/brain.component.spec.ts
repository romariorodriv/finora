import { TestBed, ComponentFixture, fakeAsync, tick } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { BrainComponent } from './brain.component';
import { BrainState } from './brain-state.service';
import { environment } from '../../environments/environment';

describe('Sarela Brain workspace', () => {
  const base = environment.apiBaseUrl;
  const chats = base + '/brain/conversations';
  const tasks = base + '/agents/tasks';
  const id = '12345678-1234-4234-8234-123456789012';
  const card = {id, agent:'credit', objective:{amount:5000}, status:'RUNNING', progress:0, cancellable:true};
  let fixture: ComponentFixture<BrainComponent>;
  let state: BrainState;
  let http: HttpTestingController;
  const root = () => fixture.nativeElement as HTMLElement;

  beforeEach(() => {
    sessionStorage.removeItem('sarela:chat:qa');
    TestBed.configureTestingModule({imports:[BrainComponent], providers:[
      BrainState, provideHttpClient(), provideHttpClientTesting()
    ]});
    fixture = TestBed.createComponent(BrainComponent);
    state = fixture.componentInstance.state;
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    http.verify();
    sessionStorage.removeItem('sarela:chat:qa');
  });

  function start(rows:unknown[] = []) {
    state.init('qa');
    http.expectOne(chats+'?page=0').flush([]);
    http.expectOne(tasks+'?page=0').flush(rows);
    fixture.detectChanges();
  }

  it('loads an empty workspace with a labelled composer and opens a chat only once', () => {
    start();
    expect(root().querySelector('textarea')?.getAttribute('aria-label')).toContain('Sarela');
    expect(root().textContent).toContain('aparecerán');
    state.draft='Hola';
    state.send();
    state.send();
    http.expectOne(chats).flush({id});
    const post=http.expectOne(base+'/brain/chat');
    expect(post.request.body.conversationId).toBe(id);
    post.flush({...post.request.body,reply:'¿Cómo te ayudo?',operation:'GENERAL',taskIds:[]});
    http.expectOne(chats+'?page=0').flush([{title:'Hola',id}]);
    http.expectOne(tasks+'?page=0').flush([]);
    fixture.detectChanges();
    expect(root().textContent).toContain('¿Cómo te ayudo?');
    expect(state.chats[0].title).toBe('Hola');
  });

  it('recovers the last chat and its linked result after reload', () => {
    sessionStorage.setItem('sarela:chat:qa',id);
    start();
    http.expectOne(chats+'/'+id+'/messages?page=0').flush([{message:'Mi préstamo',reply:'Listo',taskIds:[id]}]);
    http.expectOne(tasks+'/'+id).flush({...card,status:'COMPLETED',quality:'PARTIAL',result:{results:[]}});
    fixture.detectChanges();
    expect(root().textContent).toContain('Resultado parcial');
    expect(root().textContent).toContain('Ver resultados');
  });

  it('refreshes active cards in Mis trabajos and stops polling after completion', fakeAsync(() => {
    // Active task cards now live in Mis trabajos, not below the central chat.
    fixture.componentRef.setInput('activity', true);
    start([card]);
    expect(root().textContent).toContain('5,000');
    expect(root().querySelector('progress')).toBeNull();
    tick(3000);
    http.expectOne(tasks+'/'+id).flush({...card,status:'COMPLETED'});
    fixture.detectChanges();
    expect(root().textContent).toContain('Finalizada');
    tick(9000);
    http.expectNone(tasks+'/'+id);
  }));

  it('reuses the request ID after an outage and preserves the draft', () => {
    start();
    state.draft='Mi crédito';
    state.send();
    http.expectOne(chats).flush({id});
    const failed=http.expectOne(base+'/brain/chat');
    failed.flush({}, {status:503,statusText:'Unavailable'});
    fixture.detectChanges();
    expect(root().querySelector('[role=alert]')).toBeTruthy();
    expect(state.draft).toBe('Mi crédito');
    state.send();
    const retry=http.expectOne(base+'/brain/chat');
    expect(retry.request.body.requestId).toBe(failed.request.body.requestId);
    retry.flush({}, {status:503,statusText:'Unavailable'});
  });

  it('requests cancellation by ID and waits for the actual state', () => {
    start([card]);
    spyOn(window,'confirm').and.returnValue(true);
    state.current=id;
    fixture.componentInstance.act('Cancela esta tarea',id);
    const post=http.expectOne(base+'/brain/chat');
    expect(post.request.body.taskId).toBe(id);
    expect(state.cards[id].status).toBe('RUNNING');
    post.flush({...post.request.body,reply:'Cancelada',operation:'CANCEL',taskIds:[id]});
    http.expectOne(chats+'?page=0').flush([]);
    http.expectOne(tasks+'?page=0').flush([]);
    http.expectOne(tasks+'/'+id).flush({...card,status:'CANCELLED'});
    fixture.detectChanges();
    expect(root().textContent).toContain('Cancelada');
  });

  it('filters the activity API and hides Debt from a clarification', () => {
    start();
    state.agent='debt';
    state.status='FAILED';
    state.refresh();
    http.expectOne(tasks+'?page=0&agent=debt&status=FAILED').flush([]);
    const component=fixture.componentInstance;
    spyOn(component.navigate,'emit');
    state.turns=[{operation:'CLARIFY',agent:'debt',message:'Deudas',requestId:id,createdAt:'',reply:'Saldo',taskIds:[]}];
    fixture.detectChanges();
    expect(root().textContent).not.toContain('Abrir Sarela Debt');
  });
  it('honors Retry-After and retains the same request across timeouts', () => {
    start();
    const now = Date.now();
    const clock = spyOn(Date, 'now').and.returnValue(now);
    state.draft = 'Financiar un taller';
    state.send();
    http.expectOne(chats).flush({id});
    const first = http.expectOne(base+'/brain/chat');
    first.flush({}, {status:429, statusText:'Busy', headers:{'Retry-After':'7'}});
    expect(state.error).toContain('7 s');
    state.send();
    http.expectNone(base+'/brain/chat');
    clock.and.returnValue(now+7001);
    state.send();
    const retry = http.expectOne(base+'/brain/chat');
    expect(retry.request.body.requestId).toBe(first.request.body.requestId);
    retry.flush({}, {status:504,statusText:'Timeout'});
    expect(state.error).toContain('tiempo');
    expect(state.draft).toBe('Financiar un taller');
  });
  it('keeps the current conversation when history fails and restores another on retry', () => {
    sessionStorage.setItem('sarela:chat:qa',id);
    start();
    http.expectOne(chats+'/'+id+'/messages?page=0').flush([{message:'Mi negocio',reply:'¿Plazo?',taskIds:[]}]);
    state.draft='18 meses';
    const next = '12345678-1234-4234-8234-123456789013';
    state.open(next);
    http.expectOne(chats+'/'+next+'/messages?page=0').flush({}, {status:503,statusText:'Unavailable'});
    expect(state.current).toBe(id);
    expect(state.draft).toBe('18 meses');
    expect(sessionStorage.getItem('sarela:chat:qa')).toBe(id);
    state.open(next);
    http.expectOne(chats+'/'+next+'/messages?page=0').flush([{message:'Otro chat',reply:'Hola',taskIds:[]}]);
    expect(state.turns.map(turn=>turn.message)).toEqual(['Otro chat']);
    expect(state.draft).toBe('');
    expect(sessionStorage.getItem('sarela:chat:qa')).toBe(next);
  });
  it('routes a manually selected specialist through the central chat', () => {
    start();
    state.chooseAgent('credit');
    state.draft='Necesito 5000 soles';
    state.send();
    http.expectOne(chats).flush({id});
    const post=http.expectOne(base+'/brain/chat');
    expect(post.request.body.message).toBe('Sarela Credit: Necesito 5000 soles');
    post.flush({...post.request.body,reply:'¿En cuántos meses?',operation:'CLARIFY',agent:'credit',taskIds:[]});
    http.expectOne(chats+'?page=0').flush([]);
    http.expectOne(tasks+'?page=0').flush([]);
    expect(state.selectedAgent).toBe('auto');
    expect(state.draft).toBe('');
  });

  it('sends questions about an open result with the exact task ID', () => {
    start();
    state.current=id;
    state.focusTask({...card,status:'COMPLETED',createdAt:'',updatedAt:'',resumable:false} as any);
    state.draft='¿Qué requisitos me faltan?';
    state.send();
    const post=http.expectOne(base+'/brain/chat');
    expect(post.request.body.taskId).toBe(id);
    expect(post.request.body.message).toBe('¿Qué requisitos me faltan?');
    post.flush({...post.request.body,reply:'Falta verificar requisitos.',operation:'RESULT',agent:'credit',taskIds:[]});
    http.expectOne(chats+'?page=0').flush([]);
    http.expectOne(tasks+'?page=0').flush([]);
    expect(state.draft).toBe('');
    state.clearFocus();
    expect(state.focusedTask).toBe('');
  });

});
