import { readPreview,takePreview } from './preview-context';
describe('public preview continuation',()=>{
  const key='sarela.preview.pending';
  const fx='sarela.preview.fx';
  const credit='sarela.preview.credit';
  const base={visit:'550e8400-e29b-41d4-a716-446655440000',expires:Date.now()+600000,acquisition:'google'};
  afterEach(()=>{for(const k of [key,fx,credit])sessionStorage.removeItem(k);});
  it('restores FX goal and result exactly once, without an API call',()=>{
    sessionStorage.setItem(key,JSON.stringify('fx'));
    sessionStorage.setItem(fx,JSON.stringify({...base,product:'fx',goal:{currency:'USD',counter:'PEN',amount:100,side:'SELL'},
      result:{quotes:[{company:'Test',url:'https://example.org/',rate:'3.50',counter_amount:'350.00',observed_at:'2026-12-26T00:00:00Z'}],sources_checked:1,unavailable:[]}}));
    const result=takePreview();
    expect(result?.product).toBe('fx');
    if(result?.product==='fx')expect(result.result?.quotes[0].counter_amount).toBe('350.00');
    expect(takePreview()).toBeNull();
  });
  it('rejects unsafe candidate links and strips private execution fields',()=>{
    sessionStorage.setItem(key,JSON.stringify('credit'));
    sessionStorage.setItem(credit,JSON.stringify({...base,product:'credit',goal:{amount:3000,term_months:12},
      result:{search_id:'forged',candidates:[{title:'Bad',domain:'bad',url:'javascript:alert(1)'},{title:'OK',domain:'example.org',url:'https://example.org/'}]}}));
    const result=readPreview();
    if(result?.product==='credit'){expect(result.result?.candidates.length).toBe(1);expect(result.result?.search_id).toBeNull();}
    else fail('Expected credit preview');
  });
  it('does not restore expired context',()=>{
    sessionStorage.setItem(key,JSON.stringify('fx'));
    sessionStorage.setItem(fx,JSON.stringify({...base,product:'fx',expires:Date.now()-1}));
    expect(readPreview()).toBeNull();
  });
});
