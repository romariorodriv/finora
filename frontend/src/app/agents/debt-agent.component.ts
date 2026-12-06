import { Component } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { HttpClient } from '@angular/common/http';
import { finalize } from 'rxjs';
import { environment } from '../../environments/environment';
interface Debt { creditor:string; balance:number|null; payment:number|null; rate:number|null; due:string; }
interface Result { total:number; payments:number|null; available:number|null; missing:string[]; reply:string; }
@Component({selector:'app-debt-agent',standalone:true,imports:[CommonModule,FormsModule],template:`
<section class="debt">
  <p class="kicker">SARELA DEBT · MARCHA BLANCA</p><h1>Ordenemos tus deudas</h1>
  <p>Cuéntame lo que debes. No necesitas completar todos los datos para empezar.</p>
  <p class="reply" aria-live="polite">{{result?.reply || 'Empecemos por tus préstamos, tarjetas o deudas con personas.'}}</p>
  <form (ngSubmit)="add()" class="panel">
    <label>¿A quién debes?<input name="creditor" [(ngModel)]="draft.creditor" maxlength="100" required></label>
    <label>Saldo pendiente (S/)<input name="balance" type="number" min="0" max="100000000" step="0.01" [(ngModel)]="draft.balance" required></label>
    <label>Cuota mensual (opcional)<input name="payment" type="number" min="0" step="0.01" [(ngModel)]="draft.payment"></label>
    <label>Tasa anual % (opcional)<input name="rate" type="number" min="0" [(ngModel)]="draft.rate"></label>
    <label>Próximo vencimiento (opcional)<input name="due" type="date" [(ngModel)]="draft.due"></label>
    <button type="submit" [disabled]="busy">Agregar deuda</button>
  </form>
  <article class="entry" *ngFor="let d of debts; index as i"><div><strong>{{d.creditor}}</strong><p>{{d.balance | currency:'PEN':'S/ '}} · {{d.payment===null?'Cuota pendiente de confirmar':(d.payment | currency:'PEN':'S/ ')+' al mes'}}</p></div><button type="button" [disabled]="busy" (click)="remove(i)">Quitar</button></article>
  <form class="panel" (ngSubmit)="analyze()">
    <label>Ingresos mensuales (S/)<input name="income" type="number" min="0" step="0.01" [(ngModel)]="income"></label>
    <label>Gastos esenciales sin cuotas (S/)<input name="expenses" type="number" min="0" step="0.01" [(ngModel)]="expenses"></label>
    <label class="consent"><input type="checkbox" name="consent" [(ngModel)]="consent"> Autorizo el análisis de estos datos para organizar mis deudas.</label>
    <button [disabled]="busy || !consent || !debts.length">{{busy?'Analizando…':'Analizar mi situación'}}</button>
  </form>
  <p role="alert" *ngIf="error">{{error}}</p>
  <section *ngIf="result" class="panel"><h2>Tu situación al día de hoy</h2><strong>Deuda total: {{result.total | currency:'PEN':'S/ '}}</strong><p>Cuotas: {{result.payments===null?'Por confirmar':(result.payments | currency:'PEN':'S/ ')}}</p><p>Presupuesto disponible antes de cuotas: {{result.available===null?'Por confirmar':(result.available | currency:'PEN':'S/ ')}}</p><p *ngIf="result.missing.length">Falta confirmar: {{result.missing.join(', ')}}</p></section>
  <small>Esta versión usa datos que registras tú y no los conserva al cerrar sesión o recargar. No consulta centrales de riesgo, no lee archivos ni realiza pagos.</small>
</section>`,styles:[`
:host{display:block}.debt{max-width:760px;margin:auto;padding:24px 16px;color:#0b0b0b}.kicker{font-size:12px;letter-spacing:.08em;color:#007a50;font-weight:700}.debt h1{font-size:clamp(26px,4vw,40px);margin:8px 0}.debt p{line-height:1.5}.reply,.panel,.entry{border:1px solid #dce5df;border-radius:16px;padding:16px;margin:16px 0;background:#fff}.panel{display:grid;gap:12px;grid-template-columns:repeat(auto-fit,minmax(190px,1fr))}.panel h2,.panel p,.panel strong,.panel .consent{grid-column:1/-1}.panel label{display:grid;gap:6px;font-size:14px}.panel input:not([type=checkbox]){min-width:0;width:100%;box-sizing:border-box;padding:10px;border:1px solid #aabbb2;border-radius:8px;font:inherit}.panel .consent{display:flex;align-items:center}.debt button{background:#007a50;color:white;border:0;border-radius:10px;padding:12px;font:inherit;cursor:pointer}.debt button:disabled{opacity:.55;cursor:default}.entry{display:flex;align-items:center;justify-content:space-between;gap:12px;overflow-wrap:anywhere}.entry p{margin:4px 0}.debt small{color:#4a4a4a}
`]})
export class DebtAgentComponent {
  debts:Debt[]=[]; draft:Debt=this.empty(); income:number|null=null; expenses:number|null=null; consent=false; busy=false; error=''; result?:Result;
  constructor(private http:HttpClient){}
  empty():Debt{return {creditor:'',balance:null,payment:null,rate:null,due:''};}
  add(){if(!this.draft.creditor.trim()||this.draft.balance===null||!Number.isFinite(this.draft.balance)||this.draft.balance<0||this.debts.length>=100)return;this.debts.push({...this.draft,creditor:this.draft.creditor.trim()});this.draft=this.empty();this.result=undefined;}
  remove(i:number){this.debts.splice(i,1);this.result=undefined;}
  analyze(){if(!this.consent||this.busy||!this.debts.length)return;this.busy=true;this.error='';this.result=undefined;this.http.post<Result>(environment.apiBaseUrl+'/agents/debt/analyze',{debts:this.debts,income:this.income,expenses:this.expenses}).pipe(finalize(()=>this.busy=false)).subscribe({next:r=>this.result=r,error:()=>this.error='No pude analizar los datos. Revisa los montos o inténtalo nuevamente.'});}
}
