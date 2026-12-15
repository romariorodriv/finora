import { matchesPublishedRange } from './credit-range';
import {ApplicationsComponent} from './applications.component';
import { Component, Input, OnDestroy } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { HttpClient } from '@angular/common/http';
import { Subscription, timer, switchMap, exhaustMap, takeWhile, finalize } from 'rxjs';
import { environment } from '../../environments/environment';
import { IconComponent } from '../shared/icon.component';

interface PublicEvidence {kind:string;text:string;source:string;}
interface PublicCriterion {field:'income'|'tenure';minimum:number;source:string;text:string;}
interface PublicScreening {product_source?:string;product_evidence?:PublicEvidence[];criteria?:PublicCriterion[];status:string;reason:string;form_status:string;required_fields:string[];personal_evaluation:string;}
interface EntityResult {public_screening?:PublicScreening;bank:string;status:string;url:string;candidate_fields?:string[];offer_status?:string;evaluation_reason?:string;public_evidence?:PublicEvidence[];observed_at?:string;cached?:boolean;directory?:{name:string;source:string;reviewed_at:string};matched_range?:{minimum:number;maximum:number;source:string}|null;public_comparison?:{amount:string;term:string};observed_forms?:ApplicationForm[];navigation?:{pages_inspected?:number;errors:string[];stop_reason:string};}
interface Lead {url:string;title:string;status:string;host?:string;excerpt?:string;source_kind?:string;}
interface MarketMetrics {domains_discovered:number;search_requests:number;search_failures:number;stop_reason:string;}
interface AmountAlternative {bank:string;published_max:number;source:string;text:string;relation:string;}
interface ApplicationForm {kind:string;fields:string[];requires_intervention:boolean;required_fields?:string[];source?:string;verification_status?:string;evidence?:{heading:string;buttons:string[]};}
interface Requirement {field:string;source:string;observed_at?:string;available:boolean;intervention:boolean;}
interface ApplicationEntity {requirements?:Requirement[];forms?:ApplicationForm[];provider:string;status:string;range_matches:boolean;channel:string;required_fields:string[];submitted:boolean;message:string;}
interface ApplicationPlan {forms_found?:number;inspected_count?:number;job_id:string;stage:string;entities:ApplicationEntity[];entities_total:number;ready_count:number;submitted_count:number;confirmed_count:number;message:string;}
interface CreditChannel {provider:string;status:string;officialGuide:string;message:string;}
interface CreditFollowup {id:string;provider:string;status:string;updatedAt:string;message:string;}
interface PilotRow {jobId:string;profileJson:string;resultJson:string;createdAt:string;rating?:number;outcome?:string;comment?:string;}
interface PilotEstimate {annual_rate:number;monthly_payment:number;available_after:number;debt_ratio_percent:number;}
interface BrowserMetrics {
  references_discovered: number;
  domains_visited: number;
  pages_inspected: number;
  forms_found: number;
  evaluation_forms?: number;
  simulators?: number;
  contacts?: number;
  products_observed?: number;
  model_calls?: number;
  model_actions?: number;
  observed_fields: string[];
  required_fields: string[];
  authorized_fields: string[];
  navigation_errors: number;
  stop_reason: string;
}
interface Job {id:string;state:string;activity?:Record<string,string>;result?:{results:EntityResult[];completion?:string;research_plan?:{fallback_reason?:string;candidate_rejections?:Record<string,number>};market_leads?:Lead[];market_metrics?:MarketMetrics;browser_metrics?:BrowserMetrics;amount_summary?:{highest_published:number|null;alternatives:AmountAlternative[]};candidate_requirements?:string[];offers_verified:number;affordability?:PilotEstimate;simulation_amount?:number;simulation_term_months?:number;requested_amount?:number;requested_term_months?:number;message:string};}
interface Message {role:'agent'|'user';text:string;}

@Component({
 selector:'app-credit-agent',standalone:true,imports: [ApplicationsComponent, CommonModule,FormsModule,IconComponent],
 templateUrl:'./credit-agent.component.html',styleUrls:['./credit-agent.component.css']
})
export class CreditAgentComponent implements OnDestroy {
 @Input() resultsOnly = false;
 job?:Job;busy=false;finishing=false;error='';amount:number|null=null;term:number|null=null;consent=false;
 purpose='personal';
 draft=''; chatting=false; natural=true; intakeReady=false; objective:Record<string,unknown>={};
 private chatRequest?:Subscription;
 step:'amount'|'term'|'purpose'|'ready'='amount';
 messages:Message[]=[{role:'agent',text:'¿Cuánto dinero necesitas?'}];
 private polling?:Subscription;private completion?:Subscription;
 private url=environment.apiBaseUrl+'/agents/credit/jobs';
 private names:Record<string,string>={dni:'DNI',name:'Nombre',email:'Correo',phone:'Celular',birth_date:'Fecha de nacimiento',income:'Ingresos',amount:'Monto',employment:'Situación laboral',term:'Plazo',tenure:'Antigüedad laboral'};
 constructor(private http:HttpClient){this.loadPilot();this.loadFollowups();this.loadChannels();}
 followups:CreditFollowup[]=[];followupProvider='';followupStatus='NOT_VERIFIED';followupConsent=false;trackingBusy=false;trackingError='';trackingMessage='';
 readonly trackingProviders=['BCP','Interbank','BBVA','Scotiabank','Mibanco','Caja Arequipa','Prestamype','Merite','Solventa','Wandoo'];
 readonly trackingStatuses=[{value:'NOT_VERIFIED',label:'Quiero consultar esta entidad'},{value:'USER_REPORTED_WAITING_EMAIL',label:'Me responderán por correo'},{value:'USER_REPORTED_OFFER',label:'Recibí una oferta'},{value:'USER_REPORTED_NO_OFFER',label:'No hay oferta disponible'},{value:'USER_REPORTED_MORE_DATA',label:'Me solicitaron más datos'}];
 channels:CreditChannel[]=[];channelError='';checkingEligibility=false;showTracking=false;
 private channelRequest?:Subscription;
 loadChannels(){this.channelRequest?.unsubscribe();this.channelError='';this.channelRequest=this.http.get<CreditChannel[]>(this.trackingUrl+'/channels').subscribe({next:r=>this.channels=r,error:()=>this.channelError='No pude recuperar los canales de consulta.'});}
 applicationPlan?:ApplicationPlan;applicationBusy=false;applicationError='';showApplicationDetails=false;
 private applicationRequest?:Subscription;
 beginEligibility(){if(this.job?.state!=='COMPLETED'||this.busy||this.applicationBusy)return;this.checkingEligibility=true;this.applicationBusy=true;this.applicationError='';this.applicationPlan=undefined;this.showApplicationDetails=false;
 this.applicationRequest=this.http.get<ApplicationPlan>(this.url+'/'+this.job.id+'/application-plan').pipe(finalize(()=>this.applicationBusy=false)).subscribe({next:r=>this.applicationPlan=r,error:()=>this.applicationError='No pude revisar los canales de evaluación. Si tu búsqueda expiró, inicia otra.'});}
 get relevantChannels(){const hosts=new Set([...(this.job?.result?.results||[]).map(x=>x.url),...(this.job?.result?.market_leads||[]).map(x=>x.url)].map(url=>{try{return new URL(url).hostname.replace(/^www\./,'');}catch{return '';}}));return this.channels.filter(c=>{try{return hosts.has(new URL(c.officialGuide).hostname.replace(/^www\./,''));}catch{return false;}});}
 applicationStatus(status:string){return ({USER_ACTION_REQUIRED:'Requiere intervención',UNVERIFIED_FORMS:'Controles sin canal confirmado',FORM_FOUND:'Formulario encontrado',FORM_NOT_FOUND:'Formulario no encontrado',CHANNEL_UNAVAILABLE:'No disponible',CHANNEL_NOT_INSPECTED:'Canal no verificado'} as Record<string,string>)[status]||'No evaluado';}
 showTools=false;
 scanStopLabel(reason: string): string {
   return ({
     FINISHED: 'Terminó la investigación', PAGE_BUDGET: 'Límite de páginas',
     TIME_LIMIT: 'Límite de tiempo', DIRECTORY_FALLBACK: 'Se consultó el directorio de respaldo',
     STEP_LIMIT: 'Límite de pasos', USER_ACTION_REQUIRED: 'Requiere intervención',
     MODEL_NOT_CONFIGURED: 'Modelo no configurado', MODEL_API_ERROR: 'Proveedor de IA no disponible',
     MODEL_TIMEOUT: 'El modelo no respondió a tiempo', BUDGET_EXHAUSTED: 'Presupuesto agotado',
     AI_BUDGET_EXHAUSTED: 'Se alcanzó el presupuesto de IA', NO_PROGRESS: 'Sin nuevos hallazgos en la página',
     SEARCH_NOT_CONFIGURED: 'Búsqueda web sin configurar', EVIDENCE_SUFFICIENT: 'Se alcanzaron los criterios de investigación',
     HTTP_FORBIDDEN: 'Acceso no permitido (403)', HTTP_NOT_FOUND: 'Página inexistente (404)',
     HTTP_RATE_LIMITED: 'Límite del portal (429)', HTTP_SERVER_ERROR: 'Error del portal (5xx)',
     DNS_FAILURE: 'No se pudo resolver el dominio', TLS_FAILURE: 'Falló la conexión segura',
     NAVIGATION_TIMEOUT: 'El portal no respondió a tiempo', REDIRECT_BLOCKED: 'Redirección bloqueada',
     BROWSER_SANDBOX_FAILED: 'Chromium aislado no disponible', BROWSER_LAUNCH_FAILED: 'No se pudo iniciar Chromium',
     CAPTCHA_DETECTED: 'CAPTCHA detectado', OTP_DETECTED: 'Verificación por código detectada',
     INSUFFICIENT_SOURCES: 'Sin fuentes suficientes', NAVIGATION_DEGRADED: 'Navegación degradada',
     SERVICE_UNAVAILABLE: 'Servicio no disponible', COMPLETED: 'Investigación completada',
     PARTIAL: 'Investigación parcial', NO_ELIGIBLE_REFERENCES: 'Ninguna referencia apta para navegar',
     PROVIDER_UNAVAILABLE: 'Proveedor de búsqueda no disponible', NOT_USED: 'Modelo no configurado', NO_LINKS: 'Sin enlaces públicos para continuar',
     UNSUPPORTED_QUERY: 'URL con parámetros no aptos', COMPARATOR: 'Comparador tratado como referencia',
     EDITORIAL: 'Fuente editorial tratada como referencia', DOMAIN_PRODUCT_BUDGET: 'Límite de fichas por dominio',
     RESOURCE_TOO_LARGE: 'Recurso demasiado grande', UNSUPPORTED_ENCODING: 'Codificación del recurso no admitida',
     REDIRECT_LOOP: 'Redirección repetida', REDIRECT_LIMIT: 'Demasiadas redirecciones', NAVIGATION_ERROR: 'Error de navegación',
     RESOURCE_UNAVAILABLE: 'Recurso no disponible', FRAME_UNAVAILABLE: 'Marco no disponible',
     HTTP_AUTH_REQUIRED: 'El portal requiere autenticación', HTTP_CLIENT_ERROR: 'El portal rechazó la consulta',
     UNAVAILABLE: 'Portal no disponible', DESTINATION_REJECTED: 'Destino bloqueado',
     INVALID_TOOL: 'Acción del modelo rechazada', FAILED: 'Falló el ciclo de navegación'
   } as Record<string, string>)[reason] ?? 'Investigación parcial';
 }
 formLabel(kind: string): string {
   return ({
     SEARCH: 'Buscador', NEWSLETTER: 'Suscripción', COOKIE_PREFERENCES: 'Preferencias de cookies',
     LOGIN: 'Acceso', CONTACT: 'Contacto', CREDIT_SIMULATOR: 'Simulador de crédito',
     CREDIT_PREQUALIFICATION: 'Posible precalificación', CREDIT_APPLICATION: 'Posible solicitud',
     CREDIT_EVALUATION: 'Canal de evaluación crediticia',
     IDENTITY_VERIFICATION: 'Verificación de identidad', CONTRACT_RISK: 'Acción contractual',
     UNKNOWN: 'Finalidad pendiente de verificar'
   } as Record<string, string>)[kind] ?? 'Finalidad pendiente de verificar';
 }
 formVerificationLabel(status: string): string {
   return ({
     PUBLIC_PURPOSE_VERIFIED: 'Finalidad respaldada por evidencia pública',
     POSSIBLY_CREDIT_RELATED: 'Relación con el crédito por verificar',
     OBSERVED: 'Control observado'
   } as Record<string, string>)[status] ?? '';
 }

 get progressLabel(): string {
   if (this.chatting) return 'Interpretando tu solicitud';
   const activity = this.job?.activity ?? {};
   if (activity['Preparando resultados']) return 'Preparando resultados';
   if (activity['Investigando productos y requisitos']) return 'Investigando productos, requisitos y formularios';
   if (activity['Buscando fuentes de crédito']) return 'Buscando fuentes de crédito';
   return 'Esperando el inicio de la investigación';
 }

 get pendingResponses(){return this.followups.filter(x=>x.status==='USER_REPORTED_WAITING_EMAIL'||x.status==='USER_REPORTED_MORE_DATA').length;}
 get reportedOffers(){return this.followups.filter(x=>x.status==='USER_REPORTED_OFFER').length;}
 chooseChannel(channel:CreditChannel){this.followupProvider=channel.provider;this.followupStatus='NOT_VERIFIED';this.followupConsent=false;this.showTracking=true;}
 private trackingRequest?:Subscription;
 private trackingLoad?:Subscription;
 private get trackingUrl(){return environment.apiBaseUrl+'/agents/credit/followup';}
 loadFollowups(){this.trackingLoad?.unsubscribe();this.trackingLoad=this.http.get<CreditFollowup[]>(this.trackingUrl).subscribe({next:r=>this.followups=r,error:()=>this.trackingError='No se pudo recuperar el seguimiento.'});}
 trackEntity(){if(!this.followupProvider||!this.followupConsent||this.trackingBusy)return;this.trackingBusy=true;this.trackingError='';this.trackingMessage='';this.trackingRequest=this.http.put<CreditFollowup>(this.trackingUrl,{provider:this.followupProvider,status:this.followupStatus,consent:true}).pipe(finalize(()=>this.trackingBusy=false)).subscribe({next:r=>{this.trackingMessage=r.message;this.followupConsent=false;this.loadFollowups();},error:()=>this.trackingError='No se pudo guardar el seguimiento.'});}
 editTracking(row:CreditFollowup){this.followupProvider=row.provider;this.followupStatus=row.status;this.followupConsent=false;}
 removeTracking(row:CreditFollowup){if(this.trackingBusy)return;this.trackingBusy=true;this.trackingRequest=this.http.delete(this.trackingUrl+'/'+row.id).pipe(finalize(()=>this.trackingBusy=false)).subscribe({next:()=>{this.trackingMessage='Seguimiento eliminado.';this.loadFollowups();},error:()=>this.trackingError='No se pudo eliminar el seguimiento.'});}
 trackingLabel(status:string){return this.trackingStatuses.find(s=>s.value===status)?.label??'Pendiente';}

 pilotRows:PilotRow[]=[];pilotMessage='';pilotBusy=false;pilotConsent=false;pilotSaved=false;
 employment='DEPENDENT';tenure:number|null=null;late='UNKNOWN';pilotRating=5;pilotOutcome='NOT_CONTACTED';pilotComment='';
 private pilotRequest?:Subscription;
 private get pilotUrl(){return environment.apiBaseUrl+'/agents/credit/pilot/history';}
 loadPilot(){this.http.get<PilotRow[]>(this.pilotUrl).subscribe({next:r=>this.pilotRows=r,error:()=>this.pilotMessage='No se pudo cargar el historial.'});}
 get pilotValid(){return this.job?.state==='COMPLETED'&&this.validAmount()&&this.simulationTerm!==null&&Number.isInteger(this.simulationTerm)&&this.simulationTerm>=1&&this.simulationTerm<=120&&this.profileIncome!==null&&this.profileIncome>0&&this.budgetMargin!==null&&this.pilotConsent&&!this.pilotBusy;}
 savePilot(){if(!this.pilotValid||!this.job)return;this.pilotBusy=true;this.pilotMessage='';const id=this.job.id;
 this.pilotRequest=this.http.post<Job>(this.url+'/'+id+'/snapshot',{profile:{income:this.profileIncome,expenses:this.profileExpenses,debts:this.profilePayments,employment:this.employment,tenure_months:this.tenure,late_payments:this.late},amount:this.amount,term_months:this.simulationTerm,consent:true}).pipe(finalize(()=>this.pilotBusy=false)).subscribe({next:j=>{this.job=j;this.pilotSaved=true;this.pilotConsent=false;this.pilotMessage='Búsqueda guardada.';this.loadPilot();},error:()=>this.pilotMessage='No se pudo guardar. La búsqueda puede haber expirado.'});}
 openPilot(row:PilotRow){if(this.busy||this.chatting||this.finishing||this.pilotBusy)return;try{this.reset();const p=JSON.parse(row.profileJson);this.job=JSON.parse(row.resultJson);this.amount=this.job?.result?.simulation_amount??this.job?.result?.requested_amount??null;this.simulationTerm=this.job?.result?.simulation_term_months??this.job?.result?.requested_term_months??null;this.profileIncome=p.income;this.profileExpenses=p.expenses;this.profilePayments=p.debts;this.employment=p.employment;this.tenure=p.tenure_months;this.late=p.late_payments;this.pilotRating=row.rating??5;this.pilotOutcome=row.outcome??'NOT_CONTACTED';this.pilotComment=row.comment??'';this.pilotSaved=true;}catch{this.pilotMessage='No se pudo abrir la búsqueda.';}}
 feedbackPilot(){if(!this.job||!this.pilotSaved||this.pilotBusy)return;this.pilotBusy=true;this.pilotRequest=this.http.post(this.pilotUrl+'/'+this.job.id+'/feedback',{rating:this.pilotRating,outcome:this.pilotOutcome,comment:this.pilotComment}).pipe(finalize(()=>this.pilotBusy=false)).subscribe({next:()=>{this.pilotMessage='Feedback guardado.';this.loadPilot();},error:()=>this.pilotMessage='No se pudo guardar el feedback.'});}
 deletePilot(row:PilotRow){if(this.pilotBusy)return;this.pilotBusy=true;this.pilotRequest=this.http.delete(this.pilotUrl+'/'+row.jobId).pipe(finalize(()=>this.pilotBusy=false)).subscribe({next:()=>{if(this.job?.id===row.jobId)this.pilotSaved=false;this.loadPilot();},error:()=>this.pilotMessage='No se pudo eliminar.'});}
 profileIncome:number|null=null;profileExpenses:number|null=null;profilePayments:number|null=null;
 profileConsent=false;memoryMessage='';memoryBusy=false; memoryLoaded=false;
 lastSavedAmount:number|null=null;
 simulationTea:number|null=null;simulationTerm:number|null=null;
 followup='';followupReply='';followupBusy=false;
 private memoryRequest?:Subscription;private followupRequest?:Subscription;
 private get memoryUrl(){return this.url.replace(/\/jobs$/,'/memory');}
 get budgetMargin(){const a=this.profileIncome,b=this.profileExpenses,c=this.profilePayments;return a!==null&&b!==null&&c!==null&&[a,b,c].every(x=>Number.isFinite(x)&&x>=0)?a-b-c:null;}
 get simulationPayment(){const a=this.amount,t=this.simulationTerm,rate=this.simulationTea;if(a===null||t===null||rate===null||!Number.isInteger(t)||t<1||t>120||!Number.isFinite(rate)||rate<0||rate>1000)return null;const monthly=Math.expm1(Math.log1p(rate/100)/12);return monthly===0?a/t:a*monthly/(1-Math.pow(1+monthly,-t));}
 get simulationTotal(){return this.simulationPayment===null||this.simulationTerm===null?null:this.simulationPayment*this.simulationTerm;}
 loadMemory(){if(this.memoryBusy)return;this.memoryBusy=true;this.memoryRequest=this.http.get<any>(this.memoryUrl).pipe(finalize(()=>this.memoryBusy=false)).subscribe({next:m=>{this.memoryLoaded=true;if(m){this.profileIncome=m.income;this.profileExpenses=m.expenses;this.profilePayments=m.payments;this.lastSavedAmount=m.amount;this.memoryMessage='Perfil recuperado.';}else this.memoryMessage='Todavía no tienes datos guardados.';},error:()=>this.memoryMessage='No se pudo recuperar el perfil.'});}
 saveMemory(){if(!this.profileConsent||this.budgetMargin===null||this.memoryBusy)return;this.memoryBusy=true;this.memoryRequest=this.http.put<any>(this.memoryUrl,{income:this.profileIncome,expenses:this.profileExpenses,payments:this.profilePayments,amount:this.amount,termMonths:this.term,purpose:this.purpose,consent:true}).pipe(finalize(()=>this.memoryBusy=false)).subscribe({next:m=>{this.lastSavedAmount=m.amount;this.memoryLoaded=true;this.memoryMessage='Perfil y última búsqueda guardados.';},error:()=>this.memoryMessage='No se pudo guardar.'});}
 deleteMemory(){if(this.memoryBusy)return;this.memoryBusy=true;this.memoryRequest=this.http.delete(this.memoryUrl).pipe(finalize(()=>this.memoryBusy=false)).subscribe({next:()=>{this.profileIncome=this.profileExpenses=this.profilePayments=this.lastSavedAmount=null;this.profileConsent=false;this.memoryMessage='Datos eliminados.';},error:()=>this.memoryMessage='No se pudo eliminar.'});}
 askResult(){if(!this.job||this.job.state!=='COMPLETED'||!this.followup.trim()||this.followupBusy)return;this.followupBusy=true;this.followupRequest=this.http.post<{reply:string}>(this.url+'/'+this.job.id+'/ask',{message:this.followup.trim()}).pipe(finalize(()=>this.followupBusy=false)).subscribe({next:r=>this.followupReply=r.reply,error: e => this.followupReply = this.creditFailure(e)});}

 comparisonLabel(value:string){return ({WITHIN_TEXT_RANGE:'Dentro del rango citado',OUTSIDE_TEXT_RANGE:'Fuera del rango citado',UNKNOWN:'No verificable'} as Record<string,string>)[value]||'No verificable';}
 private creditFailure(error: {status: number; headers?: {get(name: string): string | null}}) {
   switch (error.status) {
     case 429: return 'Límite de Credit alcanzado. Intenta en ' + (error.headers?.get('Retry-After') || '60') + ' s.';
     case 504: return 'Credit superó el tiempo de espera.';
     case 502: return 'Falló el proveedor de Credit.';
     case 500: return 'Error interno de Credit.';
     case 404: return 'La investigación no está disponible.';
     default: return 'No se pudo completar la consulta de Credit. Vuelve a intentarlo.';
   }
 }
 costs(item: EntityResult) {
   return item.public_evidence?.filter(e => ['rate','fee','term'].includes(e.kind) && e.source.startsWith('https://')) ?? [];
 }
 evidenceLabel(kind:string){return ({amount:'Monto publicado',term:'Plazo publicado',rate:'Tasa publicada',fee:'Costo publicado'} as Record<string,string>)[kind]||'Información publicada';}
 labels(fields:string[]){return fields.map(f=>this.names[f]||f).join(', ');}
 readonly quickAmounts=[500,1000,3000,5000];
 quickSearch(value:number){if(this.busy||this.chatting||this.job)return;this.draft='Necesito un préstamo de S/ '+value;this.send();}
 get lastMessage(){return [...this.messages].reverse().find(m=>m.role==='agent')?.text||'';}
 private informativeSource(url:string){try{const h=new URL(url).hostname.toLowerCase();return h==='gob.pe'||h.endsWith('.gob.pe');}catch{return true;}}
 private relevantStatement(text:string){return !/\b(?:sorteos?|premios?|ganadores?|campaña(?:s)?|promoci[oó]n(?:es)?|tipo de cambio|cashback)\b/i.test(text);}
 productEvidence(item:EntityResult):PublicEvidence[]{
   const screen=item.public_screening;
   if(!screen?.product_source || this.informativeSource(screen.product_source))return [];
   return (screen.product_evidence??item.public_evidence??[]).filter(e=>e.source===screen.product_source && this.relevantStatement(e.text));
 }
 get amountCards(){
   const result=this.job?.result;
   const unique=new Map<string,AmountAlternative>();
   for(const item of result?.amount_summary?.alternatives||[]){
     if(this.informativeSource(item.source)||!this.relevantStatement(item.text))continue;
     if(this.resultsOnly && !(result?.results||[]).some(row=>row.bank===item.bank && this.productEvidence(row).some(e=>e.kind==='amount'&&e.source===item.source&&e.text===item.text)))continue;
     const key=item.source;
     const current=unique.get(key);
     if(!current||item.published_max>current.published_max)unique.set(key,item);
   }
   const matches=new Set((result?.results||[]).filter(x=>matchesPublishedRange(x, this.job?.result?.requested_term_months ?? this.term)).map(x=>x.matched_range?.source ?? x.url));
   return [...unique.values()].filter(x=>!matches.has(x.source)).sort((a,b)=>Number(a.relation==='LOWER_MAXIMUM')-Number(b.relation==='LOWER_MAXIMUM')||b.published_max-a.published_max);
 }
 screeningIncome:number|null=null;screeningTenure:number|null=null;
 get hasScreeningCriteria(){return this.compatibleRows.some(x=>!!x.public_screening?.criteria?.length);}
 profileScreening(item:EntityResult):string{const criteria=item.public_screening?.criteria||[];if(!criteria.length)return 'Requisitos personales sin confirmar';const checks=criteria.map(c=>{const v=c.field==='income'?this.screeningIncome:this.screeningTenure;return v===null||!Number.isFinite(v)||v<0?null:v>=c.minimum;});if(checks.includes(false))return 'No cumples al menos un mínimo publicado';if(checks.includes(null))return 'Faltan datos para comprobar mínimos publicados';return 'Cumples los mínimos publicados comprobados; no implica aprobación';}
 get screeningRows(){return (this.job?.result?.results||[]).filter(x=>x.public_screening?.status!=='REFERENCE' && (x.public_screening || x.directory));}
 get compatibleRows(){return this.screeningRows.filter(x=>x.public_screening?.status==='COMPATIBLE_OBJECTIVE');}
 get pendingRows(){return this.screeningRows.filter(x=>!x.public_screening || x.public_screening.status==='PENDING');}
 get incompatibleRows(){return this.screeningRows.filter(x=>x.public_screening?.status==='INCOMPATIBLE_OBJECTIVE');}
 get unverifiedRows(){return (this.job?.result?.results||[]).filter(x=>x.public_screening?.status==='REFERENCE' || (!x.public_screening && !x.directory));}
 screeningLabel(item:EntityResult){return item.public_screening?.status==='COMPATIBLE_OBJECTIVE'?'Monto y plazo compatibles':item.public_screening?.status==='INCOMPATIBLE_OBJECTIVE'?'No coincide con tu objetivo':'Por confirmar';}
 formSummary(item:EntityResult){const status=item.public_screening?.form_status;return status==='OBSERVED'?'Formulario público encontrado':status==='NOT_FOUND'?'No se encontró formulario en páginas revisadas':'Formulario pendiente de verificar';}
 get verifiedRanges(){const seen=new Set<string>();return (this.job?.result?.results||[]).filter(x=>x.status!=='ERROR'&&matchesPublishedRange(x, this.job?.result?.requested_term_months ?? this.term)).sort((a,b)=>Number(!!b.directory)-Number(!!a.directory)).filter(x=>{const key=x.matched_range?.source ?? x.url;if(seen.has(key))return false;seen.add(key);return true;});}
 get referenceCards(){
   const seen=new Set<string>();
   const confirmed=new Set((this.job?.result?.results||[]).filter(x=>x.status!=='ERROR'&&x.public_evidence?.length).map(x=>{try{return new URL(x.url).hostname.replace(/^www\./,'');}catch{return '';}}));
   return (this.job?.result?.market_leads||[]).filter(x=>{const key=x.host||x.url;if(!key||seen.has(key)||confirmed.has(key))return false;seen.add(key);return true;});
 }
 get cachedCount(){return (this.job?.result?.results||[]).filter(x=>x.cached).length;}
 get evidenceCount(){return (this.job?.result?.results||[]).filter(item=>item.status!=='ERROR'&&!!item.public_evidence?.length).length;}
 get canFinish(){return this.job?.state==='WAITING_DATA'&&this.consent&&this.validAmount()&&this.validTerm()&&!this.finishing;}
 validAmount(){return this.amount!==null&&Number.isFinite(this.amount)&&this.amount>=0.01&&this.amount<=1000000;}
 validTerm(){return this.term!==null&&Number.isInteger(this.term)&&this.term>=1&&this.term<=120;}
 next(){if(this.step==='amount'&&this.validAmount()){this.messages.push({role:'user',text:'S/ '+this.amount},{role:'agent',text:'¿En cuántos meses te gustaría devolver el préstamo?'});this.step='term';}else if(this.step==='term'&&this.validTerm()){this.messages.push({role:'user',text:this.term+' meses'},{role:'agent',text:'Ya tengo el monto y plazo deseados. Todavía no hemos verificado si una entidad ofrece esas condiciones.'});this.step='purpose';this.messages.push({role:'agent',text:'¿Para qué necesitas el crédito?'});}}
 choosePurpose(){if(this.step!=='purpose')return;this.messages.push({role:'user',text:({personal:'Gastos personales',vehicle:'Vehículo',business:'Negocio',debt:'Consolidar deudas',housing:'Vivienda',other:'Otro',card:'Tarjeta de crédito'} as Record<string,string>)[this.purpose]},{role:'agent',text:'Organizaré la investigación según tu objetivo y revisaré fuentes públicas.'});this.step='ready';this.start();}
 send(){const message=this.draft.trim();if(!message||this.chatting||this.busy||this.finishing)return;if(this.job?.state==='COMPLETED'){this.draft='';this.followup=message;this.askResult();return;}if(this.job)return;this.draft='';this.error='';this.chatting=true;this.intakeReady=false;this.messages.push({role:'user',text:message});this.chatRequest=this.http.post<{objective:Record<string,unknown>;ready:boolean;reply:string;mode:string}>(this.url.replace(/\/jobs$/,'/chat'),{message,objective:this.objective}).pipe(finalize(()=>this.chatting=false)).subscribe({next:r=>{this.objective=r.objective;this.amount=typeof r.objective['amount']==='number'?r.objective['amount']:null;this.term=typeof r.objective['term_months']==='number'?r.objective['term_months']:null;this.purpose=typeof r.objective['purpose']==='string'?r.objective['purpose']:'personal';this.intakeReady=r.ready&&r.mode!=='privacy';this.messages.push({role:'agent',text:r.reply});if(this.intakeReady){this.step='ready';this.start();}},error: e => { this.draft = message; this.error = this.creditFailure(e);}});}
 confirmObjective(){if(!this.intakeReady||this.chatting||!this.validAmount()||!this.validTerm())return;this.step='ready';this.start();}
 guided(){this.reset();this.natural=false;}
 reset(){if(this.busy||this.finishing||this.chatting||this.pilotBusy)return;this.screeningIncome=null;this.screeningTenure=null;this.applicationRequest?.unsubscribe();this.applicationPlan=undefined;this.applicationError='';this.showApplicationDetails=false;this.checkingEligibility=false;this.showTracking=false;this.showTools=false;this.trackingMessage='';this.pilotSaved=false;this.pilotConsent=false;this.pilotMessage='';this.pilotComment='';this.pilotRating=5;this.pilotOutcome='NOT_CONTACTED';this.followupRequest?.unsubscribe();this.followup='';this.followupReply='';this.simulationTea=null;this.simulationTerm=null;this.draft='';this.objective={};this.intakeReady=false;this.natural=true;this.polling?.unsubscribe();this.job=undefined;this.amount=null;this.term=null;this.purpose='personal';this.consent=false;this.error='';this.step='amount';this.messages=[{role:'agent',text:'¿Cuánto dinero necesitas?'}];}
 start(){if(this.busy||this.finishing||this.step!=='ready')return;this.error='';this.busy=true;this.job=undefined;
 this.polling=this.http.post<Job>(this.url,{...this.objective,...(!this.natural?{amount:this.amount,term_months:this.term,purpose:this.purpose}:{}),research_only:true}).pipe(switchMap(initial=>{this.job=initial;return timer(0,2000).pipe(exhaustMap(()=>this.http.get<Job>(this.url+'/'+initial.id)),takeWhile(j=>['QUEUED','INVESTIGATING'].includes(j.state),true));}),finalize(()=>this.busy=false)).subscribe({next:j=>{const previous=this.job?.state;this.job=j;if(j.state==='WAITING_DATA'&&previous!==j.state)this.messages.push({role:'agent',text:'Terminé la revisión de portales. Puedes autorizar que prepare un resumen con tu objetivo, sin enviar tus datos a las entidades.'});if(j.state==='COMPLETED'&&previous!==j.state)this.messages.push({role:'agent',text:'Terminé la investigación. Revisa el resumen y las fuentes. Los montos publicados no son aprobaciones.'});if(j.state==='FAILED'&&previous!==j.state)this.messages.push({role:'agent',text:'No pude completar la investigación. Puedes iniciar otra búsqueda.'});},error:e=>this.error=e.status===429?'El agente está ocupado o ya tienes una investigación en curso. Intenta más tarde.':'No se pudo consultar la investigación. Si ya comenzó, puede continuar en el servidor.'});}
 resume(){if(!this.job||this.busy||this.finishing)return;const id=this.job.id;this.error='';this.busy=true;this.polling=timer(0,2000).pipe(exhaustMap(()=>this.http.get<Job>(this.url+'/'+id)),takeWhile(j=>['QUEUED','INVESTIGATING'].includes(j.state),true),finalize(()=>this.busy=false)).subscribe({next:j=>{this.job=j;if(j.state==='WAITING_DATA')this.messages.push({role:'agent',text:'Investigación disponible. Autoriza el resumen para continuar.'});else if(j.state==='FAILED')this.messages.push({role:'agent',text:'No se pudo completar la investigación. Inicia una nueva búsqueda.'});},error:()=>this.error='No se pudo recuperar la tarea. Puede haber expirado.'});}
 finish(){if(!this.job||!this.canFinish)return;this.finishing=true;this.error='';
 this.completion=this.http.post<Job>(this.url+'/'+this.job.id+'/finish',{amount:this.amount,term_months:this.term,consent:true}).pipe(finalize(()=>this.finishing=false)).subscribe({next:j=>{this.job=j;this.consent=false;this.messages.push({role:'user',text:'Autorizo preparar el resumen sin enviar mis datos.'},{role:'agent',text:'Tu resumen está disponible. Ninguna entidad ha evaluado tu solicitud; no hay ofertas personalizadas verificadas.'});},error:()=>this.error='No se pudo preparar el resumen. Consulta el estado antes de reintentar.'});}
 ngOnDestroy(){this.applicationRequest?.unsubscribe();this.channelRequest?.unsubscribe();this.trackingLoad?.unsubscribe();this.trackingRequest?.unsubscribe();this.pilotRequest?.unsubscribe();this.polling?.unsubscribe();this.completion?.unsubscribe();this.chatRequest?.unsubscribe();this.memoryRequest?.unsubscribe();this.followupRequest?.unsubscribe();}
}
