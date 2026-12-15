import { ComponentFixture, TestBed, fakeAsync, tick } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { CreditAgentComponent } from './credit-agent.component';
import { CreditHistoryComponent } from './credit-history.component';
import { environment } from '../../environments/environment';

const base=environment.apiBaseUrl+'/agents';
describe('Credit without conversation',()=>{
  let fixture:ComponentFixture<CreditAgentComponent>;
  let http:HttpTestingController;
  beforeEach(()=>{
    TestBed.configureTestingModule({imports:[CreditAgentComponent,CreditHistoryComponent],providers:[provideHttpClient(),provideHttpClientTesting()]});
    http=TestBed.inject(HttpTestingController);
    fixture=TestBed.createComponent(CreditAgentComponent);
    for(const path of ['/credit/pilot/history','/credit/followup','/credit/followup/channels'])http.expectOne(base+path).flush([]);
    fixture.detectChanges();
  });
  afterEach(()=>{fixture.destroy();http.verify();});
  it('shows a structured form and rejects missing or invalid objectives',()=>{
    const root=fixture.nativeElement as HTMLElement;
    expect(root.querySelector('#credit-amount')).not.toBeNull();
    expect(root.querySelector('#credit-term')).not.toBeNull();
    expect(root.querySelector('#credit-message')).toBeNull();
    fixture.componentInstance.amount=7500;
    fixture.componentInstance.term=0;
    fixture.componentInstance.start();
    http.expectNone(base+'/credit/jobs');
  });
  it('creates exactly one direct job and polls until completion',fakeAsync(()=>{
    const credit=fixture.componentInstance;
    credit.amount=7500;credit.term=18;credit.purpose='housing';
    credit.start();credit.start();
    const request=http.expectOne(base+'/credit/jobs');
    expect(request.request.method).toBe('POST');
    expect(request.request.body).toEqual({amount:7500,term_months:18,purpose:'housing',research_only:true});
    expect(request.request.headers.has('Idempotency-Key')).toBeTrue();
    request.flush({id:'job',state:'QUEUED'});tick(0);
    http.expectOne(base+'/credit/jobs/job').flush({id:'job',state:'INVESTIGATING'});
    tick(2000);
    http.expectOne(base+'/credit/jobs/job').flush({id:'job',state:'COMPLETED',result:{results:[],requested_amount:7500,requested_term_months:18,offers_verified:0,message:''}});
    expect(credit.busy).toBeFalse();
    expect(credit.job?.state).toBe('COMPLETED');
    tick(4000);http.expectNone(base+'/credit/jobs/job');
  }));
  it('reopens historic work without creating a new job and rejects mismatched results',fakeAsync(()=>{
    const credit=fixture.componentInstance;
    credit.openTask({id:'historic',objective:{amount:7500,term_months:18},status:'COMPLETED',createdAt:'2026-12-15',cancellable:false});
    tick(0);
    const request=http.expectOne(base+'/credit/jobs/historic');
    expect(request.request.method).toBe('GET');
    request.flush({id:'historic',state:'COMPLETED',result:{requested_amount:9000}});
    expect(credit.job?.result).toBeUndefined();
    expect(credit.error).toContain('no coincide');
    http.expectNone(base+'/credit/jobs');
  }));
  it('lists durable credit jobs without reading conversations',()=>{
    const history=TestBed.createComponent(CreditHistoryComponent);
    history.detectChanges();
    const request=http.expectOne(r=>r.url===base+'/tasks'&&r.params.get('agent')==='credit');
    request.flush([{id:'historic',status:'COMPLETED',objective:{amount:7500,term_months:18},createdAt:'2026-12-15',cancellable:false}]);
    history.detectChanges();
    expect(history.nativeElement.textContent).toContain('7,500');
    history.destroy();
  });
});
