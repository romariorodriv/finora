import { Component, EventEmitter, OnDestroy, OnInit, Output, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { HttpClient } from '@angular/common/http';
import { Subscription, finalize } from 'rxjs';
import { environment } from '../../environments/environment';

export interface CreditTask {
  id: string;
  objective: {amount?:number; term_months?:number; purpose?:string};
  status: string;
  quality?: string;
  createdAt: string;
  cancellable: boolean;
}

@Component({
  selector:'app-credit-history',
  imports:[CommonModule],
  template: `
    <section class="view task-list">
      <h1>Mis trabajos</h1>
      <button type="button" class="ghost" (click)="load(page)" [disabled]="loading">Actualizar</button>
      <p *ngIf="loading" role="status">Cargando investigaciones…</p>
      <p *ngIf="error" role="alert">{{error}}</p>
      <p *ngIf="!loading && !error && !rows.length">No hay investigaciones en esta página.</p>
      <article class="panel" *ngFor="let row of rows">
        <h2>{{row.objective.amount ? ('S/ '+(row.objective.amount | number:'1.0-2')) : 'Investigación de crédito'}} <span *ngIf="row.objective.term_months">· {{row.objective.term_months}} meses</span></h2>
        <p>{{labels[row.status] || row.status}}<span *ngIf="row.quality==='PARTIAL'"> · Resultado parcial</span> · {{row.createdAt | date:'short'}}</p>
        <button type="button" class="primary" (click)="openTask.emit(row)">Ver investigación</button>
      </article>
      <button class="ghost" type="button" [disabled]="loading||page===0" (click)="load(page-1)">Anterior</button>
      <button class="ghost" type="button" [disabled]="loading||rows.length<12" (click)="load(page+1)">Siguiente</button>
    </section>`,
  styles:[`.task-list{max-width:850px;margin:auto;display:grid;gap:14px}.task-list article{padding:18px;min-width:0}.task-list h2{font-size:1.15rem}.task-list button{justify-self:start}.task-list h1{font-size:1.8rem}`]
})
export class CreditHistoryComponent implements OnInit,OnDestroy {
  @Output() openTask=new EventEmitter<CreditTask>();
  private http=inject(HttpClient);
  private request?:Subscription;
  private timer?:ReturnType<typeof setTimeout>;
  rows:CreditTask[]=[];page=0;loading=false;error='';
  labels:Record<string,string>={CREATED:'Creada',QUEUED:'Pendiente',RUNNING:'En ejecución',WAITING_FOR_USER:'Requiere atención',COMPLETED:'Finalizada',FAILED:'Fallida',CANCELLED:'Cancelada',EXPIRED:'Vencida'};
  ngOnInit(){this.load(0);}
  load(page:number){
    clearTimeout(this.timer);
    this.request?.unsubscribe();this.loading=true;this.error='';
    this.request=this.http.get<CreditTask[]>(environment.apiBaseUrl+'/agents/tasks',{params:{agent:'credit',page}}).pipe(finalize(()=>this.loading=false)).subscribe({
      next:rows=>{this.rows=rows;this.page=page;if(rows.some(row=>['CREATED','QUEUED','RUNNING'].includes(row.status)))this.timer=setTimeout(()=>this.load(page),5000);},
      error:()=>this.error='No se pudieron cargar las investigaciones. Vuelve a intentar.'
    });
  }
  ngOnDestroy(){clearTimeout(this.timer);this.request?.unsubscribe();}
}
