import {Component, inject} from '@angular/core';
import {ApiService} from '../core/services/api.service';
import {ResearchMetrics, ratingReasons} from '../core/models/api.models';

@Component({
  selector:'app-credit-metrics', standalone:true,
  styles:[`
    :host{display:block;min-width:0;max-width:100%;padding:16px;color:#0c1a30}
    .stats{display:flex;gap:16px;flex-wrap:wrap}.stats b{padding:16px;background:#ecf7f2;border-radius:12px}
    .scroll{overflow:auto}table{width:100%;text-align:left}th,td{padding:10px;border-bottom:1px solid #ccc}
    li{overflow-wrap:anywhere}button{padding:10px}
  `],
  template:`
    <h1>Métricas de Sarela</h1>
    @if (data; as d) {
      <p>Búsquedas iniciadas tras los controles de acceso. Incluye búsquedas completas sin resultados. La inspección opcional se contabiliza aparte del tiempo de búsqueda.</p>
      <div class="stats">
        <b>Investigaciones · {{d.summary.total}}</b><b>Fallidas · {{d.summary.failed}}</b>
        <b>Completadas · {{d.summary.total ? ((1-d.summary.failed/d.summary.total)*100).toFixed(1)+'%' : '—'}}</b>
        <b>Positivas · {{d.summary.positive}}</b><b>Negativas · {{d.summary.negative}}</b>
        <b>Promedio · {{d.summary.average_ms ?? '—'}} ms</b><b>Coste · Sin datos de facturación</b>
      </div>
      <h2>Motivos de insatisfacción</h2>
      <ul>@for (item of d.reasons; track item.reason) {<li>{{labels[item.reason] || 'Sin motivo'}} · {{item.hits}}</li>} @empty {<li>Sin opiniones negativas.</li>}</ul>
      <h2>Últimos 30 días con actividad · Lima</h2>
      <div class="scroll" tabindex="0" role="region" aria-label="Evolución de investigaciones">
        <table><thead><tr><th>Fecha</th><th>Total</th><th>Fallidas</th><th>Positivas</th><th>Negativas</th><th>Media (ms)</th></tr></thead>
        <tbody>@for (day of d.days; track day.day) {
          <tr><td>{{day.day}}</td><td>{{day.total}}</td><td>{{day.failed}}</td><td>{{day.positive}}</td><td>{{day.negative}}</td><td>{{day.average_ms}}</td></tr>
        } @empty {<tr><td colspan="6">Todavía no hay búsquedas.</td></tr>}</tbody></table>
      </div>
      <h2>Embudo de acceso público</h2>
      <p>Las consultas se cuentan por intento y las visitas por sesión de producto. La deduplicación se realiza en memoria. No son usuarios únicos; reinicios y nuevas sesiones pueden generar recuentos adicionales.</p>
      <div class="scroll" tabindex="0" role="region" aria-label="Embudo de acceso público"><table>
      <thead><tr><th>Etapa</th><th>Credit</th><th>FX</th></tr></thead><tbody>
      @for(stage of stages;track stage[0]){<tr><td>{{stage[1]}}</td><td>{{hits('credit',stage[0])}}</td><td>{{hits('fx',stage[0])}}</td></tr>}
      </tbody></table></div>
      <h2>Eventos históricos y detalle</h2><p>Recuentos agregados del navegador. Pueden incluir visitas repetidas.</p>
      <ul>@for(item of d.events; track item.event){<li>{{item.event}} · {{item.hits}}</li>}</ul>
    } @else { <p role="status">{{message}}</p> }
    <button (click)="load()">Actualizar</button>`
})
export class CreditMetricsComponent {
  private api = inject(ApiService);
  labels: Record<string,string> = ratingReasons;
  data?: ResearchMetrics;
  message = '';
  stages = [['product_view','Visitas'],['preview_started','Consultas iniciadas'],['preview_completed','Con resultados'],['result_viewed','Resultados mostrados'],['comparable_result','FX con dos o más precios'],['preview_empty','Sin resultados'],['preview_failed','Errores o límites'],['result_source_clicked','Fuentes abiertas'],['signup_cta_clicked','Interés en registro'],['signup_started','OAuth iniciado'],['signup_completed','Nuevas cuentas'],['login_completed','Accesos a cuentas existentes'],['advanced_action_completed','Acción avanzada'],['feedback_yes','Opinión positiva'],['feedback_no','Opinión negativa']];
  hits(product:string,event:string){return this.data?.events.find(x=>x.event===product+':'+event)?.hits??0;}
  ngOnInit() { this.load(); }
  load() {
    this.data = undefined;
    this.message = 'Cargando métricas…';
    this.api.creditMetrics().subscribe({
      next: data => this.data = data,
      error: () => this.message = 'No se pudieron consultar las métricas.'
    });
  }
}
