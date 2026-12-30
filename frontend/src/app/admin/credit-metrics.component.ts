import {Component, inject, OnDestroy} from '@angular/core';
import {CommonModule} from '@angular/common';
import {FormsModule} from '@angular/forms';
import {Subscription, forkJoin} from 'rxjs';
import {ApiService} from '../core/services/api.service';
import {eventHits,percentage,campaignRows} from './pilot-dashboard.utils';
import {AdminUsers, AdminCreditFeedback, PilotProduct, PilotReport, ResearchMetrics, ratingReasons} from '../core/models/api.models';

type Tab = 'overview' | 'campaigns' | 'feedback' | 'users' | 'history';
export const productNames: Record<PilotProduct,string> = {credit:'Sarela Credit',fx:'Sarela FX',home:'Inicio'};
export const pilotReasons: Record<string,string> = {
  coverage:'Faltaron opciones', incorrect:'Información incorrecta', unclear:'Difícil de entender',
  slow:'Demoró demasiado', irrelevant:'No era lo que buscaba', other:'Otro motivo'
};

@Component({
  selector:'app-credit-metrics', standalone:true,
  imports:[CommonModule,FormsModule],
  templateUrl:'./credit-metrics.component.html',
  styleUrl:'./credit-metrics.component.css'
})
export class CreditMetricsComponent implements OnDestroy {
  private api = inject(ApiService);
  private request?:Subscription;
  tab:Tab = 'overview';
  tabs:{id:Tab;label:string}[] = [
    {id:'overview',label:'Resumen'},{id:'campaigns',label:'Campañas'},
    {id:'feedback',label:'Feedback'},{id:'users',label:'Usuarios'},{id:'history',label:'Histórico'}
  ];
  product = '';
  traffic = 'external';
  campaign = '*';
  source = '*';
  start = '';
  end = '';
  offset = 0;
  userOffset = 0;
  report?:PilotReport;
  users?:AdminUsers;
  history?:ResearchMetrics;
  creditFeedback?:AdminCreditFeedback;
  creditOffset=0;
  loading = false;
  error = '';
  applied:Record<string,string> = {};
  names = productNames;
  reasons = pilotReasons;
  legacyReasons:Record<string,string> = ratingReasons;
  rate = percentage;
  stages = [
    {key:'product_view',label:'Visitas de producto'},
    {key:'visit_started_query',label:'Visitas que iniciaron consulta'},
    {key:'visit_got_result',label:'Visitas que obtuvieron resultado'},
    {key:'signup_after_result',label:'Registros después del resultado'}
  ];
  products:PilotProduct[] = ['credit','fx'];
  ngOnInit(){ this.apply(); }
  ngOnDestroy(){ this.request?.unsubscribe(); }
  selectTab(tab:Tab) {
    this.tab = tab;
    if(tab==='users') this.loadUsers(0);
    else if(tab==='history') this.loadHistory();
    else this.apply();
  }
  private startRequest() {this.request?.unsubscribe();this.loading=true;this.error='';}
  private failed() {this.loading=false;this.error='No pudimos cargar los datos. Intenta actualizar.';}
  apply() {
    const params:Record<string,string>={traffic:this.traffic};
    if(this.product) params['product']=this.product;
    if(this.campaign!=='*') params['campaign']=this.campaign;
    if(this.source!=='*') params['source']=this.source;
    if(this.start) params['start']=this.start;
    if(this.end) params['end']=this.end;
    this.applied=params;
    this.loadReport(0);
  }
  clearFilters(){
    this.product='';this.traffic='external';this.campaign='*';this.source='*';this.start='';this.end='';
    this.apply();
  }
  loadReport(offset:number) {
    this.startRequest();this.offset=offset;this.report=undefined;
    this.request=this.api.adminPilot({...this.applied,offset:String(offset)}).subscribe({
      next:data=>{this.report=data;this.loading=false;this.start=data.start;this.end=data.end;},
      error:()=>this.failed()
    });
  }
  loadUsers(offset:number) {
    this.startRequest();this.userOffset=offset;this.users=undefined;
    this.request=this.api.adminUsers(offset).subscribe({
      next:data=>{this.users=data;this.loading=false;}, error:()=>this.failed()
    });
  }
  loadHistory(offset=0){
    this.startRequest();this.history=undefined;this.creditFeedback=undefined;this.creditOffset=offset;
    this.request=forkJoin({history:this.api.creditMetrics(),feedback:this.api.adminCreditFeedback(offset)}).subscribe({
      next:data=>{this.history=data.history;this.creditFeedback=data.feedback;this.loading=false;},error:()=>this.failed()
    });
  }
  refresh(){
    if(this.tab==='users') this.loadUsers(this.userOffset);
    else if(this.tab==='history') this.loadHistory();
    else this.apply();
  }
  hits(event:string,product?:PilotProduct) {return eventHits(this.report?.events??[],event,product);}
  get selectedProducts(){return this.applied['product'] ? this.products.filter(p=>p===this.applied['product']) : this.products;}
  get visits(){return this.selectedProducts.reduce((sum,p)=>sum+this.hits('product_view',p),0);}
  get queries(){return this.selectedProducts.reduce((sum,p)=>sum+this.hits('visit_started_query',p),0);}
  get results(){return this.selectedProducts.reduce((sum,p)=>sum+this.hits('visit_got_result',p),0);}
  get campaigns(){return campaignRows(this.report?.events??[]);}
  get campaignOptions(){return [...new Set(this.report?.options.map(o=>o.utm_campaign)??[])].filter(Boolean).sort();}
  get sourceOptions(){return [...new Set(this.report?.options.map(o=>o.utm_source)??[])].filter(Boolean).sort();}
  get activeFilters(){return this.applied['traffic']==='qa'?'Solo pruebas etiquetadas':this.applied['traffic']==='all'?'Incluye pruebas':'Excluye pruebas etiquetadas';}
  barWidth(value:number,total:number){return total?Math.min(100,100*value/total):0;}
}
