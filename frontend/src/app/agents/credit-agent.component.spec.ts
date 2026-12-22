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
    expect(fixture.nativeElement.textContent).toContain('Ninguna entidad ha evaluado');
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
    expect(fixture.nativeElement.textContent).toContain('revisados anteriormente');
    component.search(true);
    expect(api.searchCredit).toHaveBeenCalledWith({amount:3000,term_months:12,fresh:true});
    expect(api.inspectCredit).not.toHaveBeenCalled();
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

