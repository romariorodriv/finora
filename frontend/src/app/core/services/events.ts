import { environment } from '../../../environments/environment';

export type ProductEvent = 'landing_view' | 'credit_cta_click' | 'credit_demo_view' |
  'signup_started' | 'signup_completed' | 'credit_search_started' | 'credit_search_completed' |
  'credit_search_failed' | 'credit_source_clicked' | 'credit_feedback_submitted' | 'credit_repeat_search';

// Only the event name. No identifiers, cookies, route, referrer, goal or free text.
export function countEvent(event: ProductEvent) {
  if (location.hostname !== 'sarelaapp.com' || navigator.doNotTrack === '1') return;
  void fetch(environment.apiBaseUrl + '/credit/events', {
    method: 'POST', credentials: 'omit', referrerPolicy: 'no-referrer', keepalive: true,
    headers: {'Content-Type':'application/json'}, body: JSON.stringify({event})
  }).catch(() => { /* Measurements must never interrupt the user's action. */ });
}
