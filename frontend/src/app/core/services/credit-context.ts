// One tab, one OAuth round trip. Never put the goal in a URL or analytics.
const key = 'sarela.credit.pending';
const valid = (value: unknown, max: number) =>
  value === null || (typeof value === 'number' && Number.isInteger(value) && value > 0 && value <= max);

export function saveGoal(amount: number | null, term: number | null): boolean {
  if (!valid(amount, 100000000) || !valid(term, 360)) return false;
  try {
    sessionStorage.setItem(key, JSON.stringify({amount, term, expires: Date.now() + 600000}));
  } catch { /* Private browsing can disable storage. Login still works. */ }
  return true;
}

export function takeGoal() {
  try {
    const raw = sessionStorage.getItem(key);
    sessionStorage.removeItem(key);
    if (!raw) return null;
    const goal = JSON.parse(raw);
    if (goal.expires > Date.now() && valid(goal.amount, 100000000) && valid(goal.term, 360)) {
      return {amount: goal.amount as number | null, term: goal.term as number | null};
    }
  } catch { /* Ignore invalid or unavailable storage. */ }
  return null;
}
