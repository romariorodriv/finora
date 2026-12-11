"""Public market discovery driven by search, with directory fallback."""
import asyncio
from collections import Counter
import logging
import os
from datetime import datetime, timezone
from time import monotonic

from . import catalog
from .classification import summarize, candidates, EVALUATION_FORMS, FORM_TYPES
from .comparison import summarize_amounts, compare, range_evidence
from .directory import identity, ENTITIES
from .evidence import extract_evidence
from .market import plan_candidates, research_market
from ...core.budget import investigation_seconds, market_seconds, search_budget
from ...core.guardrails import target
from ...tools.browser import redact, shared_browser

logger = logging.getLogger(__name__)
_discovery_lock = asyncio.Lock()

BANKS = {
    "Prestamype": "https://www.prestamype.com/prestamos",
    "Merite": "https://merite.pe/",
    "Solventa": "https://solventa.pe/",
    "Scotiabank": (
        "https://public.scotiabank.com.pe/doctypes/public/draft/"
        "cad392e8-d469-4663-9e62-b031214e69a5/"
        "78ed274c-95d5-4262-82dd-3a963596a740"
    ),
    "Wandoo": "https://wandoo.pe/",
}


async def inspect(url, objective, *, engine=None):
    from .autonomous_browser import describe

    result = {"url": url, "status": "ERROR", "fields": [], "observed_forms": [], "public_evidence": []}
    try:
        domain, _ = target(url)
    except ValueError:
        result["navigation"] = {"stop_reason": "DESTINATION_REJECTED", "errors": ["DESTINATION_REJECTED"]}
        return result
    result["bank"] = domain.removeprefix("www.")
    scan = await (engine or shared_browser()).explore(
        url, {key: value for key, value in objective.items() if key in {"amount", "term_months", "purpose"}},
        instructions="Find public Peruvian credit product conditions and publicly visible form requirements.",
        model=os.getenv("SARELA_CREDIT_MODEL"),
        form_types=FORM_TYPES,
    )
    result["navigation"] = {
        "domains_visited": scan.domains_visited, "pages_inspected": len(scan.pages),
        "stop_reason": scan.status, "errors": scan.errors,
        "requests": scan.requests, "bytes_received": scan.bytes_received, "elapsed_ms": scan.elapsed_ms,
        "model": scan.model, "diagnostics": scan.diagnostics, "resource_blocks": scan.resource_blocks,
        "active_contexts": scan.active_contexts, "service_memory_bytes": scan.memory_bytes,
    }
    if not scan.pages:
        return result
    result.update(status="CHANNEL_REVIEW_REQUIRED", observed_at=datetime.now(timezone.utc).isoformat())
    for page in scan.pages:
        result["observed_forms"].extend(describe(page["forms"], url))
        for form in page["forms"]:
            result["fields"].extend(form["fields"])
        for document in page["documents"]:
            result["public_evidence"].extend(extract_evidence(document["text"], document["source"]))
    result["public_evidence"] = list({
        (row["kind"], row["text"], row["source"]): row for row in result["public_evidence"]
    }.values())[:20]
    result["fields"] = result["fields"][:60]
    return result


async def _discover(progress=None, objective=None):
    started = monotonic()
    objective = objective or {}
    results = await asyncio.to_thread(catalog.load)
    leads = []
    market = {}
    visited = []
    deadline = monotonic() + investigation_seconds() - 15
    stop_reason = "FINISHED"
    fallback_reason = None
    rejections = {}
    completion = "PARTIAL"

    def snapshot():
        for item in results:
            item["directory"] = identity(item["url"])
            if item["directory"]:
                item["bank"] = item["directory"]["name"]
        reports = [item["navigation"] for item in visited]
        result = compare({
            "research_plan": {"mode": "OPEN_MARKET", "directory_fallback": bool(fallback_reason),
                              "fallback_reason": fallback_reason, "candidate_rejections": rejections},
            "completion": completion,
            "market_leads": [{**lead, "url": "" if lead.get("destination_status") else lead["url"],
                              "title": redact(lead.get("title", "")), "excerpt": redact(lead.get("excerpt", ""))}
                             for lead in leads],
            "market_metrics": {key: value for key, value in market.items() if key != "leads"},
            "browser_metrics": {
                "references_discovered": len(leads),
                "domains_visited": len({target(item["url"])[0] for item in visited
                                        if item["navigation"].get("domains_visited")}),
                "pages_inspected": sum(report.get("pages_inspected", 0) for report in reports),
                "forms_found": sum(len(item["observed_forms"]) for item in visited),
                "evaluation_forms": sum(form["kind"] in EVALUATION_FORMS
                                        for item in visited for form in item["observed_forms"]),
                "simulators": sum(form["kind"] == "CREDIT_SIMULATOR" for item in visited
                                  for form in item["observed_forms"]),
                "contacts": sum(form["kind"] == "CONTACT" for item in visited for form in item["observed_forms"]),
                "products_observed": len({evidence["source"] for item in visited
                                          for evidence in item["public_evidence"] if evidence["kind"] == "amount"}),
                "model_calls": sum(report.get("model", {}).get("calls", 0) for report in reports),
                "model_actions": sum(len(report.get("model", {}).get("executed", [])) for report in reports),
                "model_tokens": sum(report.get("model", {}).get("tokens", 0) for report in reports),
                "observed_fields": sorted({key for item in visited for form in item["observed_forms"] for key in form["fields"]}),
                "required_fields": sorted({key for item in visited for form in item["observed_forms"]
                                           for key in form["required_fields"]}),
                "authorized_fields": [],
                "navigation_errors": sum(len(report["errors"]) for report in reports),
                "stop_reason": stop_reason,
            },
            "amount_summary": summarize_amounts(results, objective.get("amount")),
            "candidate_requirements": sorted({field for item in results if item["status"] != "ERROR" for field in candidates(item)}),
            "offers_verified": 0,
            "mode": "discovery" if any(item.get("public_evidence") or any(
                form["kind"] in EVALUATION_FORMS for form in item.get("observed_forms", [])
            ) for item in visited) else "unavailable",
            "results": results,
            "message": "Condiciones públicas; ninguna entidad evaluó tu solicitud.",
        }, objective.get("amount"), objective.get("term_months"))
        for item in result["results"]:
            item["matched_range"] = range_evidence(item, objective.get("amount"))
        return result

    def publish():
        callback = getattr(progress, "publish", None)
        if callback:
            callback(snapshot())

    if progress:
        progress("Buscando fuentes de crédito", "INVESTIGATING")
    search_seconds = min(45, market_seconds())
    search_requests = search_budget()
    primary_end = monotonic()
    market = await research_market(objective, seconds=search_seconds * .7,
                                   max_requests=max(1, search_requests * 2 // 3), report=progress)
    search_spent = monotonic() - primary_end
    leads = market["leads"]

    async def refine():
        nonlocal leads, search_spent
        requests = search_requests - market.get("search_requests", search_requests)
        seconds = min(search_seconds - search_spent, deadline - monotonic())
        if requests <= 0 or seconds < 2 or market.get("search_errors", {}).get("SEARCH_NOT_CONFIGURED"):
            return
        started = monotonic()
        followup = await research_market(objective, seconds=seconds, max_requests=requests,
                                        report=progress, refinement=True)
        search_spent += monotonic() - started
        known = {(item["url"], item.get("excerpt", "")) for item in leads}
        leads += [item for item in followup["leads"] if (item["url"], item.get("excerpt", "")) not in known]
        for key in ("search_requests", "search_failures"):
            market[key] = market.get(key, 0) + followup.get(key, 0)
        market["domains_discovered"] = len({item.get("host") for item in leads if item.get("host")})
        market["search_errors"] = dict(Counter(market.get("search_errors", {}))
                                       + Counter(followup.get("search_errors", {})))
        market["refinement_stop_reason"] = followup.get("stop_reason")

    async def scan(bank, url):
        if progress:
            progress(bank, "INVESTIGATING")
        item = await inspect(url, objective)
        item["bank"] = bank
        visited.append(item)
        if item["status"] != "ERROR":
            results[:] = [row for row in results if row["url"] != url]
            results.append(item)
            await asyncio.to_thread(catalog.save, item)
        elif not any(row["url"] == url for row in results):
            results.append(item)
        if progress:
            progress(bank, "REVIEWED" if item["status"] != "ERROR" else "UNAVAILABLE")
        publish()

    entries, rejections = plan_candidates(leads, objective)
    if not entries:
        await refine()
        entries, rejections = plan_candidates(leads, objective)
    if not entries:
        fallback_reason = "NO_ELIGIBLE_REFERENCES" if leads else market.get("stop_reason", "NO_REFERENCES")
        stop_reason = "DIRECTORY_FALLBACK"
        entries = list(dict.fromkeys(list(ENTITIES.values()) + list(BANKS.items())))
    eligible_urls = {url for _, url in entries}
    results[:] = [item for item in results if item["url"] in eligible_urls]
    publish()
    limit = max(8, search_budget() * 2)
    if len(entries) > limit and stop_reason != "DIRECTORY_FALLBACK":
        stop_reason = "PAGE_BUDGET"
    try:
        if progress:
            progress("Investigando productos y requisitos", "INVESTIGATING")
        async with asyncio.timeout(max(0.01, deadline - monotonic())):
            async def scan_entries(batch):
                for offset in range(0, len(batch), 2):
                    await asyncio.gather(*(scan(bank, url) for bank, url in batch[offset:offset + 2]))

            await scan_entries(entries[:limit])
            if not fallback_reason and len(visited) < limit and snapshot()["mode"] != "discovery":
                await refine()
                alternatives, rejections = plan_candidates(leads, objective)
                considered = {url for _, url in entries}
                counts = Counter(target(item["url"])[0].removeprefix("www.") for item in visited)
                pending = []
                for bank, url in alternatives:
                    if url not in considered and counts[bank] < 3:
                        pending.append((bank, url))
                        counts[bank] += 1
                await scan_entries(pending[:limit - len(visited)])
    except TimeoutError:
        stop_reason = "TIME_LIMIT"
    if progress:
        progress("Preparando resultados", "INVESTIGATING")
    has_evidence = snapshot()["mode"] == "discovery"
    completion = ("BUDGET_EXHAUSTED" if stop_reason in {"TIME_LIMIT", "PAGE_BUDGET"} else
                  "USER_ACTION_REQUIRED" if not has_evidence and any(
                      item["navigation"]["stop_reason"] == "USER_ACTION_REQUIRED" for item in visited) else
                  "SERVICE_UNAVAILABLE" if visited and all(item["navigation"]["stop_reason"] in {
                      "BROWSER_LAUNCH_FAILED", "BROWSER_SANDBOX_FAILED"} for item in visited) else
                  "NAVIGATION_DEGRADED" if not any(item["status"] != "ERROR" for item in visited) else
                  "INSUFFICIENT_SOURCES" if not has_evidence else
                  "PARTIAL" if any(item["status"] == "ERROR" or item["navigation"].get("errors")
                                   for item in visited) else "COMPLETED")
    result = snapshot()
    result["candidate_requirements"] = await summarize(results)
    logger.info("credit_research status=%s stop=%s fallback=%s references=%d rejections=%s search_errors=%s "
                "domains=%d pages=%d forms=%d model_calls=%d elapsed_ms=%d",
                completion, stop_reason, fallback_reason, len(leads), rejections, market.get("search_errors", {}),
                result["browser_metrics"]["domains_visited"], result["browser_metrics"]["pages_inspected"],
                result["browser_metrics"]["forms_found"], result["browser_metrics"]["model_calls"],
                round((monotonic() - started) * 1000))
    return result


async def discover(progress=None, objective=None):
    if _discovery_lock.locked():
        return {"mode": "busy", "results": [], "candidate_requirements": [], "offers_verified": 0,
                "message": "Hay una investigación en curso. Intenta nuevamente."}
    async with _discovery_lock:
        return await _discover(progress, objective)
