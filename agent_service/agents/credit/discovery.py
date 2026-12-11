"""Public market discovery driven by search, with directory fallback."""
import asyncio
import logging
import os
from datetime import datetime, timezone
from time import monotonic

from . import catalog
from .classification import summarize, candidates
from .comparison import summarize_amounts, compare, range_evidence
from .directory import identity, ENTITIES
from .evidence import extract_evidence
from .market import research_market
from ...core.budget import investigation_seconds, search_budget
from ...core.guardrails import target
from ...tools.browser import shared_browser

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
    )
    result["navigation"] = {
        "domains_visited": scan.domains_visited, "pages_inspected": len(scan.pages),
        "stop_reason": scan.status, "errors": scan.errors,
        "requests": scan.requests, "bytes_received": scan.bytes_received, "elapsed_ms": scan.elapsed_ms,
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
    objective = objective or {}
    results = await asyncio.to_thread(catalog.load)
    leads = []
    market = {}
    visited = []
    deadline = monotonic() + investigation_seconds() - 15
    stop_reason = "FINISHED"

    def snapshot():
        for item in results:
            item["directory"] = identity(item["url"])
            if item["directory"]:
                item["bank"] = item["directory"]["name"]
        reports = [item["navigation"] for item in visited]
        result = compare({
            "research_plan": {"mode": "OPEN_MARKET", "directory_fallback": stop_reason == "DIRECTORY_FALLBACK"},
            "market_leads": leads,
            "market_metrics": {key: value for key, value in market.items() if key != "leads"},
            "browser_metrics": {
                "references_discovered": len(leads),
                "domains_visited": len({target(item["url"])[0] for item in visited
                                        if item["navigation"].get("domains_visited")}),
                "pages_inspected": sum(report.get("pages_inspected", 0) for report in reports),
                "forms_found": sum(len(item["observed_forms"]) for item in visited),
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
            "mode": "discovery" if leads or any(item["status"] != "ERROR" for item in results) else "unavailable",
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

    market = await research_market(objective, seconds=min(45, max(10, investigation_seconds() - 45)), report=progress)
    leads = market["leads"]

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

    seeds = {}
    for lead in leads:
        if lead.get("host"):
            try:
                target(lead["url"])
            except ValueError:
                continue
            seeds.setdefault(lead["host"], lead["url"])
    entries = list(seeds.items())
    if not entries:
        stop_reason = "DIRECTORY_FALLBACK"
        entries = list(dict.fromkeys(list(ENTITIES.values()) + list(BANKS.items())))
    eligible_hosts = {target(url)[0].removeprefix("www.") for _, url in entries}
    results[:] = [item for item in results if _host_in(item["url"], eligible_hosts)]
    publish()
    limit = max(8, search_budget() * 2)
    if len(entries) > limit and stop_reason != "DIRECTORY_FALLBACK":
        stop_reason = "PAGE_BUDGET"
    try:
        async with asyncio.timeout(max(0.01, deadline - monotonic())):
            for offset in range(0, min(len(entries), limit), 2):
                await asyncio.gather(*(scan(bank, url) for bank, url in entries[offset:min(offset + 2, limit)]))
    except TimeoutError:
        stop_reason = "TIME_LIMIT"
    result = snapshot()
    result["candidate_requirements"] = await summarize(results)
    return result


def _host_in(url, hosts):
    try:
        return target(url)[0].removeprefix("www.") in hosts
    except ValueError:
        return False


async def discover(progress=None, objective=None):
    if _discovery_lock.locked():
        return {"mode": "busy", "results": [], "candidate_requirements": [], "offers_verified": 0,
                "message": "Hay una investigación en curso. Intenta nuevamente."}
    async with _discovery_lock:
        return await _discover(progress, objective)
