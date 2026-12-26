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
  const tags = window.sarelaTags || {};
  const source = tags.utm_source || '';
  const acquisition = !source ? 'direct' : /google/.test(source) ? 'google' : /facebook|instagram|meta|^fb$|^ig$/.test(source) ? 'meta' : 'other';
  let state = read(key);
  if (!state || state.expires <= Date.now() || state.product !== product || (Object.keys(tags).length && JSON.stringify(tags)!==JSON.stringify(state.tags))) {
    state = {product, tags, visit: crypto.randomUUID(), acquisition, expires: Date.now()+600000};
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
      headers:{'Content-Type':'application/json'},body:JSON.stringify({product, visit:state.visit,event:name,tags:state.tags,attempt:state.attempt,acquisition:state.acquisition})}).catch(()=>{});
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
  const details = feedback.querySelector('form');
  const ratingStatus = feedback.querySelector('#rating-status');
  const submitRating = details.querySelector('button');
  const choices = [...feedback.querySelectorAll('[data-rating]')];
  let rating;
  function render(data, restored=false) {
    details.reset(); details.hidden=true; ratingStatus.textContent='';
    choices.forEach(b=>b.setAttribute('aria-pressed','false'));
    results.replaceChildren();
    next.hidden=false; feedback.hidden=!!state.rated || !data.receipt || navigator.doNotTrack==='1';
    if (credit) {
      const rows = Array.isArray(data.candidates)?data.candidates:[];
      status.textContent = rows.length ? (rows.length===1?'1 canal de crédito revisado anteriormente.':rows.length+' canales de crédito revisados anteriormente.') : 'Todavía no tenemos canales vigentes suficientes para esta consulta.';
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
      const buying=state.goal.side==='BUY';
      const cents=row=>Math.round(Number(row.counter_amount)*100);
      const best=rows.filter(row=>Number(row.rate)===Number(rows[0].rate));
      if(rows.length>1){
        const spread=Math.abs(cents(rows.at(-1))-cents(rows[0]))/100;
        el('p', spread ? 'Con el mejor precio '+(buying?'pagas hasta S/ '+format(spread)+' menos':'recibes hasta S/ '+format(spread)+' más')+' frente al menos favorable de esta lista.' : 'El total es el mismo en todas las opciones.',results,'preview-benefit');
      }
      rows.forEach(row=>{
        const winner=rows.length>1 && best.includes(row);
        const card=el('article','',results,winner?'preview-row winner':'preview-row');
        if(winner) el('small',best.length>1?'Mejor precio observado · Empate':'Mejor precio observado',card);
        el('strong',row.company,card);
        el('small',buying?'Pagas aprox.':'Recibes aprox.',card);
        el('span','S/ '+format(row.counter_amount),card,'preview-rate');
        const diff=Math.abs(cents(row)-cents(rows[0]))/100;
        if(diff) el('small','S/ '+format(diff)+(buying?' más':' menos')+' frente al mejor precio',card);
        if(restored){
          const minutes=Math.max(0,Math.floor((Date.now()-Date.parse(row.observed_at))/60000));
          el('small','Cotización recuperada · hace '+(minutes?minutes+' min':'menos de 1 min')+'. Vuelve a comparar para actualizar.',card);
        }
        el('small','S/ '+row.rate+' por USD · Consultada: '+date(row.observed_at),card);
        sourceLink(card,row.url);
      });
      if(data.unavailable?.length) el('p','No disponibles: '+data.unavailable.join(', '),results,'preview-note');
    }
  }
  if(state.result) render(state.result,true);
  event('product_view');
  button.disabled=false;
  form.addEventListener('submit',async e=>{
    e.preventDefault(); if(button.disabled || !form.reportValidity()) return;
    state.attempt=crypto.randomUUID(); state.goal=goal(); state.result=null; state.rated=false; state.expires=Date.now()+600000; remember();
    results.replaceChildren(); next.hidden=true; feedback.hidden=true; button.disabled=true;
    for(const field of form.querySelectorAll('input,select'))field.disabled=true;
    status.textContent='Consultando fuentes disponibles…'; event('preview_started'); event('visit_started_query');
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
      const count=(credit?state.result.candidates:state.result.quotes)?.length;
      event(count?'preview_completed':'preview_empty');
      if(count) { event('result_viewed'); event('visit_got_result'); }
      if(!credit && count>=2) event('comparable_result');
    } catch {
      status.textContent='No pudimos conectarnos. Puedes reintentar o continuar con tu cuenta.'; next.hidden=false; event('preview_failed');
    } finally {button.disabled=false;for(const field of form.querySelectorAll('input,select'))field.disabled=false;}
  });
  form.addEventListener('input',()=>{
    if(button.disabled)return;
    if(state.result){state.result=null;results.replaceChildren();status.textContent='';feedback.hidden=true;next.hidden=true;}
    state.goal=goal();remember();
  });
  choices.forEach(choice=>choice.addEventListener('click',()=>{
    rating=choice.dataset.rating;
    choices.forEach(b=>b.setAttribute('aria-pressed',String(b===choice)));
    details.hidden=false; submitRating.disabled=false;
    details.elements.reason.parentElement.hidden=rating==='yes';
    details.elements.reason.disabled=rating==='yes';
    details.querySelector(rating==='yes'?'textarea':'select').focus();
  }));
  details.addEventListener('submit',async e=>{
    e.preventDefault();
    if(submitRating.disabled || !state.result?.receipt || !rating)return;
    const receipt=state.result.receipt;
    submitRating.disabled=true;
    choices.forEach(b=>b.disabled=true);
    ratingStatus.textContent='Guardando…';
    try {
      const response=await fetch(base+'/public/feedback',{method:'POST',credentials:'omit',referrerPolicy:'no-referrer',
        headers:{'Content-Type':'application/json'},body:JSON.stringify({product,tags:state.tags,receipt,
          helpful:rating==='yes',reason:rating==='no'&&details.elements.reason.value||null,
          comment:details.elements.comment.value.trim()||null})});
      if(receipt!==state.result?.receipt)return;
      const duplicate=response.status===409;
      if(!duplicate && (response.status!==201 || !(await response.json()).stored))throw Error();
      if(receipt!==state.result?.receipt)return;
      state.rated=true;remember();feedback.hidden=true;details.reset();
      el('p',duplicate?'Esta consulta ya tiene una opinión guardada.':'Opinión guardada. Gracias.',results,'preview-note');
    } catch {
      if(receipt===state.result?.receipt)ratingStatus.textContent='No pudimos confirmar el envío. Vuelve a intentarlo.';
    } finally {
      choices.forEach(b=>b.disabled=false);
      submitRating.disabled=false;
    }
  });
  document.querySelectorAll('[data-preview-login]').forEach(link=>link.addEventListener('click',()=>{
    state.goal=goal(); state.expires=Date.now()+600000; remember();
    write('sarela.preview.pending',product); event('signup_cta_clicked');
  }));
})();
