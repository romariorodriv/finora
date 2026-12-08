"""Open-market search. Stop on saturation or resource budget, not entity count."""
import asyncio
import time
from urllib.parse import urlsplit
from ...tools.web_search import search
from ...core.budget import market_seconds, search_budget

def normalized_host(url):
    try:
        p=urlsplit(url)
        if p.scheme!="https" or not p.hostname or p.username or p.password or p.port not in (None,443): return None
        return p.hostname.lower().removeprefix("www.")
    except ValueError: return None

async def research_market(objective, *, lookup=search, seconds=None, max_requests=None, report=None):
    purpose={"business":"negocio microempresa","vehicle":"vehicular","housing":"vivienda","debt":"compra de deuda","personal":"personal","other":"personal","card":"tarjetas de crédito"}.get(objective.get("purpose"),"personal")
    amount=objective.get("amount")
    focus=f" monto S/ {amount:g} y montos menores" if amount else " montos mínimos y máximos"
    deadline=time.monotonic()+(market_seconds() if seconds is None else seconds)
    budget=search_budget() if max_requests is None else max_requests
    categories=["bancos","cajas municipales y rurales","financieras","fintech préstamos en línea","cooperativas registradas","microfinanzas","entidades regionales","préstamos pequeños y primer crédito"]
    if objective.get("purpose")=="card":
        categories=["bancos","financieras","cajas","emisores de tarjetas de crédito","tarjetas sin membresía","tarjetas garantizadas"]
    unique={}; hosts=set(); stagnant=0; requests=0; failures=0; stop="REQUEST_BUDGET"
    if report: report("Búsqueda abierta en Perú","INVESTIGATING")
    while requests<budget:
        remaining=deadline-time.monotonic()
        if remaining<=0: stop="TIME_BUDGET"; break
        category=categories[requests%len(categories)]
        prior=", ".join(sorted(hosts)[-30:])
        query=f"Perú crédito {purpose} {category}{focus}; productos y páginas oficiales con condiciones públicas"
        if prior: query+=f"; buscar otras entidades distintas de estos dominios ya encontrados: {prior}"
        requests+=1
        before=len(hosts)
        before_sources=len(unique)
        try: rows=await asyncio.wait_for(lookup(query),timeout=min(21,remaining))
        except Exception:
            failures+=1
            if failures>=2 and not unique: stop="PROVIDER_UNAVAILABLE"; break
            continue
        for item in rows:
            url=item.get("url","")
            host=normalized_host(url)
            if not host: continue
            excerpt=str(item.get("excerpt",""))[:600]
            key=(url,excerpt)
            if key not in unique:
                unique[key]={"url":url,"title":str(item.get("title",""))[:180],"excerpt":excerpt,"host":host,"status":"UNVERIFIED_LEAD"}
            hosts.add(host)
        stagnant=stagnant+1 if len(hosts)==before and len(unique)==before_sources else 0
        if requests>=4 and stagnant>=3: stop="SATURATION"; break
    if report: report("Búsqueda abierta en Perú","REVIEWED" if unique else "UNAVAILABLE")
    return {"leads":list(unique.values()),"domains_discovered":len(hosts),"search_requests":requests,"search_failures":failures,"stop_reason":stop}

async def discover_market(objective, *, lookup=search):
    return (await research_market(objective,lookup=lookup))["leads"]
