"""Open-market search. Stop on saturation or resource budget, not entity count."""
import asyncio
from collections import Counter
from hashlib import sha256
import logging
import re
import time
from urllib.parse import urlsplit
from ...tools.web_search import search
from ...core.budget import market_seconds, search_budget
from ...core.guardrails import public_citation
from ...core.research import ResearchPersistenceError, current_budget
from .directory import identity

logger = logging.getLogger(__name__)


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
            reason = lead.get("destination_status") or (
                "UNSUPPORTED_QUERY" if str(exc) == "UNSUPPORTED_QUERY" else "DESTINATION_REJECTED")
            rejected[reason] += 1
            lead["destination_status"] = reason
            continue
        host = normalized_host(url)
        path = urlsplit(url).path.lower()
        title = str(lead.get("title", ""))
        context = " ".join((path, title, str(lead.get("excerpt", ""))))
        if host == "gob.pe" or host.endswith(".gob.pe"):
            kind = "PUBLIC_INFORMATION"
        elif re.search(r"comparador|compare (?:rates|loans)|/comparar", path + " " + title, re.I):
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
        if kind in {"COMPARATOR", "EDITORIAL", "PUBLIC_INFORMATION"}:
            rejected[kind] += 1
            continue
        score = 4 * bool(re.search(topic, path + " " + title, re.I)) + 2 * bool(re.search(topic, context, re.I))
        lead["product_relevance"] = "RELATED" if score else "UNDETERMINED"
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

async def research_market(objective, *, lookup=search, seconds=None, max_requests=None, report=None,
                          refinement=False, prior_leads=(), prior_queries=(), gaps=(), yield_candidates=False):
    purpose={"business":"negocio microempresa","vehicle":"vehicular","housing":"vivienda","debt":"compra de deuda","personal":"personal","other":"personal","card":"tarjetas de crédito"}.get(objective.get("purpose"),"personal")
    amount=objective.get("amount")
    focus=f" monto S/ {amount:g}" if amount else " montos mínimos y máximos"
    if objective.get("term_months"):
        focus += f" plazo {objective['term_months']} meses"
    deadline=time.monotonic()+(market_seconds() if seconds is None else seconds)
    budget=search_budget() if max_requests is None else max_requests
    categories=["bancos","cajas municipales y rurales","financieras","fintech préstamos en línea","cooperativas registradas","microfinanzas","entidades regionales","préstamos pequeños y primer crédito"]
    if objective.get("purpose")=="card":
        categories=["bancos","financieras","cajas","emisores de tarjetas de crédito","tarjetas sin membresía","tarjetas garantizadas"]
    unique = {(item["url"], item.get("excerpt", "")): dict(item) for item in prior_leads}
    previous = set(unique)
    hosts = {item["host"] for item in unique.values() if item.get("host")}
    candidates, _ = plan_candidates(list(unique.values()), objective)
    known = {url for _, url in candidates}
    stagnant = requests = failures = 0
    stop = "REQUEST_BUDGET"
    queries = []
    query_ids = set(prior_queries)
    usage = current_budget.get()
    errors = Counter()
    if report: report("Búsqueda abierta en Perú","INVESTIGATING")
    focuses = ["entidades reguladas y alternativas digitales", *categories] if not refinement else categories[1:] + categories[:1]
    for category in focuses:
        if requests >= budget:
            break
        remaining=deadline-time.monotonic()
        if remaining<=0: stop="TIME_BUDGET"; break
        prior=", ".join(sorted(hosts)[:12])
        query=f"Perú crédito {purpose} {category}{focus}; fichas directas de prestamistas con condiciones públicas; no promociones ni portales informativos"
        if refinement:
            query += ("; incluye páginas públicas de requisitos e inicio del canal" if "credit_channels" in gaps
                      else "; busca fichas alternativas con montos, plazos y URL canónica")
        if requests and not known:
            query += "; prioriza URL canónica directa a la ficha del producto, sin parámetros"
        if prior: query+=f"; buscar otras entidades distintas de estos dominios ya encontrados: {prior}"
        query_id = sha256(query.encode()).hexdigest()[:16]
        if query_id in query_ids:
            continue
        query_ids.add(query_id)
        requests += 1
        started = time.monotonic()
        record = {"id": query_id, "new_references": 0, "accepted_candidates": 0, "new_candidates": 0,
                  "rejected_candidates": {}, "duplicate_references": 0, "adds_information": False}
        before = len(usage.records) if usage else 0
        rows = []
        try:
            rows = await asyncio.wait_for(lookup(query), timeout=min(21,remaining))
        except ResearchPersistenceError:
            raise
        except Exception as exc:
            code = str(exc)
            reason = (code if code in {"SEARCH_NOT_CONFIGURED", "SEARCH_PROVIDER_UNAVAILABLE", "SEARCH_TIMEOUT",
                                      "AI_BUDGET_EXHAUSTED"} else "SEARCH_TIMEOUT" if isinstance(exc, TimeoutError)
                      else "SEARCH_PROVIDER_UNAVAILABLE")
            errors[reason] += 1
            failures += 1
            record["error"] = reason
        batch = []
        for item in rows:
            url=item.get("url","")
            host=normalized_host(url)
            if not host: continue
            try:
                url = public_citation(url)
            except ValueError:
                pass  # Preserve the rejection for the current investigation.
            excerpt=str(item.get("excerpt",""))[:600]
            key=(url,excerpt)
            row = {"url":url,"title":str(item.get("title",""))[:180],"excerpt":excerpt,"host":host,"status":"UNVERIFIED_LEAD"}
            batch.append(dict(row))
            if key not in unique:
                unique[key] = row
                record["new_references"] += 1
            else:
                record["duplicate_references"] += 1
            hosts.add(host)
        eligible, rejected = plan_candidates(batch, objective)
        batch_urls = {url for _, url in eligible}
        record.update(elapsed_ms=round((time.monotonic() - started) * 1000),
                      references_returned=len(rows),
                      related_references=sum(row.get("product_relevance") == "RELATED" for row in batch),
                      accepted_candidates=len(batch_urls), new_candidates=len(batch_urls - known),
                      rejected_candidates=rejected, adds_information=bool(batch_urls - known))
        call = next((row for row in reversed(usage.records[before:]) if row["kind"] == "search"), {}) if usage else {}
        record["tokens"] = call.get("total_tokens")
        record["provider_call_id"] = call.get("call_id")
        queries.append(record)
        logger.info("market_query investigation=%s %s", usage.id if usage else None, record)
        known.update(batch_urls)
        stagnant = 0 if record["adds_information"] else stagnant + 1
        if record.get("error") in {"AI_BUDGET_EXHAUSTED", "SEARCH_NOT_CONFIGURED"}:
            stop = record["error"]
            break
        if failures >= 2 and not known:
            stop = "PROVIDER_UNAVAILABLE"
            break
        if yield_candidates and record["new_candidates"]:
            stop = "READY_TO_NAVIGATE"
            break
        if stagnant >= (2 if refinement or yield_candidates else 3):
            stop = "SATURATION"
            break
    if report: report("Búsqueda abierta en Perú","REVIEWED" if unique else "UNAVAILABLE")
    return {"leads":[item for key, item in unique.items() if key not in previous],
            "domains_discovered":len(hosts),"search_requests":requests,
            "search_failures":failures,"search_errors":dict(errors),"stop_reason":stop,"queries":queries}

async def discover_market(objective, *, lookup=search):
    return (await research_market(objective,lookup=lookup))["leads"]
