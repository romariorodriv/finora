import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { MoneyAgentComponent } from './money-agent.component';
import { environment } from '../../environments/environment';

describe('MoneyCambio', () => {
  const base = environment.apiBaseUrl + '/money';
  beforeEach(() =>
    TestBed.configureTestingModule({
      imports: [MoneyAgentComponent],
      providers: [provideHttpClient(), provideHttpClientTesting()],
    }),
  );
  it('compares the selected side without automatically spending AI or submitting exchange', () => {
    const fixture = TestBed.createComponent(MoneyAgentComponent);
    fixture.detectChanges();
    const http = TestBed.inject(HttpTestingController);
    http
      .expectOne(base + '/capabilities')
      .flush({ enabled: true, alerts: false, email: false, discovery: true, whatsapp: false });
    const c = fixture.componentInstance;
    c.chooseSide('SELL');
    c.amount = 500;
    c.compare();
    const req = http.expectOne(base + '/compare');
    expect(req.request.body).toEqual({ currency: 'USD', counter: 'PEN', side: 'SELL', amount: 500 });
    req.flush({
      status: 'QUOTES_FOUND',
      quotes: [
        {
          company: 'Prueba',
          rate: '3.45',
          counter_amount: '1725',
          url: 'https://example.invalid/',
          observed_at: '2026-12-24T17:00:00Z',
        },
      ],
      unavailable: [],
      sources_checked: 1,
    });
    fixture.detectChanges();
    expect(fixture.nativeElement.textContent).toContain('Prueba');
    expect(fixture.nativeElement.textContent).toContain('Recibes aprox.');
    http.verify();
  });
  it('shows a triggered EUR alert with the company and reference price', () => {
    const fixture = TestBed.createComponent(MoneyAgentComponent);
    fixture.detectChanges();
    const http = TestBed.inject(HttpTestingController);
    http
      .expectOne(base + '/capabilities')
      .flush({ enabled: true, alerts: true, email: false, discovery: false, whatsapp: false });
    http
      .expectOne(base + '/alerts')
      .flush([
        {
          id: 'trigger',
          currency: 'EUR',
          counter: 'PEN',
          side: 'BUY',
          condition: 'LTE',
          target: '4.00',
          channel: 'APP',
          state: 'TRIGGERED',
          delivery: 'NONE',
          expires_at: '2027-01-23',
          observed_rate: '3.99',
          company: 'Casa de prueba',
          source_url: 'https://example.invalid/',
          observed_at: '2026-12-26T16:00:00Z',
        },
      ]);
    fixture.componentInstance.tab = 'ALERTS';
    fixture.detectChanges();
    const screen = fixture.nativeElement as HTMLElement;
    expect(screen.textContent).toContain('Casa de prueba');
    expect(screen.textContent).toContain('3.99');
    expect(screen.textContent).toContain('Consultada:');
    expect(screen.textContent).toContain('Precio referencial');
    expect(screen.querySelector('a')?.getAttribute('href')).toBe('https://example.invalid/');
    http.verify();
  });
  it('creates and cancels a threshold owned by the signed-in user', () => {
    const fixture = TestBed.createComponent(MoneyAgentComponent);
    fixture.detectChanges();
    const http = TestBed.inject(HttpTestingController);
    http
      .expectOne(base + '/capabilities')
      .flush({ enabled: true, alerts: true, email: false, discovery: false, whatsapp: false });
    http.expectOne(base + '/alerts').flush([]);
    const c = fixture.componentInstance;
    c.tab = 'ALERTS';
    c.target = 3.4;
    c.createAlert();
    const req = http.expectOne(base + '/alerts');
    expect(req.request.body).toEqual({
      currency: 'USD',
      counter: 'PEN',
      side: 'BUY',
      condition: 'LTE',
      target: 3.4,
      channel: 'APP',
    });
    req.flush({
      ...req.request.body,
      id: 'alert',
      state: 'ACTIVE',
      delivery: 'NONE',
      expires_at: '2027-01-23',
    });
    c.cancel('alert');
    http.expectOne(base + '/alerts/alert').flush(null);
    expect(c.alerts[0].state).toBe('CANCELLED');
    http.verify();
  });
});

describe('Sarela FX results', () => {
  const base = environment.apiBaseUrl + '/money';
  const quote = (company: string, total: string) => ({
    company,
    counter_amount: total,
    rate: String(Number(total) / 100),
    url: 'https://example.org/',
    observed_at: '2026-12-26T16:00:00Z',
  });
  function setup() {
    TestBed.configureTestingModule({
      imports: [MoneyAgentComponent],
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    const fixture = TestBed.createComponent(MoneyAgentComponent);
    const http = TestBed.inject(HttpTestingController);
    fixture.detectChanges();
    http.expectOne(base + '/capabilities').flush({ enabled: true, alerts: true, discovery: true });
    http.expectOne(base + '/alerts').flush([]);
    return { fixture, http, c: fixture.componentInstance, screen: fixture.nativeElement as HTMLElement };
  }
  afterEach(() => TestBed.inject(HttpTestingController).verify());

  for (const side of ['BUY', 'SELL'] as const) {
    it('ranks totals and reuses the ' + side + ' query for alerts', async () => {
      const { fixture, http, c, screen } = setup();
      c.currency = 'EUR';
      c.chooseSide(side);
      c.compare();
      c.compare();
      http
        .expectOne(base + '/compare')
        .flush({
          quotes: [quote('Anita', '360.01'), quote('Rextie', '366.31'), quote('Kambista', '360.01')],
          sources_checked: 3,
          unavailable: [],
        });
      fixture.detectChanges();
      expect(screen.querySelector('.best h3')?.textContent).toBe(side === 'BUY' ? 'Anita' : 'Rextie');
      expect(screen.querySelectorAll('.badge').length).toBe(1);
      expect(screen.querySelector('.summary')?.textContent).toContain('6.30 PEN');
      expect(screen.querySelectorAll('.delta')[1].textContent).toContain(
        side === 'BUY' ? '6.30 PEN más' : '6.30 PEN menos',
      );
      screen.querySelector<HTMLButtonElement>('.primary')!.click();
      fixture.detectChanges();
      expect(c.tab).toBe('ALERTS');
      c.target = 3.6;
      c.createAlert();
      const request = http.expectOne(base + '/alerts');
      expect(request.request.body).toEqual({
        currency: 'EUR',
        counter: 'PEN',
        side,
        target: 3.6,
        condition: side === 'BUY' ? 'LTE' : 'GTE',
        channel: 'APP',
      });
      request.flush({ ...request.request.body, id: 'a', state: 'ACTIVE' });
      c.currency = 'GBP';
      c.normalize();
      c.openCompare();
      fixture.detectChanges();
      screen.querySelector<HTMLButtonElement>('.summary button')!.click();
      fixture.detectChanges();
      await fixture.whenStable();
      expect(c.currency).toBe('EUR');
      expect(c.side).toBe(side);
      expect(screen.querySelector<HTMLInputElement>('.amount')?.value).toBe('100');
    });
  }
  it('renders restored quotes locally with a fallback and no invented savings', () => {
    const { fixture, c, screen } = setup();
    c.preview = {
      product: 'fx',
      visit: '',
      acquisition: '',
      tags: {},
      expires: Date.now() + 10000,
      goal: { side: 'BUY', currency: 'USD', counter: 'PEN', amount: 100 },
      result: {
        status: 'QUOTES_FOUND',
        quotes: [quote('Unknown', '355')],
        sources_checked: 2,
        unavailable: ['Anita'],
      },
    };
    fixture.detectChanges();
    expect(screen.querySelector('img')?.getAttribute('src')).toBe('fx/exchange.svg');
    expect(screen.textContent).toContain('1 cotización disponible');
    expect(screen.textContent).toContain('Anita');
    expect(screen.textContent).not.toContain('Podrías');
  });
  it('offers discovery only after comparison, on demand, and clears it when editing', () => {
    const { fixture, c, http, screen } = setup();
    expect(screen.querySelector('.discovery')).toBeNull();
    c.discover();
    http.expectNone(base + '/discover');

    c.compare();
    http.expectOne(base + '/compare').flush({
      quotes: [quote('Anita', '351')],
      sources_checked: 1,
      unavailable: [],
    });
    fixture.detectChanges();
    expect(screen.querySelector('.discovery h2')?.textContent).toContain('¿Quieres explorar más opciones?');
    expect(screen.textContent).not.toContain('Estas fuentes no incluyen cotizaciones');
    http.expectNone(base + '/discover');

    screen.querySelector<HTMLButtonElement>('.discovery-button')!.click();
    const request = http.expectOne(base + '/discover');
    expect(request.request.body).toEqual({ currency: 'USD', counter: 'PEN' });
    request.flush({ sources: [{ url: 'https://example.org/', domain: 'example.org', title: 'Otra casa' }] });
    fixture.detectChanges();
    expect(screen.querySelector('.discovery-results a')?.textContent).toContain('Otra casa');
    expect(screen.textContent).toContain('Estas fuentes no incluyen cotizaciones ni se usan para alertas.');

    c.edit();
    fixture.detectChanges();
    expect(screen.querySelector('.discovery')).toBeNull();
    expect(c.sources).toEqual([]);
  });
  it('offers discovery when a completed comparison returns no quotes', () => {
    const { fixture, c, http, screen } = setup();
    c.compare();
    http.expectOne(base + '/compare').flush({ quotes: [], sources_checked: 1, unavailable: ['Anita'] });
    fixture.detectChanges();
    expect(screen.querySelector('.discovery-button')).not.toBeNull();
    http.expectNone(base + '/discover');
  });
  it('rejects invalid input and handles empty results and failed retries', () => {
    const { fixture, c, http, screen } = setup();
    c.amount = 0;
    c.compare();
    c.amount = 100;
    c.counter = 'USD';
    c.compare();
    http.expectNone(base + '/compare');
    c.counter = 'PEN';
    c.compare();
    http.expectOne(base + '/compare').flush({ quotes: [], unavailable: ['Anita'], sources_checked: 1 });
    fixture.detectChanges();
    expect(screen.textContent).toContain('No encontramos cotizaciones');
    c.edit();
    c.compare();
    http.expectOne(base + '/compare').error(new ProgressEvent('error'));
    fixture.detectChanges();
    expect(screen.querySelector('[role=alert]')?.textContent).toContain('Inténtalo');
  });
});
