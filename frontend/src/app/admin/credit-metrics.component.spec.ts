import {campaignRows, eventHits, percentage} from './pilot-dashboard.utils';
import {PilotEvent} from '../core/models/api.models';

describe('Sarela admin dashboard calculations',()=>{
  const row=(event:string,hits:number,product:'fx'|'credit'='fx',campaign='pilot'):PilotEvent=>({
    product,utm_source:'instagram',utm_medium:'paid_social',utm_campaign:campaign,event,hits
  });
  const events=[row('product_view',7),row('preview_started',8),row('visit_started_query',4),
    row('visit_got_result',3),row('signup_completed',1),row('product_view',5,'credit'),
    row('product_view',2,'fx','friends')];
  it('separates products and counts visits rather than attempts',()=>{
    expect(eventHits(events,'product_view','fx')).toBe(9);
    expect(eventHits(events,'visit_started_query','fx')).toBe(4);
    expect(eventHits(events,'preview_started','fx')).toBe(8);
  });
  it('groups attributed events without mixing products and campaigns',()=>{
    const groups=campaignRows(events);
    expect(groups.length).toBe(3);
    expect(groups[0].visits).toBe(7);
    expect(groups[0].queries).toBe(4);
    expect(groups[0].results).toBe(3);
    expect(groups[0].signups).toBe(1);
  });
  it('handles missing denominators and does not hide inconsistent counts',()=>{
    expect(percentage(0,0)).toBe('—');
    expect(percentage(4,7)).toBe('57.1%');
    expect(percentage(3,2)).toBe('150.0%');
  });
});
