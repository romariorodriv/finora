import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { provideRouter } from '@angular/router';
import { TestBed, ComponentFixture } from '@angular/core/testing';
import { of, EMPTY, throwError } from 'rxjs';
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
  afterEach(()=>history.replaceState({},'',previousUrl));
  it('shows the landing before access and does not request private data',()=>{
    expect(root().querySelector('app-landing')).not.toBeNull();expect(root().querySelector('.auth')).toBeNull();
    expect(root().querySelector('h1')?.textContent).toContain('Tu dinero, más claro.');
    expect(services.api.dashboard).not.toHaveBeenCalled();
    expect(root().querySelector('app-landing')?.textContent).not.toContain('S/ 3,240');
  });
  it('shows Sarela branding in landing and sign-in without changing the layout',()=>{
    const landing=root().querySelector('app-landing') as HTMLElement;
    expect(landing.querySelector('.wordmark')?.textContent?.trim()).toBe('sarela');
    expect(landing.textContent).not.toMatch(/finora/i);
    click('.hero-actions .primary');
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
  it('opens Google access from the main CTA and returns to the landing',()=>{
    click('.hero-actions .primary');expect(root().querySelector('app-landing')).toBeNull();
    expect(fixture.componentInstance.authMode).toBe('register');expect(location.hash).toBe('#registro');
    expect(root().querySelector('.google-access')?.textContent).toContain('Continuar con Google');
    expect(root().querySelector('input[type="password"]')).toBeNull();
    click('.auth-back');expect(root().querySelector('app-landing')).not.toBeNull();expect(location.hash).toBe('');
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
    expect(root().querySelector('app-workspace .dashboard-view')).not.toBeNull();
    click('.goal-options button:first-child');
    // Template-driven ngModel writes to controls asynchronously.
    await fixture.whenStable();
    fixture.detectChanges();
    expect(root().querySelectorAll('app-brain #goal-entry').length).toBe(1);
    expect((root().querySelector('app-brain .agent-choice') as HTMLSelectElement).value).toBe('credit');
    expect((root().querySelector('#goal-entry') as HTMLTextAreaElement).value).toBe('Necesito un préstamo');
    expect(root().querySelector('.unified-results:not([hidden])')).toBeNull();
    expect(root().querySelector('#credit-message')).toBeNull();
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
    expect(root().querySelector('#proposito')?.textContent).toContain('Las finanzas no deberían ser complicadas');
    expect(root().querySelectorAll('.purpose-values > div').length).toBe(3);
    expect(root().querySelector('#proposito a[href="/acerca-de-sarela.html"]')).not.toBeNull();
    expect(root().querySelector('.info-grid')).toBeNull();
    expect(root().querySelector('app-landing')?.textContent).not.toMatch(/Gmail/i);
    expect(root().querySelector('a[href="/privacidad.html"]')).not.toBeNull();
    expect(root().querySelector('a[href="/terminos.html"]')).not.toBeNull();
    expect(root().querySelector('app-landing-preview')).toBeNull();
    expect(root().querySelector('.benefit-section')).toBeNull();
    expect(root().querySelector('.product-hero img')).not.toBeNull();
  });
  it('lets visitors discover products, calculators, Learn and how Sarela works',()=>{
    const landing=root().querySelector('app-landing') as HTMLElement;
    for (const href of ['/sarela-credit.html','/aprende.html']) {
      expect(landing.querySelector('a[href="'+href+'"]')).withContext(href).not.toBeNull();
    }
    expect(landing.querySelector('#productos .steps-grid')).not.toBeNull();
    expect(landing.querySelectorAll('#productos .step a[href$=".html"]').length).toBe(1);
    expect(landing.querySelector('a[href="/mis-finanzas.html"]')).toBeNull();
    expect(landing.querySelector('a[href="/calculadoras.html"]')).toBeNull();
    expect(landing.querySelector('#como-funciona .landing-process-grid')).not.toBeNull();
    const process=landing.querySelector('#como-funciona')!;
    expect(process.querySelectorAll('.process-step').length).toBe(3);
    expect(process.textContent).toContain('Sarela investiga por ti');
    expect(process.textContent).not.toContain('Entra con Google');
    expect(process.querySelector('.process-start')).not.toBeNull();
    expect(landing.querySelector('#aprende .landing-learn-grid')).not.toBeNull();
    expect(landing.querySelector('a[href="/guia-donde-se-va-mi-dinero.html"]')).not.toBeNull();

  });
  it('loads local Google marks without depending on decorative images',async()=>{
    const images=Array.from(root().querySelectorAll<HTMLImageElement>('app-landing img'));
    const googleMarks=images.filter(image=>image.getAttribute('src')?.includes('google-mark.svg'));
    const learnImages=images.filter(image=>image.closest('.landing-learn-card'));
    expect(googleMarks.length).toBe(3);
    expect(learnImages.length).toBe(2);
    const photos=images.filter(image=>!image.getAttribute('src')?.includes('google-mark.svg'));
    expect(photos.length).toBe(5);
    expect(new Set(photos.map(image=>image.getAttribute('src'))).size).toBe(5);
    expect(photos.every(image=>image.getAttribute('src')?.endsWith('.webp'))).toBeTrue();
    // Browser defers off-screen loading=lazy images; decode only eagerly loaded Google icons.
    await Promise.all(googleMarks.map(image=>image.decode()));
    for(const image of googleMarks) expect(image.naturalWidth).toBeGreaterThan(0);
    for(const image of learnImages) expect(image.getAttribute('loading')).toBe('lazy');
    expect(root().querySelectorAll('app-landing-preview').length).toBe(0);
  });
  it('starts Google from each conversion action without requesting Gmail consent',()=>{
    for(const selector of ['.nav-google','.hero-actions .primary','.process-start','.final-cta .primary']) {
      click(selector);
      expect(services.auth.googleStart).toHaveBeenCalled();
      expect(services.api.gmailAuthorizationUrl).not.toHaveBeenCalled();
      click('.auth-back');
    }
    expect(services.auth.googleStart).toHaveBeenCalledTimes(4);
  });
  it('shows a retryable access error when Google start is unavailable',()=>{
    (services.auth.googleStart as jasmine.Spy).and.returnValue(throwError(()=>new Error('Sin conexión')));
    click('.hero-actions .primary');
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
      for(const width of [320,390,768,1024,1440]) {
        frame.style.width=width+'px';await new Promise(resolve=>setTimeout(resolve,40));
        expect(doc.documentElement.scrollWidth).withContext('horizontal overflow at '+width).toBeLessThanOrEqual(width+1);
        const steps=Array.from(doc.querySelectorAll('.step')).map(e=>e.getBoundingClientRect());
        expect(steps.length).toBe(1);
        expect(doc.body.textContent).not.toContain('Sarela Debt');
        for(const button of Array.from(doc.querySelectorAll('button'))) expect(button.getBoundingClientRect().height).toBeGreaterThanOrEqual(40);
      }
    } finally {frame.remove();}
  });
});
