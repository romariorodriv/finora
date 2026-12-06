import {Component,OnDestroy} from '@angular/core';
import {CommonModule} from '@angular/common';
import {FormsModule} from '@angular/forms';
import {HttpClient} from '@angular/common/http';
import {Subscription,timer,switchMap,exhaustMap,takeWhile,finalize} from 'rxjs';
import {environment} from '../../environments/environment';
interface Debt {label:string;balance:number|null;payment:number|null}
interface Result {total:number;monthly_payments:number|null;monthly_margin:number|null;missing:string[];reply:string}
interface Job {id:string;state:string;result?:Result}
@Component({selector:'app-debt-agent',standalone:true,imports:[CommonModule,FormsModule],templateUrl:'./debt-agent.component.html',styleUrls:['./credit-agent.component.css','./debt-agent.component.css']})
export class DebtAgentComponent implements OnDestroy {
 debts:Debt[]=[this.empty()];income:number|null=null;expenses:number|null=null;busy=false;error='';result?:Result;
 private request?:Subscription;
 constructor(private http:HttpClient){}
 empty():Debt{return {label:'',balance:null,payment:null};}
 add(){if(this.debts.length<60)this.debts.push(this.empty());}
 remove(i:number){if(this.debts.length>1)this.debts.splice(i,1);}
 valid(){return this.debts.every(d=>d.label.trim()&&d.balance!==null&&Number.isFinite(d.balance)&&d.balance>0&&d.balance<=10000000)&&[this.income,this.expenses,...this.debts.map(d=>d.payment)].every(x=>x===null||Number.isFinite(x)&&x>=0&&x<=10000000);}
 analyze(){if(this.busy||!this.valid())return;this.busy=true;this.error='';this.result=undefined;const url=environment.apiBaseUrl+'/agents/debt/jobs';this.request=this.http.post<Job>(url,{debts:this.debts,income:this.income,expenses:this.expenses}).pipe(switchMap(j=>timer(0,1000).pipe(exhaustMap(()=>this.http.get<Job>(url+'/'+j.id)),takeWhile(x=>['QUEUED','INVESTIGATING'].includes(x.state),true))),finalize(()=>this.busy=false)).subscribe({next:j=>{if(j.state==='COMPLETED')this.result=j.result;else if(j.state==='FAILED')this.error='No pude completar el diagnóstico.';},error:()=>this.error='No pude consultar el agente. Intenta nuevamente.'});}
 ngOnDestroy(){this.request?.unsubscribe();}
}
