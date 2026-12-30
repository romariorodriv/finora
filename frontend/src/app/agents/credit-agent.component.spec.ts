import { TestBed } from '@angular/core/testing';
import { of, Subject } from 'rxjs';
import { ApiService } from '../core/services/api.service';
import { CreditAgentComponent } from './credit-agent.component';

describe('Credit MVP', () => {
  let api: jasmine.SpyObj<ApiService>;
  beforeEach(() => {
    api = jasmine.createSpyObj('ApiService', ['searchCredit', 'inspectCredit', 'demoCredit', 'rateCredit']);
    TestBed.configureTestingModule({providers: [{provide: ApiService, useValue: api}]});
  });

  it('hides voting until completion and sends one optional rating without the goal', () => {
    const search = new Subject<import('../core/models/api.models').CreditSearchResult>();
    api.searchCredit.and.returnValue(search);
    api.rateCredit.and.returnValue(of(undefined));
    const fixture = TestBed.createComponent(CreditAgentComponent);
    const component = fixture.componentInstance;
    component.goal = {amount: 3000, term: 12};
    component.search();
    fixture.detectChanges();
    expect(fixture.nativeElement.querySelector('.rating')).toBeNull();
    search.next({research_id:'test',search_id:null,candidates:[],status:'NO_CITATIONS',
      api_requests:1,total_tokens:null,submitted:false});
    search.complete();
    fixture.detectChanges();
    expect(fixture.nativeElement.querySelector('.rating')).not.toBeNull();
    component.helpful = false;
    component.sendRating();
    component.sendRating();
    expect(api.rateCredit).toHaveBeenCalledOnceWith('test',false,null,'');
    expect(component.rated).toBeTrue();
  });

  it('requires an objective and renders cited links without promising approval', () => {
    api.searchCredit.and.returnValue(of({status:'CANDIDATES_FOUND',candidates:[
      {domain:'example.invalid',title:'Crédito de ejemplo',url:'https://example.invalid/'}
    ], search_id:'ticket', api_requests:1,total_tokens:2000,submitted:false}));
    const fixture = TestBed.createComponent(CreditAgentComponent);
    fixture.detectChanges();
    const component = fixture.componentInstance;
    component.search();
    expect(api.searchCredit).not.toHaveBeenCalled();
    component.amount = 3000; component.term = 12;
    component.search();
    fixture.detectChanges();
    expect(api.searchCredit).toHaveBeenCalledOnceWith({amount:3000,term_months:12});
    expect(fixture.nativeElement.textContent).toContain('no indican aprobación ni condiciones confirmadas');
    expect(fixture.nativeElement.textContent).not.toContain('tokens reportados');
    expect(fixture.nativeElement.querySelector('.credit-consent')).toBeNull();
    expect(fixture.nativeElement.querySelector('a').href).toBe('https://example.invalid/');
    component.inspect();
    expect(api.inspectCredit).not.toHaveBeenCalled();
    api.inspectCredit.and.returnValue(of({status:'HTTP_FORBIDDEN',source:null,requirements:null,
      attempts:[],pages_attempted:1,api_requests:1,total_tokens:2000,submitted:false}));
    component.reviewed = true;
    component.inspect();
    component.inspect();
    expect(api.inspectCredit).toHaveBeenCalledOnceWith('ticket', false);
  });

  it('lets the user request new pages after a memory hit', () => {
    api.searchCredit.and.returnValue(of({status:'CANDIDATES_FOUND',candidates:[
      {domain:'example.invalid',title:'Canal público',url:'https://example.invalid/'}
    ], search_id:'ticket', api_requests:0,total_tokens:0,submitted:false,discovery_source:'MEMORY'}));
    const fixture = TestBed.createComponent(CreditAgentComponent);
    const component = fixture.componentInstance;
    component.amount = 3000; component.term = 12;
    component.search();
    fixture.detectChanges();
    expect(fixture.nativeElement.textContent).toContain('Buscar más opciones');
    component.search(true);
    expect(api.searchCredit).toHaveBeenCalledWith({amount:3000,term_months:12,fresh:true});
    expect(api.inspectCredit).not.toHaveBeenCalled();
  });

  it('keeps editing and review explicit without changing the original search or triggering AI', () => {
    api.searchCredit.and.returnValue(of({status:'CANDIDATES_FOUND',candidates:[
      {domain:'example.invalid',title:'Canal de crédito · example.invalid',url:'https://example.invalid/'}
    ], search_id:'ticket',api_requests:0,total_tokens:0,submitted:false,discovery_source:'MEMORY'}));
    const fixture = TestBed.createComponent(CreditAgentComponent);
    const c = fixture.componentInstance;
    const screen = fixture.nativeElement as HTMLElement;
    c.goal = {amount:1000,term:2};
    c.search();
    fixture.detectChanges();
    expect(screen.querySelector('.credit-intake')).toBeNull();
    expect(screen.querySelector('.credit-source-header strong')?.textContent).toBe('Canal de crédito');
    expect(screen.querySelector('.credit-consent')).toBeNull();
    screen.querySelector<HTMLButtonElement>('.credit-approval .credit-primary')!.click();
    fixture.detectChanges();
    expect(screen.querySelector('.credit-consent input[type=checkbox]')).not.toBeNull();
    expect(screen.querySelector<HTMLButtonElement>('.credit-consent .credit-primary')?.disabled).toBeTrue();
    expect(api.inspectCredit).not.toHaveBeenCalled();
    c.reviewed = true;
    c.closeReview();
    expect(c.reviewed).toBeFalse();
    c.edit();
    fixture.detectChanges();
    expect(screen.querySelector('.credit-intake')).not.toBeNull();
    expect(screen.querySelector('.credit-results')).toBeNull();
    c.amount = 2000;
    c.cancelEdit();
    fixture.detectChanges();
    expect(c.amount).toBe(1000);
    expect(c.term).toBe(2);
    expect(screen.querySelector('.credit-results')).not.toBeNull();
    expect(api.searchCredit).toHaveBeenCalledTimes(1);
  });

  it('never invokes the fixture submission without user authorization', () => {
    api.demoCredit.and.returnValue(of({status:'DEMO_RECEIVED',fixture_submitted:true,synthetic_data:true,
      submitted:false,filled_fields:[],review_fields:[],api_requests:0,total_tokens:0}));
    const fixture = TestBed.createComponent(CreditAgentComponent);
    const component = fixture.componentInstance;
    component.amount = 3000; component.term = 12;
    component.runDemo();
    expect(api.demoCredit).not.toHaveBeenCalled();
    component.demoAuthorized = true;
    component.runDemo();
    if (component.localDemo) {
      expect(api.demoCredit).toHaveBeenCalledOnceWith({amount:3000,term_months:12});
      expect(component.demoAuthorized).toBeFalse();
      expect(component.demo?.submitted).toBeFalse();
    } else { expect(api.demoCredit).not.toHaveBeenCalled(); }
  });
});

