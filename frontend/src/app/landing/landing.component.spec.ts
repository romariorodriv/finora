import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { provideRouter } from '@angular/router';
import { TestBed, ComponentFixture } from '@angular/core/testing';
import { of, EMPTY, throwError } from 'rxjs';
import { saveGoal, takeGoal } from '../core/services/credit-context';
import { LandingComponent } from './landing.component';
import { By } from '@angular/platform-browser';
import { AppComponent } from '../app.component';
import { ApiService } from '../core/services/api.service';
import { AuthService } from '../core/services/auth.service';
import { premiumTestServices } from '../premium.test-fixtures';

describe('Public Sarela landing and access flow', () => {
  let fixture: ComponentFixture<AppComponent>;
  let services: ReturnType<typeof premiumTestServices>;
  let signedInUser: AuthService['user'];
  let previousUrl: string;
  const root=()=>fixture.nativeElement as HTMLElement;
  const click=(selector:string)=>{(root().querySelector(selector) as HTMLButtonElement).click();fixture.detectChanges();};
  beforeEach(()=>{
    previousUrl=location.pathname+location.search+location.hash;
    history.replaceState({},'',location.pathname+location.search);
    services=premiumTestServices();(services.auth.googleStart as jasmine.Spy).and.returnValue(EMPTY);signedInUser=services.auth.user;
    (services.auth as unknown as {user:AuthService['user']}).user=null;
    TestBed.configureTestingModule({imports:[AppComponent],providers:[provideRouter([]),provideHttpClient(),provideHttpClientTesting(),{provide:ApiService,useValue:services.api},{provide:AuthService,useValue:services.auth}]});
    fixture=TestBed.createComponent(AppComponent);fixture.detectChanges();
  });
  afterEach(()=>{sessionStorage.removeItem("sarela.credit.pending");history.replaceState({},'',previousUrl);});
  it('validates the tab goal, consumes it once and rejects expiration', () => {
    expect(saveGoal(1.5, 12)).toBeFalse();
    expect(saveGoal(3000, 361)).toBeFalse();
    expect(saveGoal(3000, 12)).toBeTrue();
    expect(takeGoal()).toEqual({amount:3000,term:12});
    expect(takeGoal()).toBeNull();
    saveGoal(4000, 24);
    spyOn(Date, 'now').and.returnValue(Date.now()+601000);
    expect(takeGoal()).toBeNull();
  });
  it('shows the landing before access and does not request private data',()=>{
    expect(root().querySelector('app-landing')).not.toBeNull();expect(root().querySelector('.auth')).toBeNull();
    expect(root().querySelector('h1')?.textContent).toContain('Agentes de inteligencia artificial');
    expect(root().querySelectorAll('#productos article').length).toBe(2);
    expect(root().querySelector('#productos h2')?.textContent).toBe('Sarela Credit');
    expect(root().querySelector('.hero .jump')?.getAttribute('href')).toBe('/sarela-credit.html');
    expect(root().querySelector('#credit #goal-amount')).not.toBeNull();
    expect(services.api.dashboard).not.toHaveBeenCalled();
    expect(root().querySelector('app-landing')?.textContent).not.toContain('S/ 3,240');
  });
  it('shows Sarela branding in landing and sign-in without changing the layout',()=>{
    const landing=root().querySelector('app-landing') as HTMLElement;
    expect(landing.querySelector('.wordmark')?.textContent?.trim()).toBe('sarela');
    expect(landing.textContent).not.toMatch(/finora/i);
    click('.nav-google');
    expect(root().querySelector('.auth-wordmark')?.textContent?.trim()).toBe('sarela');
    expect(root().querySelector('.login-card h2')?.textContent).toContain('Sarela');
    expect(root().textContent).not.toMatch(/Finora/);
  });
  it('keeps the root landing visible when session restoration fails',()=>{
    fixture.destroy();
    (services.auth.restoreSession as jasmine.Spy).and.returnValue(throwError(()=>({status:0})));
    fixture=TestBed.createComponent(AppComponent);fixture.detectChanges();
    expect(root().querySelector('app-landing')).not.toBeNull();
    expect(root().querySelector('.auth')).toBeNull();
    expect(services.auth.googleStart).not.toHaveBeenCalled();
    expect(services.api.dashboard).not.toHaveBeenCalled();
  });
  it('keeps an explicitly requested access page and shows its session error',()=>{
    fixture.destroy();
    history.replaceState({},'',location.pathname+location.search+'#acceso');
    (services.auth.restoreSession as jasmine.Spy).and.returnValue(throwError(()=>({status:500})));
    fixture=TestBed.createComponent(AppComponent);fixture.detectChanges();
    expect(root().querySelector('app-landing')).toBeNull();
    expect(root().querySelector('.google-access')).not.toBeNull();
    expect(fixture.componentInstance.error).toContain('No pudimos comprobar');
  });
  it('opens Google access only from explicit access, and returns to the landing',()=>{
    click('.nav-google');expect(root().querySelector('app-landing')).toBeNull();
    expect(fixture.componentInstance.authMode).toBe('login');expect(location.hash).toBe('#acceso');
    expect(root().querySelector('.google-access')?.textContent).toContain('Continuar con Google');
    expect(root().querySelector('input[type="password"]')).toBeNull();
    click('.auth-back');expect(root().querySelector('app-landing')).not.toBeNull();expect(location.hash).toBe('');
  });
  it('routes the main Credit and FX actions to the free previews without starting OAuth',()=>{
    const landing=fixture.debugElement.query(By.directive(LandingComponent)).componentInstance as LandingComponent;
    const navigate=spyOn(landing,'navigateToPreview');
    landing.amount=3000;landing.term=12;landing.start();
    expect(navigate).toHaveBeenCalledWith('/sarela-credit.html#consulta');
    expect(takeGoal()).toEqual({amount:3000,term:12});
    landing.moneyLogin();expect(navigate).toHaveBeenCalledWith('/sarela-moneycambio.html#consulta');
    expect(services.auth.googleStart).not.toHaveBeenCalled();
  });
  it('opens Google access from navigation without public password fields',()=>{
    click('.nav-google');expect(location.hash).toBe('#acceso');
    expect(root().querySelector('.google-access')).not.toBeNull();
    expect(root().querySelector('input[type="password"]')).toBeNull();
  });
  it('restores direct access links without requiring an authenticated session',()=>{
    history.replaceState({},'',location.pathname+location.search+'#registro');fixture.componentInstance.syncPublicView();fixture.detectChanges();
    expect(root().querySelector('app-landing')).toBeNull();expect(root().querySelector('.google-access')?.textContent).toContain('Continuar con Google');
    expect(root().querySelector('input[type="password"]')).toBeNull();
  });
  it('loads the private workspace after session restoration and returns to the landing on logout', async () => {
    expect(root().querySelector('app-workspace')).toBeNull();
    fixture.destroy();
    (services.auth.restoreSession as jasmine.Spy).and.callFake(() => {
      (services.auth as unknown as {user:AuthService['user']}).user = signedInUser;
      return of(signedInUser);
    });
    (services.auth.logout as jasmine.Spy).and.callFake(()=>{
      (services.auth as unknown as {user:AuthService['user']}).user=null;return of(undefined);
    });
    fixture = TestBed.createComponent(AppComponent);
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
    expect(root().querySelector('app-workspace .product-home')).not.toBeNull();
    click('.product-card button');
    await fixture.whenStable();
    fixture.detectChanges();
    expect(root().querySelector('#credit-amount')).not.toBeNull();
    expect(root().querySelector('#credit-term')).not.toBeNull();
    expect(root().querySelector('app-brain')).toBeNull();
    expect(root().querySelector('#goal-entry')).toBeNull();
    click('.sidebar-footer .logout');
    expect(root().querySelector('app-workspace')).toBeNull();
    expect(root().querySelector('app-landing')).not.toBeNull();
  });
  it('shows a safe Google sign-in error and never exposes a password login', () => {
    (services.auth.googleStart as jasmine.Spy).and.returnValue(throwError(()=>({error:{message:'Google no está configurado'}})));
    fixture.componentInstance.continueWithGoogle();
    expect(fixture.componentInstance.error).toContain('Google no está configurado');
    expect(fixture.componentInstance.authSubmitting).toBeFalse();
  });
  it('provides working section anchors, legal links and honest pilot and pricing copy',()=>{
    for(const link of Array.from(root().querySelectorAll<HTMLAnchorElement>('app-landing a[href^="#"]'))) {
      expect(root().querySelector(link.getAttribute('href')!)).withContext(link.textContent||'anchor').not.toBeNull();
    }
    expect(root().querySelector('.pilot-price-note')?.textContent).toContain('El precio se anunciará antes de cualquier cobro');
    expect(root().querySelector('.flow-note')?.textContent).toContain('No concede préstamos');
    expect(root().querySelector('a[href="/metodologia.html"]')).not.toBeNull();
    expect(root().querySelector('a[href="/privacidad.html"]')).not.toBeNull();
    expect(root().querySelector('.sample')?.textContent).toContain('Sin cotización');
    expect(root().querySelectorAll('#como-funciona h3').length).toBe(3);
    expect(root().querySelector('figure img')?.getAttribute('loading')).not.toBe('lazy');
    expect(root().querySelectorAll('details').length).toBe(4);
  });
  it('requires an intentional Google action and never asks for Gmail',()=>{
    click('.nav-google');
    expect(services.auth.googleStart).not.toHaveBeenCalled();
    click('.google-access');
    expect(services.auth.googleStart).toHaveBeenCalledTimes(1);
    expect(services.api.gmailAuthorizationUrl).not.toHaveBeenCalled();
  });
  it('shows a retryable access error when Google start is unavailable',()=>{
    (services.auth.googleStart as jasmine.Spy).and.returnValue(throwError(()=>new Error('Sin conexión')));
    click('.nav-google');
    click('.google-access');
    expect(root().querySelector('.google-access')).not.toBeNull();
    expect(fixture.componentInstance.authSubmitting).toBeFalse();
    expect(fixture.componentInstance.error).not.toBe('');
  });
  it('fits narrow phones, tablets and desktop with readable stacked sections',async()=>{
    const frame=document.createElement('iframe');frame.style.cssText='position:fixed;left:-10000px;top:0;height:1000px;border:0';
    document.body.appendChild(frame);
    try {
      const doc=frame.contentDocument!;
      // Include linked/global stylesheets, not only Angular-injected <style> elements.
      // Otherwise the iframe measures an unstyled app and reports false overflows.
      for (const sheet of Array.from(document.styleSheets)) {
        const style=doc.createElement('style');
        try { style.textContent=Array.from(sheet.cssRules).map(rule=>rule.cssText).join('\n'); }
        catch { continue; }
        doc.head.appendChild(style);
      }
      doc.body.appendChild(root().querySelector('app-landing')!.cloneNode(true));
      for(const width of [320,360,390,768,1024,1440]) {
        frame.style.width=width+'px';await new Promise(resolve=>setTimeout(resolve,40));
        expect(doc.documentElement.scrollWidth).withContext('horizontal overflow at '+width).toBeLessThanOrEqual(width+1);
        const steps=Array.from(doc.querySelectorAll('.sample')).map(e=>e.getBoundingClientRect());
        expect(steps.length).toBe(1);
        expect(doc.body.textContent).not.toContain('Sarela Debt');
        for(const button of Array.from(doc.querySelectorAll('button'))) expect(button.getBoundingClientRect().height).toBeGreaterThanOrEqual(40);
      }
    } finally {frame.remove();}
  });
});

