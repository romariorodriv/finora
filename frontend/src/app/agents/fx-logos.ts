export const fallbackLogo = 'fx/exchange.svg';

// Replace entries only with approved local assets. Preview quotes expose the commercial name.
const logos = new Map([
  ['kambista', fallbackLogo],
  ['rextie', fallbackLogo],
  ['anita', fallbackLogo],
  ['cambioseguro', fallbackLogo],
]);

export function providerLogo(company: string): string {
  return logos.get(company.toLowerCase().replace(/[ _-]/g, '')) ?? fallbackLogo;
}
