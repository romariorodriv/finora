interface RangeRow {
  public_comparison?: {amount: string; term: string};
  matched_range?: {source: string} | null;
  public_evidence?: {kind: string; text: string; source: string}[];
}

// Older saved results may have only the amount classification.
export function matchesPublishedRange(row: RangeRow, months?: number | null): boolean {
  const source = row.matched_range?.source;
  if (!source?.startsWith('https://') || row.public_comparison?.amount !== 'WITHIN_TEXT_RANGE'
      || row.public_comparison.term === 'OUTSIDE_TEXT_RANGE') return false;
  const evidence = row.public_evidence?.filter(e => e.source === source) ?? [];
  const published = (text: string) => !/ejemplo|referencial|ilustrativ|simulaci[oó]n|representativ/i.test(text);
  if (!evidence.some(e => e.kind === 'amount' && published(e.text))) return false;
  if (!months) return true;
  return row.public_comparison.term === 'WITHIN_TEXT_RANGE' && evidence.some(e =>
    e.kind === 'term' && published(e.text) && /\bmeses\b/i.test(e.text));
}
