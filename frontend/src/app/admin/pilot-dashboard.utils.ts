import type {PilotEvent, PilotProduct} from '../core/models/api.models';

export function eventHits(events:PilotEvent[], event:string, product?:PilotProduct):number {
  return events.reduce((sum,row) => sum + (row.event === event && (!product || row.product === product) ? row.hits : 0),0);
}
export function percentage(value:number, total:number):string {
  // Counts are session aggregates, not unique people. Never hide inconsistent data.
  return total ? (100 * value / total).toFixed(1) + '%' : '—';
}
export function campaignRows(events:PilotEvent[]) {
  const groups = new Map<string,{product:PilotProduct;source:string;medium:string;campaign:string;events:PilotEvent[]}>();
  for(const row of events) {
    const key = JSON.stringify([row.product,row.utm_source,row.utm_medium,row.utm_campaign]);
    let group = groups.get(key);
    if(!group) {
      group = {product:row.product,source:row.utm_source,medium:row.utm_medium,campaign:row.utm_campaign,events:[]};
      groups.set(key,group);
    }
    group.events.push(row);
  }
  return [...groups.values()].map(group => ({...group,
    visits:eventHits(group.events,'product_view'), queries:eventHits(group.events,'visit_started_query'),
    results:eventHits(group.events,'visit_got_result'), signups:eventHits(group.events,'signup_completed'),
    positive:eventHits(group.events,'feedback_yes'), negative:eventHits(group.events,'feedback_no')
  })).sort((a,b)=>b.visits-a.visits);
}

