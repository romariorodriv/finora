"""Dynamic public form discovery. No personal data or external form submissions.

The same browser engine can exercise fill/submit/read against isolated synthetic
fixtures. Live discovery is read-only, DNS-pinned, and cannot turn a discovered
form into an authorized recipient by itself.
"""
import asyncio
import os
import ipaddress
import re
from urllib.parse import urlsplit
from playwright.async_api import async_playwright
from .application import prepare, SEEDS, host
from .verify import public_addresses, target
from ...core import llm

FIELDS = {
    "dni": r"\bdni\b|documento de identidad|n[uú]mero de documento",
    "email": r"e-?mail|correo",
    "phone": r"celular|tel[eé]fono|m[oó]vil",
    "name": r"nombre|apellido",
    "income": r"ingreso|sueldo|salario",
    "amount": r"monto|importe|cantidad",
    "term": r"plazo|cuotas|meses",
    "employment": r"ocupaci[oó]n|situaci[oó]n laboral|tipo de trabajo",
    "tenure": r"antig[uü]edad",
}
BLOCKED=r"contrase[nñ]a|password|\bpin\b|\botp\b|c[oó]digo de verificaci[oó]n|tarjeta|cuenta bancaria|captcha|token"
OBSERVE = """() => Array.from(document.querySelectorAll('form')).slice(0,12).map(f=>({
  method:(f.method||'get').toLowerCase(),action:f.action||location.href,
  fields:Array.from(f.querySelectorAll('input,select,textarea')).filter(e=>e.getClientRects().length&& !['hidden','submit','button','reset'].includes(e.type)).slice(0,25).map(e=>({
  type:e.type,label:(Array.from(e.labels||[]).map(l=>l.innerText).join(' ')||e.getAttribute('aria-label')||e.placeholder||e.name||'').slice(0,120),required:e.required||e.getAttribute('aria-required')==='true'})),
  buttons:Array.from(f.querySelectorAll('button,input[type=submit]')).filter(e=>e.getClientRects().length).slice(0,8).map(e=>(e.innerText||e.value||'').trim().slice(0,100))
}))"""
def fields_of(form):
    found=set()
    unsupported=False
    for field in form.get("fields",[]):
        label=field.get("label","").lower()
        typ=field.get("type","")
        if typ in {"password","file"} or re.search(BLOCKED,label,re.I):
            unsupported=True
            continue
        matches=[name for name,pattern in FIELDS.items() if re.search(pattern,label,re.I)]
        if typ=="email": matches=["email"]
        if typ=="tel": matches=["phone"]
        if len(matches)==1: found.add(matches[0])
        elif field.get("required"): unsupported=True
    return sorted(found),unsupported

def describe(forms,origin):
    candidates=[]
    for f in forms:
        if host(f.get("action",""))!=host(origin): continue
        buttons=" ".join(f.get("buttons",[])).lower()
        fields,blocked=fields_of(f)
        if not fields: continue
        # Signals identify candidates, not a guarantee about side effects.
        kind="UNKNOWN"
        if re.search(r"contratar|desembols|aceptar oferta|firmar",buttons): kind="CONTRACT_RISK"
        elif re.search(r"precalific|preaprob|consultar|evaluar",buttons): kind="CONSULT_CANDIDATE"
        elif re.search(r"solicitar|postular",buttons): kind="APPLICATION_CANDIDATE"
        candidates.append({"kind":kind,"fields":fields,"requires_intervention":blocked})
    return candidates

def candidate_urls(job):
    result=job.get("result") or {}
    seen=set()
    urls=[]
    # The search results drive discovery; seeds are display names only.
    # Every URL is independently validated again before launching Chromium.
    for item in [*result.get("results",[]),*result.get("market_leads",[])]:
        url=item.get("url","")
        domain=host(url)
        if not domain or domain in seen: continue
        p=urlsplit(url)
        try: target(url)
        except (ValueError, TypeError): continue
        seen.add(domain)
        urls.append(url)
    return urls

async def inspect(url):
    target(url)
    p=urlsplit(url)
    addresses=await asyncio.wait_for(asyncio.to_thread(public_addresses,p.hostname),timeout=4)
    # Pin exact hostname; disallow third-party requests and browser background traffic.
    ip=next((a for a in addresses if ipaddress.ip_address(a).version==4),None)
    if not ip: return []
    async with async_playwright() as pw:
        browser=await pw.chromium.launch(headless=True,args=[
            "--disable-background-networking","--disable-quic",
            "--host-resolver-rules=MAP "+p.hostname+" "+ip+", MAP * ~NOTFOUND"])
        try:
            ctx=await browser.new_context(service_workers="block",accept_downloads=False)
            async def route(r):
                u=urlsplit(r.request.url)
                if r.request.method in {"GET","HEAD"} and u.scheme=="https" and u.hostname==p.hostname and u.port in (None,443) and not u.username and not u.password:
                    await r.continue_()
                else: await r.abort()
            await ctx.route("**/*",route)
            page=await ctx.new_page()
            if hasattr(page,"route_web_socket"):
                await page.route_web_socket("**/*",lambda ws:ws.close())
            response=await page.goto(url,wait_until="domcontentloaded",timeout=8000)
            if not response or response.status>=400: return []
            forms=await page.evaluate(OBSERVE)
            # Follow one observed same-origin evaluation link, without clicking/submitting.
            if not forms:
                links=await page.locator("a[href]").evaluate_all("els=>els.slice(0,200).map(e=>({url:e.href,label:(e.innerText||'').slice(0,100)}))")
                links=[x for x in links if urlsplit(x["url"]).hostname==p.hostname and host(x["url"])==host(url) and not urlsplit(x["url"]).query and not urlsplit(x["url"]).fragment and re.search(r"precalific|preaprob|consulta.*cr[eé]dito|eval[uú]a",x["label"],re.I)]
                if links:
                    response=await page.goto(links[0]["url"],wait_until="domcontentloaded",timeout=6000)
                    if response and response.status<400: forms=await page.evaluate(OBSERVE)
            return describe(forms,url)
        finally: await browser.close()

async def discover_forms(job, inspector=None):
    inspector=inspector or inspect
    plan=prepare(job)
    urls=candidate_urls(job)
    sem=asyncio.Semaphore(2)
    async def one(url):
        async with sem:
            try: return SEEDS.get(host(url),host(url)),await asyncio.wait_for(inspector(url),timeout=20),True
            except Exception: return SEEDS.get(host(url),host(url)),[],False
    observations={}
    # All tasks are awaited/cancelled by gather in a bounded scope.
    tasks=[asyncio.create_task(one(url)) for url in urls]
    try:
        for future in asyncio.as_completed(tasks,timeout=max(10,min(240,int(os.getenv('SARELA_FORM_SCAN_SECONDS','55'))))):
            provider,forms,ok=await future
            observations[provider.casefold()]=(forms,ok)
    except asyncio.TimeoutError: pass
    finally:
        for task in tasks:
            if not task.done(): task.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)
    count=0
    for row in plan["entities"]:
        found=observations.get(row["provider"].casefold())
        if not found:
            row["status"]="CHANNEL_NOT_INSPECTED"
            continue
        forms,ok=found
        row["forms"]=forms
        row["required_fields"]=sorted({k for f in forms for k in f["fields"]})
        row["status"]="FORM_FOUND" if forms else ("FORM_NOT_FOUND" if ok else "CHANNEL_UNAVAILABLE")
        count+=int(bool(forms))
    plan.update(stage="FORM_DISCOVERY_COMPLETE",forms_found=count, inspected_count=len(observations), candidate_count=len(urls), required_fields=sorted({k for row in plan["entities"] for k in row["required_fields"]}),
        message=f"Encontré formularios en {count} entidades. Todavía no se ha enviado ninguna evaluación; un formulario encontrado no confirma que el canal permita una postulación delegada.")
    return plan

async def exercise_fixture(page, profile):
    """Synthetic-only end-to-end exercise. Never navigates to a live destination."""
    if page.url!="about:blank": raise ValueError("Fixture only")
    await page.route("**/*",lambda route:route.abort())
    await page.set_content("""<form id="evaluation"><label>Correo<input type="email" required></label>
      <label>Monto<input type="number" required></label><button>Consultar</button></form>
      <output id="result"></output><script>
      document.querySelector('form').onsubmit=e=>{e.preventDefault();document.querySelector('output').textContent='Resultado de prueba: responderemos por correo';};
      </script>""")
    await page.get_by_label("Correo").fill(profile["email"])
    await page.get_by_label("Monto").fill(str(profile["amount"]))
    await page.get_by_role("button",name="Consultar").click()
    return await page.locator("#result").inner_text()
