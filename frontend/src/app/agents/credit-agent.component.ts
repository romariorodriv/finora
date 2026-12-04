import { Component } from '@angular/core';
import { CommonModule } from '@angular/common';
import { HttpClient } from '@angular/common/http';
import { finalize } from 'rxjs';
import { environment } from '../../environments/environment';

interface EntityResult {
 bank: string; status: string; url: string;
 candidate_fields?: string[]; offer_status?: string;
}
interface Discovery {
 mode: string; message: string; results: EntityResult[];
 candidate_requirements?: string[]; offers_verified?: number;
}

@Component({
 selector:'app-credit-agent', standalone:true, imports:[CommonModule],
 template:`
 <section class="panel credit">
 <p class="eyebrow">AGENTES DE SARELA · PILOTO</p>
 <h1>Tu agente de créditos</h1>
 <p>Investigamos canales de préstamos por ti, sin abrir ventanas en tu dispositivo.</p>
 <p>En esta etapa no se solicitan datos personales ni se evalúa tu acceso a créditos.</p>
 <button class="primary" (click)="search()" [disabled]="loading">{{loading?'Investigando…':result?'Actualizar investigación':'Activar agente'}}</button>
 <p *ngIf="loading" role="status">Visitando entidades y analizando posibles requisitos. No se está enviando ninguna solicitud.</p>
 <p role="alert" *ngIf="error">{{error}}</p>
 <div *ngIf="result" aria-live="polite">
 <h2>Resumen de investigación</h2>
 <div class="metrics">
 <div><strong>{{result.results.length}}</strong><span>Entidades revisadas</span></div>
 <div><strong>{{accessible}}</strong><span>Portales accesibles</span></div>
 <div><strong>{{result.offers_verified || 0}}</strong><span>Ofertas verificadas</span></div>
 </div>
 <p>{{result.message}}</p>
 <h2>Posibles datos necesarios</h2>
 <p *ngIf="!result.candidate_requirements?.length">Aún no se identificaron campos relevantes.</p>
 <ul><li *ngFor="let field of result.candidate_requirements">{{label(field)}}</li></ul>
 <p>Estos requisitos son candidatos detectados en páginas públicas; no representan requisitos confirmados. No ingreses datos reales todavía.</p>
 <h2>Comparación de entidades</h2>
 <article *ngFor="let item of result.results">
 <strong>{{item.bank}}</strong>
 <span>{{item.status==='ERROR'?'Acceso no disponible':'Canal pendiente de validación'}}</span>
 <p>Oferta personalizada: no evaluada.</p>
 <p *ngIf="item.candidate_fields?.length">Campos detectados: {{fieldLabels(item.candidate_fields || [])}}</p>
 <a [href]="item.url" target="_blank" rel="noopener noreferrer">Portal oficial</a>
 </article>
 </div>
 </section>`,
 styles:[`.credit{max-width:900px;margin:auto;padding:24px}.eyebrow{font-size:12px;letter-spacing:.08em}.metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:12px;margin:16px 0}.metrics div{border:1px solid #ddd;border-radius:12px;padding:16px;display:grid;gap:6px}.metrics strong{font-size:28px}.credit article{padding:16px 0;border-bottom:1px solid #ddd}.credit article span{display:block;margin-top:6px}.credit h2{margin-top:24px}`]
})
export class CreditAgentComponent {
 loading=false;error='';result?:Discovery;
 private labels:Record<string,string>={dni:'DNI',name:'Nombre y apellidos',email:'Correo electrónico',phone:'Celular',birth_date:'Fecha de nacimiento',income:'Ingresos',amount:'Monto solicitado',employment:'Situación laboral'};
 constructor(private http:HttpClient){}
 get accessible(){return this.result?.results.filter(x=>x.status==='CHANNEL_REVIEW_REQUIRED').length || 0;}
 label(field:string){return this.labels[field] || field;}
 fieldLabels(fields:string[]){return fields.map(f=>this.label(f)).join(', ');}
 search(){
 if(this.loading)return;
 this.loading=true;this.error='';this.result=undefined;
 this.http.post<Discovery>(environment.apiBaseUrl+'/agents/credit/search',{consent:true})
 .pipe(finalize(()=>this.loading=false)).subscribe({next:r=>this.result=r,error:()=>this.error='No se pudo completar la investigación.'});
 }
}
