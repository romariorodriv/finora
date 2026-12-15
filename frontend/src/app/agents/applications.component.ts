import {Component, Input, OnChanges, inject} from '@angular/core';
import {CommonModule} from '@angular/common';
import {HttpClient} from '@angular/common/http';
import {finalize} from 'rxjs';
import {environment} from '../../environments/environment';

interface Review {
  id:string; source:string; scope:string; state:string; expiresAt:string;
  authorizedAt?:string; revokedAt?:string; intentAt?:string; evidence?:string; resolvedAt?:string;
}
interface Answer {task:string; employment?:'INDEPENDENT'|'DEPENDENT'; until?:string}
interface Preference { scope:string; kind:string; value:string }

@Component({
  selector:'app-applications', standalone:true, imports:[CommonModule],
  styles:[`
    article {background:#f8f9fa;color:#0c1a30;padding:1rem;border-radius:16px;margin-block:1rem;overflow-wrap:anywhere}
    button {scroll-margin-block:100px;min-height:44px;padding:.7rem 1rem;border-radius:12px;border:1px solid #ccd6d1;margin:.25rem;background:white;cursor:pointer}
    article {scroll-margin-block:100px}
    .approve {background:#0c1a30;color:white}
    small {display:block;color:#5f6368;margin-block:.5rem}
  `],
  template:`
    @if (!source) {
      <h3>Preferencias guardadas</h3>
      @for (p of preferences; track p.scope+p.kind) {
        <p>{{p.value}} <button (click)="forget(p)">Olvidar</button></p>
      }
      <h3>Autorizaciones recientes</h3>
    }
    @for (item of answers; track item.task) {
      <article>
        <strong>Situación laboral</strong>
        @if (item.employment) {
          <p>{{item.employment==='DEPENDENT'?'Dependiente':'Independiente'}} · Hasta {{item.until | date:'dd/MM/yyyy'}}</p>
          <button (click)="remove(item)">Eliminar dato</button>
        } @else {
          <p>Un formulario de evaluación pide tu situación laboral. Puedes guardarla para este objetivo. No se comparte con la entidad ni con el modelo.</p>
          <label>Tipo de trabajo
            <select #work (change)="error=false"><option value="">Elige una opción</option><option value="DEPENDENT">Dependiente</option><option value="INDEPENDENT">Independiente</option></select>
          </label>
          <button (click)="save(item,work.value)" [disabled]="!work.value" (focus)="error=false">Guardar para este objetivo</button>
        }
      </article>
    }
    @if (source && simulation && !rows.length) {
      <button [disabled]="busy" (click)="review()">Revisar solicitud de prueba</button>
    }
    @for (r of rows; track r.id) {
      <article>
        <strong>Simulación · {{labels[r.state] || 'Requiere revisión'}}</strong>
        <p>{{r.scope}}</p>
        <small>Solo se usarán monto y plazo. Sin envío a una entidad financiera ni aprobación de crédito.</small>
        <small>Vence el {{r.expiresAt | date:'dd/MM/yyyy HH:mm:ss'}}</small>
        @if (r.authorizedAt) { <small>Autorizada el {{r.authorizedAt | date:'dd/MM/yyyy HH:mm'}}</small> }
        @if (r.revokedAt) { <small>Retirada el {{r.revokedAt | date:'dd/MM/yyyy HH:mm'}}</small> }
        @if (r.evidence) { <p>Referencia de prueba {{r.evidence}} · {{r.resolvedAt | date:'dd/MM/yyyy HH:mm'}}</p> }
        @if (r.state==='WAITING_FOR_CONSENT' && simulation) {
          <button class="approve" [disabled]="busy" (click)="decide(r,true)">Autorizar una simulación</button>
        }
        @if (['WAITING_FOR_CONSENT','AUTHORIZED','QUEUED'].includes(r.state)) {
          <button [disabled]="busy" (click)="decide(r,false)">{{r.authorizedAt ? 'Revocar' : 'Rechazar'}}</button>
        }
        @if (r.state==='QUEUED' || r.state==='SUBMISSION_UNCONFIRMED') {
          <button (click)="load()">Actualizar resultado</button>
        }
      </article>
    }
    @if (error) { <p role="alert">No se pudo completar la operación. Comprueba el monto, el plazo y la vigencia.</p> }
  `
})
export class ApplicationsComponent implements OnChanges {
  @Input() source='';
  private http=inject(HttpClient);
  private base=environment.apiBaseUrl+'/agents/';
  private url=this.base+'applications';
  simulation=false;
  busy=false;
  error=false;
  rows:Review[]=[];
  preferences:Preference[]=[];
  answers:Answer[]=[];
  save(item:Answer,employment:string){
    this.http.put(this.base+'requirements/'+item.task,{employment,remember:true})
      .subscribe({next:()=>this.load(),error:()=>this.error=true});
  }
  remove(item:Answer){
    this.http.delete(this.base+'requirements/'+item.task)
      .subscribe({next:()=>this.load(),error:()=>this.error=true});
  }
  labels:Record<string,string>={WAITING_FOR_CONSENT:'Pendiente de autorización',AUTHORIZED:'Autorizada',
    CANCELLED:'Cancelada',QUEUED:'En espera',EXPIRED:'Vencida',FAILED:'Falló la prueba',
    SUBMITTED:'Envío de prueba confirmado',SUBMISSION_UNCONFIRMED:'Envío sin confirmar. Evita repetirlo.',
    WAITING_FOR_USER:'Se requiere intervención en el formulario'};
  ngOnChanges(){
    this.rows=[];
    this.answers=[];
    this.http.get<boolean>(this.url+'/simulation').subscribe({next:v=>this.simulation=v,error:()=>this.simulation=false});
    this.load();
  }
  load(){
    const source=this.source;
    this.http.get<Answer[]>(this.base+'requirements'+(source?'?task='+encodeURIComponent(source):''))
      .subscribe({next:rows=>{if(source===this.source) this.answers=rows;},error:()=>this.error=true});
    this.http.get<Review[]>(this.url).subscribe({next:rows=>{
      if(source===this.source) this.rows=rows.filter(r=>!source || r.source.replaceAll('-','')===source.replaceAll('-',''));
    },error:()=>this.error=true});
    if(!source) this.http.get<Preference[]>(this.base+'memory/preferences?scope=credit')
      .subscribe({next:p=>this.preferences=p,error:()=>this.error=true});
  }
  forget(p:Preference){
    this.http.delete(this.base+'memory/preferences/'+p.scope+'/'+p.kind)
      .subscribe({next:()=>this.load(),error:()=>this.error=true});
  }
  review(){this.post('/review/'+this.source,{});}
  decide(r:Review,authorize:boolean){this.post('/'+r.id+'/decision',{scope:r.scope,authorize});}
  private post(path:string,body:object){
    this.busy=true;
    this.error=false;
    this.http.post<Review>(this.url+path,body).pipe(finalize(()=>this.busy=false))
      .subscribe({next:()=>this.load(),error:()=>{this.error=true;this.load();}});
  }
}
