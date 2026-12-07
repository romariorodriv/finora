import { Component, Input } from '@angular/core';
import { IconComponent } from '../shared/icon.component';

@Component({
 selector:'app-agent-workspace',standalone:true,imports:[IconComponent],
 template:`
 <section class="workspace">
  <header class="workspace-header"><span class="workspace-icon"><app-icon name="spark" [size]="27"/></span><div><p>{{eyebrow}}</p><h1>{{title}}</h1><span>{{description}}</span></div><div class="workspace-actions"><ng-content select="[workspace-actions]"/></div></header>
  <div class="workspace-grid"><section class="workspace-panel" aria-label="Conversación"><h2>Conversación</h2><ng-content select="[workspace-chat]"/></section><section class="workspace-panel workspace-work" aria-label="Espacio de trabajo"><h2>Espacio de trabajo</h2><ng-content select="[workspace-work]"/></section></div>
 </section>`,
 styles:[`:host{display:block}.workspace{color:#0c1a30}.workspace-header{display:flex;gap:16px;align-items:center;margin:0 0 24px}.workspace-icon{display:grid;place-items:center;width:54px;height:54px;flex:0 0 54px;background:#0c1a30;color:#a7e4c4;border-radius:16px}.workspace-header p{font-size:11px;letter-spacing:.12em;font-weight:700;color:#397259;margin:0 0 5px}.workspace-header h1{font-size:clamp(26px,3vw,38px);letter-spacing:-.045em;margin:0 0 5px}.workspace-header span:not(.workspace-icon){font-size:14px;color:#52635b}.workspace-actions{margin-left:auto}.workspace-grid{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:18px;align-items:start}.workspace-panel{min-width:0;border:1px solid #e0e7e2;border-radius:20px;background:white;padding:clamp(16px,2vw,26px)}.workspace-panel h2{font-size:19px;letter-spacing:-.025em;margin:0 0 20px}.workspace-work{background:#f5f8f6}@media(max-width:900px){.workspace-grid{grid-template-columns:1fr}.workspace-header{flex-wrap:wrap}.workspace-actions{margin-left:0;width:100%}}`]
})
export class AgentWorkspaceComponent {
 @Input() title=''; @Input() eyebrow=''; @Input() description='';
}
