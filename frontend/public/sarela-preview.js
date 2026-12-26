/* Public sublandings: no model access, no private credentials or query in URL. */
(() => {
  const panel = document.querySelector('[data-product]');
  if (!panel) return;
  const product = panel.dataset.product;
  const credit = product === 'credit';
  const base = location.hostname === 'localhost' || location.hostname === '127.0.0.1'
    ? 'http://localhost:8080/api/v1' : 'https://api.sarelaapp.com/api/v1';
  const key = 'sarela.preview.' + product;
  const form = panel.querySelector('form');
  const status = panel.querySelector('#preview-status');
  const results = panel.querySelector('#preview-result');
  const next = panel.querySelector('#preview-next');
  const feedback = panel.querySelector('#preview-feedback');
  const button = form.querySelector('button');
  const read = k => { try { return JSON.parse(sessionStorage.getItem(k)); } catch { return null; } };
  const write = (k,v) => { try { sessionStorage.setItem(k, JSON.stringify(v)); } catch {} };
  const params = new URLSearchParams(location.search);
  const source = (params.get('utm_source') || '').toLowerCase();
  const acquisition = !source ? 'direct' : /google/.test(source) ? 'google' : /facebook|instagram|meta|^fb$|^ig$/.test(source) ? 'meta' : 'other';
  let state = read(key);
  if (!state || state.expires <= Date.now() || state.product !== product) {
    state = {product, visit: crypto.randomUUID(), acquisition, expires: Date.now()+600000};
  }
  // Carry the main landing's inputs without publishing them in the URL.
  const legacy = credit && read('sarela.credit.pending');
  if (legacy && legacy.expires > Date.now()) {
    state.goal = {amount:legacy.amount, term_months:legacy.term};
    state.result = null;
    try { sessionStorage.removeItem('sarela.credit.pending'); } catch {}
  }
  const remember = () => write(key, state);
  remember();
  const event = name => {
    if (navigator.doNotTrack === '1' || location.hostname !== 'sarelaapp.com') return;
    void fetch(base+'/public/events', {method:'POST',credentials:'omit',keepalive:true,referrerPolicy:'no-referrer',
      headers:{'Content-Type':'application/json'},body:JSON.stringify({product, visit:state.visit,event:name,acquisition:state.acquisition})}).catch(()=>{});
  };
  const el = (tag, value, parent, className) => {
    const node = document.createElement(tag);
    node.textContent = value;
    if (className) node.className = className;
    if (parent) parent.append(node);
    return node;
  };
  const sourceLink = (parent,url) => {
    try {
      const parsed = new URL(url);
      if(parsed.protocol !== 'https:' || parsed.username || parsed.password) return;
      const a=el('a','Ver fuente original ↗',parent);
      a.href=parsed.href; a.target='_blank'; a.rel='noopener noreferrer'; a.addEventListener('click',()=>event('result_source_clicked'));
    } catch {}
  };
  const format = n => Number(n).toLocaleString('es-PE',{minimumFractionDigits:2,maximumFractionDigits:2});
  const date = value => { const d=new Date(value); return Number.isFinite(d.getTime())?d.toLocaleString('es-PE'):''; };
  const goal = () => credit ? {amount:Number(form.elements.amount.value),term_months:Number(form.elements.term_months.value)}
    : {currency:'USD',counter:'PEN',side:form.elements.side.value,amount:Number(form.elements.amount.value)};
  if (state.goal) {
    for (const [k,v] of Object.entries(state.goal)) if(form.elements[k]) form.elements[k].value=v ?? '';
  }
  function render(data) {
    results.replaceChildren();
    next.hidden=false; feedback.hidden=!!state.rated;
    if (credit) {
      const rows = Array.isArray(data.candidates)?data.candidates:[];
      status.textContent = rows.length ? rows.length + ' canales de crédito revisados anteriormente.' : 'Todavía no tenemos canales vigentes suficientes para esta consulta.';
      if (rows.length) el('p','Estos enlaces no confirman monto, plazo, elegibilidad ni aprobación. Comprueba las condiciones con la entidad.',results,'preview-note');
      for (const row of rows) {
        const card=el('article','',results,'preview-row');
        el('strong',row.title||row.domain,card);
        el('small','Revisado: '+date(row.checked_at),card);
        sourceLink(card,row.url);
      }
    } else {
      const rows = Array.isArray(data.quotes)?data.quotes:[];
      status.textContent=rows.length ? rows.length+' cotizaciones observadas de '+data.sources_checked+' fuentes.' : 'No encontramos cotizaciones verificables en este momento.';
      if(rows.length) el('p','Precios referenciales observados a la hora indicada; no incluyen comisiones. Confirma el precio antes de cambiar.',results,'preview-note');
      rows.forEach((row,i)=>{
        const card=el('article','',results,'preview-row');
        if(i===0&&rows.length>1) el('small','Mejor precio observado',card);
        el('strong',row.company,card);
        el('span',(state.goal.side==='BUY'?'Pagas aprox. S/ ':'Recibes aprox. S/ ')+format(row.counter_amount),card,'preview-rate');
        el('small','S/ '+row.rate+' por USD · Consultada: '+date(row.observed_at),card);
        sourceLink(card,row.url);
      });
      if(data.unavailable?.length) el('p','No disponibles: '+data.unavailable.join(', '),results,'preview-note');
    }
  }
  if(state.result) render(state.result);
  event('product_view');
  button.disabled=false;
  form.addEventListener('submit',async e=>{
    e.preventDefault(); if(button.disabled || !form.reportValidity()) return;
    state.goal=goal(); state.result=null; state.rated=false; state.expires=Date.now()+600000; remember();
    results.replaceChildren(); next.hidden=true; feedback.hidden=true; button.disabled=true;
    for(const field of form.querySelectorAll('input,select'))field.disabled=true;
    status.textContent='Consultando fuentes disponibles…'; event('preview_started');
    try {
      const response=await fetch(base+(credit?'/public/credit/preview':'/public/fx/compare'),{
        method:'POST',credentials:'include',referrerPolicy:'no-referrer',
        headers:{'Content-Type':'application/json'},body:JSON.stringify(state.goal)});
      if(!response.ok) {
        status.textContent=response.status===429?'Alcanzaste el límite de acceso gratuito o hay otra consulta en curso. Puedes continuar con tu cuenta o volver más tarde.'
          : response.status===503?'La consulta pública aún no está disponible. Puedes ingresar a tu cuenta y comprobar la disponibilidad.'
          :'No pudimos completar la consulta. Revisa los datos e inténtalo nuevamente.';
        next.hidden=false; event('preview_failed'); return;
      }
      state.result=await response.json(); remember(); render(state.result);
      event((credit?state.result.candidates:state.result.quotes)?.length?'preview_completed':'preview_empty');
    } catch {
      status.textContent='No pudimos conectarnos. Puedes reintentar o continuar con tu cuenta.'; next.hidden=false; event('preview_failed');
    } finally {button.disabled=false;for(const field of form.querySelectorAll('input,select'))field.disabled=false;}
  });
  form.addEventListener('input',()=>{
    if(button.disabled)return;
    if(state.result){state.result=null;results.replaceChildren();status.textContent='';feedback.hidden=true;next.hidden=true;}
    state.goal=goal();remember();
  });
  feedback.addEventListener('click',e=>{
    const rating=e.target.dataset.rating;
    if(!['yes','no'].includes(rating))return;
    event('feedback_'+rating);state.rated=true;remember();feedback.hidden=true;
    el('p','Gracias por tu opinión.',results,'preview-note');
  });
  document.querySelectorAll('[data-preview-login]').forEach(link=>link.addEventListener('click',()=>{
    state.goal=goal(); state.expires=Date.now()+600000; remember();
    write('sarela.preview.pending',product); event('signup_cta_clicked');
  }));
})();
