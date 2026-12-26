import { countEvent } from './core/services/events';
import { safeTags, readPreview, clearPreviewPending, previewPage, countPreviewEvent } from './core/services/preview-context';
import { takeGoal } from './core/services/credit-context';
import { CommonModule } from '@angular/common';
import { Component, HostListener, OnDestroy, OnInit } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { NavigationEnd, Router } from '@angular/router';
import { finalize, Subscription } from 'rxjs';
import { AuthService } from './core/services/auth.service';
import { LandingComponent } from './landing/landing.component';
import { IconComponent } from './shared/icon.component';
import { WorkspaceComponent } from './workspace.component';

@Component({
  selector: 'app-root',
  imports: [CommonModule, FormsModule, IconComponent, LandingComponent, WorkspaceComponent],
  templateUrl: './app.component.html',
  styleUrl: './app.component.css'
})
export class AppComponent implements OnInit, OnDestroy {
  publicView: 'landing' | 'access' = 'landing';
  authMode: 'login' | 'register' = 'login';
  authSubmitting = false;
  linkRequired = false;
  linkPassword = '';
  error = '';
  toast = '';
  googleConnected = false;
  private newAccount = false;
  readonly instagram = /Instagram|FBAN|FBAV/i.test(navigator.userAgent);
  copyStatus = '';
  get externalLink(): string {
    const ctx=readPreview();
    const url=new URL(ctx ? previewPage(ctx.product) : '/#acceso',location.origin);
    for(const [key,value] of Object.entries(safeTags(ctx?.tags ?? window.sarelaTags))) {
      url.searchParams.set(key,value);
    }
    return url.href;
  }
  async copyExternal() {
    try {
      await navigator.clipboard.writeText(this.externalLink);
      this.copyStatus='Enlace copiado. Pégalo en Safari o Chrome.';
    } catch {
      this.copyStatus='Mantén pulsado el enlace para copiarlo.';
    }
  }
  gmailResult: string | null = null;
  private readonly routeSubscription: Subscription;

  constructor(public readonly auth: AuthService, private readonly router: Router) {
    this.routeSubscription = router.events.subscribe(event => {
      if (event instanceof NavigationEnd) this.syncPublicView();
    });
  }

  ngOnInit(): void {
    this.syncPublicView();
    const params = new URLSearchParams(location.search);
    if (params.get('accountDeleted') === '1') this.showToast('Cuenta eliminada. Puedes volver a registrarte con Google cuando quieras.');
    params.delete('accountDeleted');
    const authResult = params.get('auth');
    const gmailResult = params.get('gmail');
    this.linkRequired = authResult === 'link_required';
    this.googleConnected = authResult === 'connected';
    this.newAccount = params.get('new') === '1' && this.googleConnected;
    this.gmailResult = gmailResult;
    if ((authResult === 'failed' || authResult === 'cancelled') && !readPreview()) takeGoal();
    if (this.linkRequired || authResult === 'failed' || authResult === 'cancelled') this.publicView = 'access';
    if (authResult === 'failed') this.error = 'No pudimos verificar el acceso con Google. Intenta nuevamente.';
    if (authResult === 'cancelled') this.error = 'No autorizaste el acceso. Puedes intentarlo cuando quieras.';
    params.delete('auth'); params.delete('gmail'); params.delete('new');
    history.replaceState({}, '', location.pathname + (params.toString() ? '?' + params.toString() : '') + location.hash);
    if (this.auth.user) this.completeSessionSetup();
    else if (!this.linkRequired) this.auth.restoreSession().subscribe({
      next: profile => { if (profile) this.completeSessionSetup(); },
      // A public landing must remain available even when the API cannot check the session.
      error: () => { this.error = 'No pudimos comprobar tu sesión. Revisa la conexión e intenta nuevamente.'; }
    });
  }

  ngOnDestroy(): void {
    this.routeSubscription.unsubscribe();
  }

  continueWithGoogle(): void {
    if (this.authSubmitting) return;
    this.authSubmitting = true; this.error = '';
    const ctx=readPreview();
    countPreviewEvent(ctx, 'signup_started');
    if (this.authMode === 'register') {
      countEvent('signup_started');
      try { sessionStorage.setItem('sarela.registration', String(Date.now() + 600000)); } catch {}
    }
    const attribution=ctx && navigator.doNotTrack!=='1' && location.hostname==='sarelaapp.com'
      ? {product:ctx.product,tags:ctx.tags} : undefined;
    this.auth.googleStart(attribution,ctx?.receipt).pipe(finalize(() => this.authSubmitting = false)).subscribe({
      next: result => location.assign(result.authorizationUrl),
      error: error => this.error = this.message(error)
    });
  }

  linkGoogleAccount(): void {
    if (this.authSubmitting || !this.linkPassword) return;
    this.authSubmitting = true; this.error = '';
    this.auth.linkGoogle(this.linkPassword).pipe(finalize(() => { this.authSubmitting = false; this.linkPassword = ''; })).subscribe({
      next: () => this.auth.refreshCurrent().subscribe({
        next: () => { this.linkRequired = false; this.googleConnected = true; this.completeSessionSetup(); },
        error: error => this.error = this.message(error)
      }),
      error: error => this.error = this.message(error)
    });
  }

  openAccess(mode: 'login' | 'register'): void {
    if (mode === 'login') { try { sessionStorage.removeItem('sarela.registration'); } catch {} }
    this.authMode = mode;
    this.publicView = 'access';
    this.error = '';
    history.replaceState({}, '', location.pathname + location.search + (mode === 'register' ? '#registro' : '#acceso'));
    window.scrollTo({top: 0, behavior: 'instant'});
  }

  returnToLanding(): void {
    const preview = readPreview();
    try { sessionStorage.removeItem('sarela.registration'); } catch {}
    if (preview && !this.auth.user) { clearPreviewPending(); location.assign(previewPage(preview.product)); return; }
    clearPreviewPending();
    takeGoal();
    this.publicView = 'landing';
    this.error = '';
    history.replaceState({}, '', location.pathname + location.search);
    window.scrollTo({top: 0, behavior: 'instant'});
  }

  @HostListener('window:hashchange')
  syncPublicView(): void {
    if (this.auth.user) return;
    const hash = location.hash;
    this.publicView = hash === '#acceso' || hash === '#registro' ? 'access' : 'landing';
    if (this.publicView === 'access') this.authMode = hash === '#registro' ? 'register' : 'login';
  }

  onSignedOut(): void {
    clearPreviewPending();
    this.newAccount = false;
    this.googleConnected = false;
    this.gmailResult = null;
    void this.router.navigateByUrl('/');
    this.returnToLanding();
  }

  private completeSessionSetup(): void {
    if (this.googleConnected) {
      try {
        const expires = Number(sessionStorage.getItem('sarela.registration'));
        sessionStorage.removeItem('sarela.registration');
        if (this.newAccount && expires > Date.now()) countEvent('signup_completed');
      } catch {}
    }
    this.auth.refreshCurrent().subscribe({
      next: () => {
        if (new URLSearchParams(location.search).get('returnUrl') === '/admin' && this.auth.isAdmin) {
          void this.router.navigateByUrl('/admin');
        }
      },
      error: () => {}
    });
    history.replaceState({}, '', location.pathname + location.search);
  }

  private showToast(message: string): void {
    this.toast = message;
    setTimeout(() => this.toast = '', 2600);
  }

  private message(error: any): string {
    if (error?.status === 0) {
      return 'No pudimos conectarnos con Sarela. Intenta nuevamente.';
    }
    return error?.error?.message || 'Algo salio mal. Intenta nuevamente.';
  }
}
