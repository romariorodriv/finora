import { Component, OnDestroy } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { HttpClient } from '@angular/common/http';
import { Subscription, timer, switchMap, exhaustMap, takeWhile, finalize } from 'rxjs';
import { environment } from '../../environments/environment';

interface EntityResult {bank:string; status:string; url:string; candidate_fields?:string[]; offer_status?:string; evaluation_reason?:string;}
interface Job {id:string;state:string;result?:{results:EntityResult[];candidate_requirements?:string[];offers_verified:number;requested_amount?:number;message:string};}

@Component({
 selector:'app-credit-agent', standalone:true, imports:[CommonModule,FormsModule],
 template:`
 <section class="credit"><header class="credit-header"><p class="credit-kicker">SARELA CREDIT · PILOTO</p><h1>Tu agente de créditos</h1></header>
 <p>Investigo canales públicos de préstamos por ti. No solicito ni contrato créditos.</p>
 <button class="primary" (click)="start()" [disabled]="busy || finishing">{{job?'Nueva búsqueda':'Activar agente'}}</button>
 <p class="credit-progress" *ngIf="busy" role="status">Investigando entidades. Puedes permanecer en esta pantalla mientras llegan los resultados.</p>
 <p *ngIf="error" role="alert">{{error}}</p>
 <ng-container *ngIf="job as current">
 <p *ngIf="current.state==='FAILED'">La investigación no pudo completarse. Intenta nuevamente.</p>
 <ng-container *ngIf="current.result as result">
 <h2>Investigación de {{result.results.length}} entidades</h2>
 <p>Posibles requisitos: {{labels(result.candidate_requirements || []) || 'No identificados'}}</p>
 <form *ngIf="current.state==='WAITING_DATA'" #form="ngForm" (ngSubmit)="finish()">
 <h2>¿Cuánto dinero necesitas?</h2><label>Monto en soles <input type="number" name="amount" [(ngModel)]="amount" min="0.01" max="1000000" required></label>
 <label class="credit-consent"><input type="checkbox" name="consent" [(ngModel)]="consent"> Autorizo preparar mi comparación sin enviar datos a financieras.</label>
 <button class="primary" [disabled]="form.invalid || !consent || finishing">Preparar comparación</button></form>
 <h2 *ngIf="current.state==='COMPLETED'">Tu comparación — S/ {{result.requested_amount | number:'1.2-2'}}</h2>
 <p>Ofertas personalizadas verificadas: {{result.offers_verified}}. Ninguna entidad ha evaluado tu solicitud.</p>
 <article class="credit-entity" *ngFor="let item of result.results"><strong>{{item.bank}}</strong><p>{{item.status==='ERROR'?'Portal no disponible':'Portal investigado'}} · Oferta no evaluada</p><p>{{item.evaluation_reason || 'Canal pendiente de validación'}}</p><p *ngIf="item.candidate_fields?.length">Campos candidatos: {{labels(item.candidate_fields || [])}}</p><a [href]="item.url" target="_blank" rel="noopener noreferrer">Consultar portal oficial</a></article>
 </ng-container></ng-container></section>`,
 styles:[`.credit{max-width:900px;margin:auto;padding:clamp(16px,3vw,30px);border:1px solid #e0e7e2;border-radius:22px;background:white;color:#0c1a30}.credit-header h1{font-size:clamp(28px,4vw,40px);letter-spacing:-.04em;margin:0 0 12px}.credit-kicker{font-size:11px;font-weight:700;letter-spacing:.12em;color:#397259}.credit p{line-height:1.55;color:#52635b}.credit form{display:grid;gap:14px;margin:24px 0;background:#f5f8f6;padding:20px;border-radius:16px}.credit input[type=number]{display:block;width:100%;max-width:320px;padding:10px}.credit .credit-consent{display:flex;align-items:flex-start;gap:10px;font-size:13px;line-height:1.5}.credit .credit-consent input{appearance:auto;flex:0 0 18px;width:18px!important;height:18px!important;min-height:0!important;margin:2px 0 0;accent-color:#17623f}.credit .credit-entity{border:1px solid #e0e7e2;border-radius:14px;padding:16px;margin:12px 0}.credit h2{font-size:22px;margin:24px 0 10px}.credit form h2{margin:0}.credit a{color:#17623f;font-weight:600}.credit-progress{padding:12px;border-left:3px solid #00a86b;background:#f5f8f6}.credit button{min-height:44px}.credit form button{justify-self:start}@media(max-width:600px){.credit form{padding:14px}.credit form button{width:100%}}`]
})
export class CreditAgentComponent implements OnDestroy {
 job?:Job;busy=false;finishing=false;error='';amount:number|null=null;consent=false;
 private polling?:Subscription;private completion?:Subscription;
 private url=environment.apiBaseUrl+'/agents/credit/jobs';
 private names:Record<string,string>={dni:'DNI',name:'Nombre',email:'Correo',phone:'Celular',birth_date:'Fecha de nacimiento',income:'Ingresos',amount:'Monto',employment:'Situación laboral'};
 constructor(private http:HttpClient){}
 labels(fields:string[]){return fields.map(f=>this.names[f]||f).join(', ');}
 start(){if(this.busy||this.finishing)return;this.polling?.unsubscribe();this.job=undefined;this.amount=null;this.consent=false;this.error='';this.busy=true;
 this.polling=this.http.post<Job>(this.url,{}).pipe(switchMap(initial=>{this.job=initial;return timer(0,2000).pipe(exhaustMap(()=>this.http.get<Job>(this.url+'/'+initial.id)),takeWhile(j=>j.state==='INVESTIGATING',true));}),finalize(()=>this.busy=false)).subscribe({next:j=>this.job=j,error:()=>this.error='No se pudo investigar. Intenta nuevamente.'});}
 finish(){if(!this.job||this.job.state!=='WAITING_DATA'||!this.amount||this.amount<=0||!this.consent||this.finishing)return;this.finishing=true;this.error='';
 this.completion=this.http.post<Job>(this.url+'/'+this.job.id+'/finish',{amount:this.amount,consent:true}).pipe(finalize(()=>this.finishing=false)).subscribe({next:j=>{this.job=j;this.amount=null;this.consent=false;},error:()=>this.error='No se pudo completar la comparación.'});}
 ngOnDestroy(){this.polling?.unsubscribe();this.completion?.unsubscribe();}
}
