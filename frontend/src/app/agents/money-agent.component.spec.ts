import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { MoneyAgentComponent } from './money-agent.component';
import { environment } from '../../environments/environment';

describe('MoneyCambio',()=>{
  const base=environment.apiBaseUrl+'/money';
  beforeEach(()=>TestBed.configureTestingModule({imports:[MoneyAgentComponent],providers:[provideHttpClient(),provideHttpClientTesting()]}));
  it('compares the selected side without automatically spending AI or submitting exchange',()=>{
    const fixture=TestBed.createComponent(MoneyAgentComponent);
    fixture.detectChanges();
    const http=TestBed.inject(HttpTestingController);
    http.expectOne(base+'/capabilities').flush({enabled:true,alerts:false,email:false,discovery:true,whatsapp:false});
    const c=fixture.componentInstance;
    c.chooseSide('SELL'); c.amount=500; c.compare();
    const req=http.expectOne(base+'/compare');
    expect(req.request.body).toEqual({currency:'USD',counter:'PEN',side:'SELL',amount:500});
    req.flush({status:'QUOTES_FOUND',quotes:[{company:'Prueba',rate:'3.45',counter_amount:'1725',url:'https://example.invalid/',observed_at:'2026-12-24T17:00:00Z'}],unavailable:[],sources_checked:1});
    fixture.detectChanges();
    expect(fixture.nativeElement.textContent).toContain('Prueba');
    expect(fixture.nativeElement.textContent).toContain('Recibes aprox.');
    http.verify();
  });
  it('creates and cancels a threshold owned by the signed-in user',()=>{
    const fixture=TestBed.createComponent(MoneyAgentComponent);
    fixture.detectChanges();
    const http=TestBed.inject(HttpTestingController);
    http.expectOne(base+'/capabilities').flush({enabled:true,alerts:true,email:false,discovery:false,whatsapp:false});
    http.expectOne(base+'/alerts').flush([]);
    const c=fixture.componentInstance;
    c.tab='ALERTS'; c.target=3.4; c.createAlert();
    const req=http.expectOne(base+'/alerts');
    expect(req.request.body).toEqual({currency:'USD',counter:'PEN',side:'BUY',condition:'LTE',target:3.4,channel:'APP'});
    req.flush({...req.request.body,id:'alert',state:'ACTIVE',delivery:'NONE',expires_at:'2027-01-23'});
    c.cancel('alert'); http.expectOne(base+'/alerts/alert').flush(null);
    expect(c.alerts[0].state).toBe('CANCELLED');
    http.verify();
  });
});
