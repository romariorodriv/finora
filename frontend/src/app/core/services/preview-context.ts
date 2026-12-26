import { environment } from '../../../environments/environment';
import { CreditSearchResult } from '../models/api.models';

export type Campaign = Partial<Record<'utm_source'|'utm_medium'|'utm_campaign'|'utm_content', string>>;
declare global { interface Window { sarelaTags?: Campaign } }

export function safeTags(raw:Campaign|undefined):Campaign {
  const result:Campaign={};
  if(navigator.doNotTrack!=='1'){
    for(const key of ['utm_source','utm_medium','utm_campaign','utm_content'] as const){
      const value=raw?.[key];
      if(typeof value==='string' && /^[a-z][a-z0-9_-]{0,47}$/.test(value))result[key]=value;
    }
  }
  return result;
}

export type PreviewProduct = 'credit' | 'fx';
export interface FxGoal {currency:'USD';counter:'PEN';side:'BUY'|'SELL';amount:number;}
export interface FxPreview {status:string;quotes:{company:string;url:string;rate:string;counter_amount:string;observed_at:string}[];unavailable:string[];sources_checked:number;}
export type PreviewContext = {
  product:'credit'; expires:number; visit:string; acquisition:string; tags:Campaign; receipt?:string;
  goal:{amount:number;term_months:number}|null;result:CreditSearchResult|null;
} | {
  product:'fx'; expires:number; visit:string; acquisition:string; tags:Campaign; receipt?:string;
  goal:FxGoal|null; result:FxPreview|null;
};
const pending = 'sarela.preview.pending';
const validNumber = (v:unknown,max:number) => typeof v==='number' && Number.isFinite(v) && v>0 && v<=max;
const https = (v:unknown) => {
  if(typeof v!=='string' || v.length>1000)return false;
  try{const u=new URL(v);return u.protocol==='https:'&&!u.username&&!u.password;}catch{return false;}
};
export function readPreview():PreviewContext|null {
  try {
    const product=JSON.parse(sessionStorage.getItem(pending) || 'null');
    if(product!=='credit'&&product!=='fx')return null;
    const ctx=JSON.parse(sessionStorage.getItem('sarela.preview.'+product)||'null');
    if(!ctx||ctx.product!==product||!Number.isFinite(ctx.expires)||ctx.expires<=Date.now()
      ||ctx.expires>Date.now()+600000||!(/^[a-f0-9-]{36}$/i.test(ctx.visit)))return null;
    const receipt=typeof ctx.result?.receipt==='string' && /^[a-z0-9.-]{1,180}$/.test(ctx.result.receipt)
      ?ctx.result.receipt:undefined;
    const common={receipt,tags:safeTags(ctx.tags),expires:ctx.expires,visit:ctx.visit,acquisition:['google','meta','other'].includes(ctx.acquisition)?ctx.acquisition:'direct'};
    const g=ctx.goal, r=ctx.result;
    if(product==='credit'){
      const goal=g&&validNumber(g.amount,100000000)&&Number.isInteger(g.amount)&&validNumber(g.term_months,360)&&Number.isInteger(g.term_months)
        ? {amount:g.amount,term_months:g.term_months}:null;
      const candidates=goal&&Array.isArray(r?.candidates)?r.candidates.slice(0,3)
        .filter((c:any)=>c&&https(c.url)&&typeof c.domain==='string'&&typeof c.title==='string')
        .map((c:any)=>({url:c.url,domain:c.domain.slice(0,253),title:c.title.slice(0,300)})):null;
      return {...common,product,goal,result:candidates?{status:candidates.length?'CANDIDATES_FOUND':'NO_REVIEWABLE_CANDIDATES',
        candidates,search_id:null,discovery_source:'MEMORY',api_requests:0,total_tokens:0,submitted:false}:null};
    }
    const goal:FxGoal|null=g&&g.currency==='USD'&&g.counter==='PEN'&&['BUY','SELL'].includes(g.side)&&validNumber(g.amount,1000000)
      ? {currency:'USD',counter:'PEN',side:g.side,amount:g.amount}:null;
    const rows=goal&&Array.isArray(r?.quotes)?r.quotes.slice(0,5).filter((q:any)=>q&&https(q.url)&&typeof q.company==='string'&&
      typeof q.rate==='string'&&validNumber(Number(q.rate),100000)&&typeof q.counter_amount==='string'&&Number.isFinite(Number(q.counter_amount))&&
      typeof q.observed_at==='string'&&Number.isFinite(Date.parse(q.observed_at))).map((q:any)=>({company:q.company.slice(0,100),url:q.url,
        rate:q.rate,counter_amount:q.counter_amount,observed_at:q.observed_at})):null;
    return {...common,product,goal,result:rows?{status:rows.length?'QUOTES_FOUND':'NO_QUOTES',quotes:rows,
       unavailable:Array.isArray(r.unavailable)?r.unavailable.slice(0,5).filter((s:any)=>typeof s==='string').map((s:string)=>s.slice(0,100)):[],
       sources_checked:Number.isInteger(r.sources_checked)?Math.min(5,Math.max(0,r.sources_checked)):0}:null};
  } catch{return null;}
}
export function clearPreviewPending(){try{sessionStorage.removeItem(pending);}catch{}}
export function takePreview(){const value=readPreview();clearPreviewPending();if(value){try{sessionStorage.removeItem('sarela.preview.'+value.product);}catch{}}return value;}
export function previewPage(product:PreviewProduct){return product==='credit'?'/sarela-credit.html#consulta':'/sarela-moneycambio.html#consulta';}
export function countPreviewEvent(ctx:PreviewContext|null,event:string){
  if(!ctx||location.hostname!=='sarelaapp.com'||navigator.doNotTrack==='1')return;
  void fetch(environment.apiBaseUrl+'/public/events',{method:'POST',credentials:'omit',keepalive:true,referrerPolicy:'no-referrer',
    headers:{'Content-Type':'application/json'},body:JSON.stringify({product:ctx.product,visit:ctx.visit,event,tags:ctx.tags,acquisition:ctx.acquisition})}).catch(()=>{});
}

export function countCampaignLanding(){
  if(location.hostname!=='sarelaapp.com'||navigator.doNotTrack==='1')return;
  const tags=safeTags(window.sarelaTags);
  if(!Object.keys(tags).length)return;
  const key='sarela.landing.visit';
  let visit=crypto.randomUUID();
  try{
    const saved=JSON.parse(sessionStorage.getItem(key)||'null');
    if(saved?.expires>Date.now() && JSON.stringify(saved.tags)===JSON.stringify(tags)) visit=saved.visit;
    else sessionStorage.setItem(key,JSON.stringify({visit,tags,expires:Date.now()+600000}));
  }catch{}
  void fetch(environment.apiBaseUrl+'/public/events',{method:'POST',credentials:'omit',keepalive:true,referrerPolicy:'no-referrer',
    headers:{'Content-Type':'application/json'},body:JSON.stringify({product:'home',visit,event:'landing_view',tags})}).catch(()=>{});
}
