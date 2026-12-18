import { TestBed } from '@angular/core/testing';
import { CreditAgentComponent } from './credit-agent.component';

describe('Credit reset baseline', () => {
  it('preserves the intake layout without submitting or collecting data', () => {
    const fixture = TestBed.createComponent(CreditAgentComponent);
    fixture.detectChanges();
    const root = fixture.nativeElement as HTMLElement;
    expect(root.querySelector<HTMLInputElement>('#credit-amount')?.disabled).toBeTrue();
    expect(root.querySelector<HTMLInputElement>('#credit-term')?.disabled).toBeTrue();
    expect(root.querySelector<HTMLButtonElement>('button')?.disabled).toBeTrue();
    expect(root.querySelector('[role="status"]')?.textContent).toContain('temporalmente desactivadas');
    expect(root.querySelector('form')).toBeNull();
  });
});
