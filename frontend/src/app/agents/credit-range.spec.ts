import {matchesPublishedRange} from './credit-range';

describe('Credit public evidence', () => {
  it('requires both ranges from attributed evidence and rejects examples', () => {
    const source = 'https://qa.example/p';
    const row = {matched_range:{source}, public_comparison:{amount:'WITHIN_TEXT_RANGE',term:'UNKNOWN'},
      public_evidence:[{kind:'amount',text:'Desde S/ 100 hasta S/ 9000',source},
        {kind:'term',text:'Hasta 180 días',source}]};
    expect(matchesPublishedRange(row,12)).toBeFalse();
    row.public_comparison.term='OUTSIDE_TEXT_RANGE';
    expect(matchesPublishedRange(row,12)).toBeFalse();
    row.public_comparison.term='WITHIN_TEXT_RANGE';
    row.public_evidence[1].text='De 6 a 24 meses';
    expect(matchesPublishedRange(row,12)).toBeTrue();
    row.public_evidence[0].text='Ejemplo referencial desde S/ 100 hasta S/ 9000';
    expect(matchesPublishedRange(row,12)).toBeFalse();
  });
});
