import { Component, OnDestroy } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { HttpClient } from '@angular/common/http';
import { Subscription, timer, switchMap, exhaustMap, takeWhile, finalize } from 'rxjs';
import { environment } from '../../environments/environment';
import { AgentWorkspaceComponent } from './agent-workspace.component';
import { IconComponent } from '../shared/icon.component';

interface PublicEvidence {kind:string;text:string;source:string;}
interface EntityResult {bank:string;status:string;url:string;candidate_fields?:string[];offer_status?:string;evaluation_reason?:string;public_evidence?:PublicEvidence[];observed_at?:string;public_comparison?:{amount:string;term:string};}
interface Affordability {annual_rate:number;monthly_payment:number;available_before:number;available_after:number;total_payment:number;debt_ratio_percent:number;}
interface PilotRecord {jobId:string;profileJson:string;resultJson:string;createdAt:string;rating?:number;outcome?:string;comment?:string;}
interface Job {id:string;state:string;activity?:Record<string,string>;result?:{results:EntityResult[];candidate_requirements?:string[];offers_verified:number;affordability?:Affordability;requested_amount?:number;requested_term_months?:number;message:string};}
interface Message {role:'agent'|'user';text:string;}

@Component({
 selector:'app-credit-agent',standalone:true,imports:[CommonModule,FormsModule,AgentWorkspaceComponent,IconComponent],
 templateUrl:'./credit-agent.component.html',styleUrls:['./credit-agent.component.css']
})
export class CreditAgentComponent implements OnDestroy {
 job?:Job;busy=false;finishing=false;error='';amount:number|null=null;term:number|null=null;consent=false;
 profile={income:null as number|null,expenses:null as number|null,debts:null as number|null,employment:'DEPENDENT',tenure_months:null as number|null,late_payments:'UNKNOWN'};
 history:PilotRecord[]=[];historyError='';feedbackMessage='';rating=5;outcome='NOT_CONTACTED';comment='';
 step:'amount'|'term'|'profile'|'ready'='amount';
 messages:Message[]=[{role:'agent',text:'Hola. Puedo investigar portales públicos de crédito. ¿Cuánto dinero necesitas en soles?'}];
 private polling?:Subscription;private completion?:Subscription;
 private url=environment.apiBaseUrl+'/agents/credit/jobs';
 private names:Record<string,string>={dni:'DNI',name:'Nombre',email:'Correo',phone:'Celular',birth_date:'Fecha de nacimiento',income:'Ingresos',amount:'Monto',employment:'Situación laboral'};
 constructor(private http:HttpClient){this.loadHistory();}
 private pilotUrl=environment.apiBaseUrl+'/agents/credit/pilot/history';
 loadHistory(){this.http.get<PilotRecord[]>(this.pilotUrl).subscribe({next:r=>{this.history=r;this.historyError='';},error:()=>this.historyError='No se pudo cargar el historial.'});}
 validProfile(){const p=this.profile;return p.income!==null&&Number.isFinite(p.income)&&p.income>0&&p.income<=1000000&&[p.expenses,p.debts].every(v=>v!==null&&Number.isFinite(v)&&v>=0&&v<=1000000)&&(p.tenure_months===null||(Number.isInteger(p.tenure_months)&&p.tenure_months>=0&&p.tenure_months<=720));}
 submitProfile(){if(!this.validProfile())return;this.step='ready';this.messages.push({role:'agent',text:'Investigaré condiciones públicas y prepararé una simulación orientativa. No enviaré tu perfil a entidades.'});this.start();}
 openHistory(row:PilotRecord){if(this.busy||this.finishing)return;try{this.job=JSON.parse(row.resultJson);this.profile=JSON.parse(row.profileJson);this.amount=this.job?.result?.requested_amount??null;this.term=this.job?.result?.requested_term_months??null;this.step='ready';this.rating=row.rating??5;this.outcome=row.outcome??'NOT_CONTACTED';this.comment=row.comment??'';this.feedbackMessage='';}catch{this.historyError='No se pudo abrir el resultado.';}}
 deleteHistory(row:PilotRecord){this.http.delete(this.pilotUrl+'/'+row.jobId).subscribe({next:()=>{if(this.job?.id===row.jobId)this.reset();this.loadHistory();},error:()=>this.historyError='No se pudo eliminar la búsqueda.'});}
 sendFeedback(){if(!this.job||this.job.state!=='COMPLETED')return;this.http.post(this.pilotUrl+'/'+this.job.id+'/feedback',{rating:this.rating,outcome:this.outcome,comment:this.comment}).subscribe({next:()=>{this.feedbackMessage='Feedback guardado.';this.loadHistory();},error:()=>this.feedbackMessage='No se pudo guardar el feedback.'});}
 comparisonLabel(value:string){return ({WITHIN_TEXT_RANGE:'Dentro del rango citado',OUTSIDE_TEXT_RANGE:'Fuera del rango citado',UNKNOWN:'No verificable'} as Record<string,string>)[value]||'No verificable';}
 evidenceLabel(kind:string){return ({amount:'Monto publicado',term:'Plazo publicado',rate:'Tasa publicada',fee:'Costo publicado'} as Record<string,string>)[kind]||'Información publicada';}
 labels(fields:string[]){return fields.map(f=>this.names[f]||f).join(', ');}
 get activities(){return Object.entries(this.job?.activity||{});}
 get reviewed(){return this.activities.filter(([,s])=>s==='REVIEWED'||s==='UNAVAILABLE').length;}
 get evidenceCount(){return (this.job?.result?.results||[]).filter(item=>item.status!=='ERROR'&&!!item.public_evidence?.length).length;}
 get canFinish(){return this.job?.state==='WAITING_DATA'&&this.consent&&this.validProfile()&&this.validAmount()&&this.validTerm()&&!this.finishing;}
 validAmount(){return this.amount!==null&&Number.isFinite(this.amount)&&this.amount>=0.01&&this.amount<=1000000;}
 validTerm(){return this.term!==null&&Number.isInteger(this.term)&&this.term>=1&&this.term<=120;}
 activityLabel(status:string){return ({PENDING:'Pendiente',INVESTIGATING:'Investigando',REVIEWED:'Portal revisado',UNAVAILABLE:'No disponible'} as Record<string,string>)[status]||'Estado no disponible';}
 next(){if(this.step==='amount'&&this.validAmount()){this.messages.push({role:'user',text:'S/ '+this.amount},{role:'agent',text:'¿En cuántos meses te gustaría devolver el préstamo?'});this.step='term';}else if(this.step==='term'&&this.validTerm()){this.messages.push({role:'user',text:this.term+' meses'},{role:'agent',text:'Voy a revisar los portales públicos. El monto y plazo son tu objetivo; todavía no verificamos si una entidad ofrece esas condiciones.'});this.step='profile';this.messages.push({role:'agent',text:'Completa los datos financieros declarados para estimar tu capacidad de pago.'});}}
 reset(){if(this.busy||this.finishing)return;this.polling?.unsubscribe();this.job=undefined;this.amount=null;this.term=null;this.consent=false;this.error='';this.feedbackMessage='';this.comment='';this.rating=5;this.outcome='NOT_CONTACTED';this.step='amount';this.messages=[{role:'agent',text:'¿Cuánto dinero necesitas en soles?'}];}
 start(){if(this.busy||this.finishing||this.step!=='ready')return;this.error='';this.busy=true;this.job=undefined;
 this.polling=this.http.post<Job>(this.url,{}).pipe(switchMap(initial=>{this.job=initial;return timer(0,2000).pipe(exhaustMap(()=>this.http.get<Job>(this.url+'/'+initial.id)),takeWhile(j=>['QUEUED','INVESTIGATING'].includes(j.state),true));}),finalize(()=>this.busy=false)).subscribe({next:j=>{const previous=this.job?.state;this.job=j;if(j.state==='WAITING_DATA'&&previous!==j.state)this.messages.push({role:'agent',text:'Terminé la revisión de portales. Puedes autorizar que prepare un resumen con tu objetivo, sin enviar tus datos a las entidades.'});if(j.state==='FAILED'&&previous!==j.state)this.messages.push({role:'agent',text:'No pude completar la investigación. Puedes iniciar otra búsqueda.'});},error:e=>this.error=e.status===429?'El agente está ocupado o ya tienes una investigación en curso. Intenta más tarde.':'No se pudo consultar la investigación. Si ya comenzó, puede continuar en el servidor.'});}
 resume(){if(!this.job||this.busy||this.finishing)return;const id=this.job.id;this.error='';this.busy=true;this.polling=timer(0,2000).pipe(exhaustMap(()=>this.http.get<Job>(this.url+'/'+id)),takeWhile(j=>['QUEUED','INVESTIGATING'].includes(j.state),true),finalize(()=>this.busy=false)).subscribe({next:j=>{this.job=j;if(j.state==='WAITING_DATA')this.messages.push({role:'agent',text:'Investigación disponible. Autoriza el resumen para continuar.'});else if(j.state==='FAILED')this.messages.push({role:'agent',text:'No se pudo completar la investigación. Inicia una nueva búsqueda.'});},error:()=>this.error='No se pudo recuperar la tarea. Puede haber expirado.'});}
 finish(){if(!this.job||!this.canFinish)return;this.finishing=true;this.error='';
 this.completion=this.http.post<Job>(this.url+'/'+this.job.id+'/finish',{amount:this.amount,term_months:this.term,consent:true,profile:this.profile}).pipe(finalize(()=>this.finishing=false)).subscribe({next:j=>{this.job=j;this.consent=false;this.loadHistory();this.messages.push({role:'user',text:'Autorizo preparar el resumen sin enviar mis datos.'},{role:'agent',text:'Tu resumen está disponible. Ninguna entidad ha evaluado tu solicitud; no hay ofertas personalizadas verificadas.'});},error:()=>this.error='No se pudo preparar el resumen. Consulta el estado antes de reintentar.'});}
 ngOnDestroy(){this.polling?.unsubscribe();this.completion?.unsubscribe();}
}
