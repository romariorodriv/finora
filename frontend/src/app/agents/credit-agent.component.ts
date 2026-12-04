import { Component } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { HttpClient } from '@angular/common/http';
import { finalize } from 'rxjs';
import { environment } from '../../../environments/environment';

@Component({
 selector:'app-credit-agent', standalone:true, imports:[CommonModule,FormsModule],
 template:`
 <section class="panel credit"><p>AGENTES DE SARELA · PILOTO</p><h1>Buscador de créditos</h1>
 <p>Esta versión comprueba acceso a portales públicos. Todavía no consulta ofertas personales. Usa datos ficticios.</p>
 <form #form="ngForm" (ngSubmit)="search()">
 <label>Nombre de prueba<input name="name" [(ngModel)]="name" required minlength="2" maxlength="120" autocomplete="off"></label>
 <label>DNI de prueba<input name="dni" [(ngModel)]="dni" required pattern="[0-9]{8}" inputmode="numeric" maxlength="8" autocomplete="off"></label>
 <label><input type="checkbox" name="consent" [(ngModel)]="consent"> Autorizo la ejecución de esta prueba sin enviar datos a bancos.</label>
 <button class="primary" [disabled]="form.invalid || !consent || loading">{{loading?'Consultando…':'Buscar créditos'}}</button>
 </form><p role="alert" *ngIf="error">{{error}}</p>
 <div *ngIf="result" aria-live="polite"><p>{{result.message}}</p><article *ngFor="let item of result.results"><strong>{{item.bank}}</strong> — {{item.status==='ERROR'?'No se pudo acceder':'Canal pendiente de validación'}} <a [href]="item.url" target="_blank" rel="noopener noreferrer">Portal oficial</a></article></div></section>`,
 styles:[`.credit{max-width:760px;margin:auto;padding:24px}.credit form{display:grid;gap:16px}.credit label{display:grid;gap:6px}.credit input:not([type=checkbox]){width:100%;padding:12px}.credit article{padding:12px 0;border-bottom:1px solid #ddd}`]
})
export class CreditAgentComponent {
 name=''; dni=''; consent=false; loading=false; error='';
 result?: {message:string;results:{bank:string;status:string;url:string}[]};
 constructor(private http:HttpClient){}
 search(){
 if(this.loading || !this.consent || !/^[0-9]{8}$/.test(this.dni)) return;
 this.loading=true;this.error='';this.result=undefined;
 const body={name:this.name,dni:this.dni,consent:this.consent};
 this.name='';this.dni='';this.consent=false;
 this.http.post<NonNullable<CreditAgentComponent['result']>>(environment.apiBaseUrl+'/agents/credit/search',body)
 .pipe(finalize(()=>this.loading=false)).subscribe({next:r=>this.result=r,error:()=>this.error='No se pudo completar la consulta.'});
 }
}
