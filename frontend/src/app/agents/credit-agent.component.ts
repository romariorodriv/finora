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
 <section class="panel credit"><p>AGENTES DE SARELA · PILOTO</p><h1>Tu agente de créditos</h1>
 <p>Investigo canales públicos de préstamos por ti. No solicito ni contrato créditos.</p>
 <button class="primary" (click)="start()" [disabled]="busy">{{job?'Nueva búsqueda':'Activar agente'}}</button>
 <p *ngIf="busy" role="status">Investigando entidades. Puedes permanecer en esta pantalla mientras llegan los resultados.</p>
 <p *ngIf="error" role="alert">{{error}}</p>
 <ng-container *ngIf="job as current">
 <p *ngIf="current.state==='FAILED'">La investigación no pudo completarse. Intenta nuevamente.</p>
 <ng-container *ngIf="current.result as result">
 <h2>Investigación de {{result.results.length}} entidades</h2>
 <p>Posibles requisitos: {{labels(result.candidate_requirements || []) || 'No identificados'}}</p>
 <form *ngIf="current.state==='WAITING_DATA'" #form="ngForm" (ngSubmit)="finish()">
 <h2>¿Cuánto dinero necesitas?</h2><label>Monto en soles <input type="number" name="amount" [(ngModel)]="amount" min="0.01" max="1000000" required></label>
 <label><input type="checkbox" name="consent" [(ngModel)]="consent"> Autorizo preparar mi comparación sin enviar datos a financieras.</label>
 <button class="primary" [disabled]="form.invalid || !consent || finishing">Preparar comparación</button></form>
 <h2 *ngIf="current.state==='COMPLETED'">Tu comparación — S/ {{result.requested_amount | number:'1.2-2'}}</h2>
 <p>Ofertas personalizadas verificadas: {{result.offers_verified}}. Ninguna entidad ha evaluado tu solicitud.</p>
 <article *ngFor="let item of result.results"><strong>{{item.bank}}</strong><p>{{item.status==='ERROR'?'Portal no disponible':'Portal investigado'}} · Oferta no evaluada</p><p>{{item.evaluation_reason || 'Canal pendiente de validación'}}</p><p *ngIf="item.candidate_fields?.length">Campos candidatos: {{labels(item.candidate_fields || [])}}</p><a [href]="item.url" target="_blank" rel="noopener noreferrer">Consultar portal oficial</a></article>
 </ng-container></ng-container></section>`,
 styles:[`.credit{max-width:900px;margin:auto;padding:24px}.credit form{display:grid;gap:12px;margin:20px 0}.credit input[type=number]{display:block;width:100%;padding:10px}.credit article{border-bottom:1px solid #ddd;padding:14px 0}.credit h2{margin-top:24px}`]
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
