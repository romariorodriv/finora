"""Open-market search. Stop on saturation or resource budget, not entity count."""
import asyncio
from collections import Counter
import re
import time
from urllib.parse import urlsplit
from ...tools.web_search import search
from ...core.budget import market_seconds, search_budget
from ...core.guardrails import public_citation
from .directory import identity


def plan_candidates(leads, objective):
    ranked = {}
    rejected = Counter()
    topics = {
        "card": r"tarjet", "vehicle": r"veh[ií]cul|autom[oó]vil",
        "business": r"negocio|microempresa|capital de trabajo", "housing": r"hipotec|vivienda",
        "debt": r"deuda|refinanci|consolid", "personal": r"pr[eé]stamo|consumo|personal",
    }
    topic = topics.get(objective.get("purpose"), topics["personal"])
    for lead in leads:
        try:
            url = public_citation(lead.get("url"))
        except ValueError as exc:
            reason = "UNSUPPORTED_QUERY" if str(exc) == "UNSUPPORTED_QUERY" else "DESTINATION_REJECTED"
            rejected[reason] += 1
            lead["destination_status"] = reason
            continue
        host = normalized_host(url)
        path = urlsplit(url).path.lower()
        title = str(lead.get("title", ""))
        context = " ".join((path, title, str(lead.get("excerpt", ""))))
        if re.search(r"comparador|compare (?:rates|loans)|/comparar", path + " " + title, re.I):
            kind = "COMPARATOR"
        elif re.search(r"/blog(?:/|$)|/noticias(?:/|$)|/gu[ií]as?(?:/|$)", path):
            kind = "EDITORIAL"
        elif identity(url):
            kind = "DIRECTORY_ENTITY"
        elif re.search(r"cr[eé]dit|pr[eé]stam|financiam|tarjet", path, re.I):
            kind = "CREDIT_PRODUCT_CANDIDATE"
        else:
            kind = "OTHER"
        lead.update(url=url, host=host, source_kind=kind)
        if kind in {"COMPARATOR", "EDITORIAL"}:
            rejected[kind] += 1
            continue
        score = 4 * bool(re.search(topic, path + " " + title, re.I)) + 2 * bool(re.search(topic, context, re.I))
        if kind in {"DIRECTORY_ENTITY", "CREDIT_PRODUCT_CANDIDATE"}:
            score += 1
        previous = ranked.get(url)
        if previous is None or score > previous[0]:
            ranked[url] = (score, host, url)
    counts = Counter()
    candidates = []
    for _, host, url in sorted(ranked.values(), key=lambda row: -row[0]):
        if counts[host] < 3:
            candidates.append((host, url))
            counts[host] += 1
        else:
            rejected["DOMAIN_PRODUCT_BUDGET"] += 1
    return candidates, dict(rejected)

def normalized_host(url):
    try:
        p=urlsplit(url)
        if p.scheme!="https" or not p.hostname or p.username or p.password or p.port not in (None,443): return None
        return p.hostname.lower().removeprefix("www.")
    except ValueError: return None

async def research_market(objective, *, lookup=search, seconds=None, max_requests=None, report=None, refinement=False):
    purpose={"business":"negocio microempresa","vehicle":"vehicular","housing":"vivienda","debt":"compra de deuda","personal":"personal","other":"personal","card":"tarjetas de crédito"}.get(objective.get("purpose"),"personal")
    amount=objective.get("amount")
    focus=f" monto S/ {amount:g} y montos menores" if amount else " montos mínimos y máximos"
    deadline=time.monotonic()+(market_seconds() if seconds is None else seconds)
    budget=search_budget() if max_requests is None else max_requests
    categories=["bancos","cajas municipales y rurales","financieras","fintech préstamos en línea","cooperativas registradas","microfinanzas","entidades regionales","préstamos pequeños y primer crédito"]
    if objective.get("purpose")=="card":
        categories=["bancos","financieras","cajas","emisores de tarjetas de crédito","tarjetas sin membresía","tarjetas garantizadas"]
    unique={}; hosts=set(); stagnant=0; requests=0; failures=0; stop="REQUEST_BUDGET"
    errors = Counter()
    if report: report("Búsqueda abierta en Perú","INVESTIGATING")
    while requests<budget:
        remaining=deadline-time.monotonic()
        if remaining<=0: stop="TIME_BUDGET"; break
        category=categories[requests%len(categories)]
        prior=", ".join(sorted(hosts)[-30:])
        query=f"Perú crédito {purpose} {category}{focus}; productos y páginas oficiales con condiciones públicas"
        if refinement:
            query += "; busca fichas alternativas del producto con requisitos, montos y URL canónica"
        if requests and not plan_candidates([dict(item) for item in unique.values()], objective)[0]:
            query += "; prioriza URL canónica directa a la ficha del producto, sin parámetros"
        if prior: query+=f"; buscar otras entidades distintas de estos dominios ya encontrados: {prior}"
        requests+=1
        before=len(hosts)
        before_sources=len(unique)
        try: rows=await asyncio.wait_for(lookup(query),timeout=min(21,remaining))
        except Exception as exc:
            failures+=1
            code = str(exc)
            errors[code if code in {"SEARCH_NOT_CONFIGURED", "SEARCH_PROVIDER_UNAVAILABLE", "SEARCH_TIMEOUT"}
                   else "SEARCH_TIMEOUT" if isinstance(exc, TimeoutError) else "SEARCH_PROVIDER_UNAVAILABLE"] += 1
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
    return {"leads":list(unique.values()),"domains_discovered":len(hosts),"search_requests":requests,
            "search_failures":failures,"search_errors":dict(errors),"stop_reason":stop}

async def discover_market(objective, *, lookup=search):
    return (await research_market(objective,lookup=lookup))["leads"]
