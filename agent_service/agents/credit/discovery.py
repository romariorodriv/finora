"""Public market discovery driven by live search and previously observed public facts."""
import asyncio
from collections import Counter
from copy import deepcopy
import logging
import os
from datetime import datetime, timezone
from time import monotonic

from . import catalog
from .classification import summarize, candidates, EVALUATION_FORMS
from .comparison import summarize_amounts, compare, range_evidence
from .sources import observed_product, provider_key
from .evidence import extract_evidence
from .eligibility import annotate
from .market import plan_candidates, research_market
from ...core.budget import investigation_seconds, market_seconds, search_budget
from ...core.guardrails import public_citation, target
from ...core.memory import credit_knowledge, current_memory, fresh_public_item
from ...core.research import ResearchPlan, UsageBudget, current_budget, current_research
from ...tools.browser import redact, shared_browser

logger = logging.getLogger(__name__)
_discovery_lock = asyncio.Lock()
TRANSIENT_BROWSER_ERRORS = {"BROWSER_LAUNCH_FAILED", "BROWSER_SANDBOX_FAILED"}

async def inspect(url, objective, *, engine=None, previous_urls=()):
    from .autonomous_browser import describe

    result = {"url": url, "status": "ERROR", "fields": [], "observed_forms": [], "public_evidence": []}
    try:
        domain, _ = target(url)
    except ValueError:
        result["navigation"] = {"stop_reason": "DESTINATION_REJECTED", "errors": ["DESTINATION_REJECTED"]}
        return result
    result.update(bank=domain.removeprefix("www."), observed_at=datetime.now(timezone.utc).isoformat())
    def observation_complete(pages):
        # Never infer missing terms or classify an ambiguous form as verified.
        # Only skip a model decision when a product and its own form already
        # have explicit public evidence; no authorization or personal approval.
        for page in pages:
            if page["requires_intervention"]:
                continue
            forms = describe(page["forms"], url)
            verified = {form["source"] for form in forms if form["kind"] in EVALUATION_FORMS
                        and form["verification_status"] == "PUBLIC_PURPOSE_VERIFIED"}
            for document in page["documents"]:
                if document["source"] not in verified or not observed_product(document, forms):
                    continue
                row = {"status": "CHANNEL_REVIEW_REQUIRED", "public_evidence":
                       extract_evidence(document["text"], document["source"])}
                compare({"results": [row]}, objective.get("amount"), objective.get("term_months"))
                dimensions = row["public_comparison"]
                if (dimensions["amount"] == "WITHIN_TEXT_RANGE"
                        and (not objective.get("term_months") or dimensions["term"] == "WITHIN_TEXT_RANGE")):
                    return True
        return False

    scan = await (engine or shared_browser()).explore(
        url, {key: value for key, value in objective.items() if key in {"amount", "term_months", "purpose"}},
        instructions="Find public Peruvian credit product conditions and publicly visible form requirements. Follow safe public product and requirements links; inspect visible evaluation forms before finishing when available. Never enter data or submit. Distinguish lender product pages from comparison articles.",
        model=os.getenv("SARELA_CREDIT_MODEL"),
        previous_urls=previous_urls, observation_complete=observation_complete,
    )
    result["navigation"] = {
        "domains_visited": scan.domains_visited, "pages_inspected": len(scan.pages),
        "page_urls": [page["url"] for page in scan.pages],
        "attempted_urls": scan.attempted_urls,
        "stop_reason": scan.status, "errors": scan.errors,
        "requests": scan.requests, "bytes_received": scan.bytes_received, "elapsed_ms": scan.elapsed_ms,
        "model": scan.model, "diagnostics": scan.diagnostics, "resource_blocks": scan.resource_blocks,
        "blocked_resources": dict(scan.blocked_resources),
        "loaded_resources": dict(scan.loaded_resources),
        "active_contexts": scan.active_contexts, "service_memory_bytes": scan.memory_bytes,
    }
    if not scan.pages:
        return result
    result.update(status="CHANNEL_REVIEW_REQUIRED", observed_at=datetime.now(timezone.utc).isoformat(),
                  observed_products=[])
    for page in scan.pages:
        result["observed_forms"].extend(describe([
            {**form, "requires_intervention": page["requires_intervention"]} for form in page["forms"]
        ], url))
        for form in page["forms"]:
            result["fields"].extend(form["fields"])
        for document in page["documents"]:
            result["public_evidence"].extend(extract_evidence(document["text"], document["source"]))
            if observed_product(document, result["observed_forms"]):
                if document["source"] not in result["observed_products"]:
                    result["observed_products"].append(document["source"])
    result["public_evidence"] = list({
        (row["kind"], row["text"], row["source"]): row for row in result["public_evidence"]
    }.values())[:20]
    result["fields"] = result["fields"][:60]
    result["observed_forms"] = list({
        (form["source"], form["kind"], repr(form["evidence"])): form for form in result["observed_forms"]
    }.values())
    return result


async def _discover(progress=None, objective=None):
    research = current_research.get()
    usage = research if research else UsageBudget()
    token = current_budget.set(usage)
    try:
        return await _run_discovery(progress, objective, usage, research)
    finally:
        current_budget.reset(token)


async def _run_discovery(progress, objective, usage, research=None):
    started = monotonic()
    objective = objective or {}
    time_limit = (research.seconds if research else investigation_seconds()) - 15
    search_requests = research.search_limit if research else search_budget()
    stages = ("discover_sources", "prioritize_products", "inspect_public_evidence", "summarize_evidence")
    plan = ResearchPlan(objective, frozenset(stages), {"product_domains": 3, "credit_channels": 1},
                        ("PUBLIC_WEB", "READ_ONLY", "NO_PERSONAL_DATA"), stages,
                        limits={"seconds": time_limit, "search_calls": search_requests,
                                "provider_calls": usage.calls, "tokens": usage.tokens, "seed_pages": 24})
    saved = deepcopy(research.checkpoint) if research else None
    context = current_memory.get() or {}
    public_facts, reverify = credit_knowledge(context)
    if saved and "result" in saved:
        replay = saved["result"]
        fresh = [item for item in replay["results"] if not item.get("cached")
                 or (item.get("memory_reused") and fresh_public_item(item) and item["url"] not in reverify)]
        if len(fresh) != len(replay["results"]):
            replay["results"] = fresh
            replay["amount_summary"] = summarize_amounts(fresh, objective.get("amount"))
            replay["candidate_requirements"] = await summarize(fresh)
            replay.setdefault("memory_metrics", {})["public_reused"] = sum(bool(item.get("memory_reused")) for item in fresh)
            replay["completion"] = "PARTIAL"
            if not any(evidence_found(item) for item in fresh):
                replay["mode"] = "unavailable"
        return annotate({**replay, "research_usage": usage.snapshot()}, objective.get("amount"), objective.get("term_months"))
    saved = saved or {}
    leads = saved.get("leads", [])
    market = saved.get("market")
    visited = saved.get("visited", [])
    def attempted_urls(item):
        nav = item.get("navigation", {})
        return {item["url"], *nav.get("page_urls", []), *nav.get("attempted_urls", [])}
    inspected_urls = set().union(*(attempted_urls(item) for item in visited))
    skipped_urls = set(saved.get("skipped_urls", []))
    deadline = started + time_limit - (research.elapsed_ms / 1000 if research else 0)
    stop_reason = saved.get("stop_reason", "FINISHED")
    fallback_reason = saved.get("fallback_reason")
    rejections = saved.get("rejections", {})
    entries = saved.get("entries")
    pending = saved.get("pending", [])
    considered = set(saved.get("considered", []))
    cached = []
    for item in saved.get("cached", []):
        if item.get("memory_reused") and fresh_public_item(item) and item["url"] not in reverify:
            cached.append(item)
        elif item.get("memory_reused"):
            reverify.add(item["url"])
            entry = next((entry for entry in entries if entry[1] == item["url"]), None)
            if entry is not None and entry not in pending:
                pending.append(entry)
            if saved["plan"]["stage"] == "summarize_evidence":
                saved["plan"]["stage"] = "inspect_public_evidence"
    cached_urls = {item["url"] for item in cached}
    results = [*cached, *(item for item in visited if item["url"] not in cached_urls)]
    search_spent = saved.get("search_spent", 0)
    completion = "PARTIAL"
    if saved:
        plan.enter(saved["plan"]["stage"])

    def observe():
        plan.observe(
            product_domains=len({provider_key(row["url"]) for row in visited
                                 if any(value["kind"] == "amount" for value in row["public_evidence"])}),
            credit_channels=len({form["source"] for row in visited for form in row["observed_forms"]
                                 if form["kind"] in EVALUATION_FORMS}),
        )

    observe()

    async def checkpoint():
        if research:
            await research.save({"plan": plan.snapshot(), "leads": leads, "market": market,
                                 "skipped_urls": sorted(skipped_urls),
                                 "visited": [item for item in visited
                                             if plan.stage == "summarize_evidence" or
                                             item["navigation"]["stop_reason"] not in TRANSIENT_BROWSER_ERRORS],
                                 "cached": [item for item in results if item.get("cached")],
                                 "entries": entries, "pending": pending, "considered": sorted(considered),
                                 "stop_reason": stop_reason, "fallback_reason": fallback_reason,
                                 "rejections": rejections, "search_spent": search_spent})

    def snapshot():
        available = [item for item in results if not item.get("memory_reused") or fresh_public_item(item)]
        for item in available:
            # Stable public DNS identity, never a guessed legal entity name.
            item.pop("directory", None)
            item["bank"] = provider_key(item["url"]) or item["bank"]
        reports = [item["navigation"] for item in visited]
        result = compare({
            "research_plan": {**plan.snapshot(), "mode": "OPEN_MARKET", "directory_fallback": False,
                              "fallback_reason": fallback_reason, "candidate_rejections": rejections},
            "research_usage": usage.snapshot(),
            "memory_metrics": {
                "historical_candidates": len(context.get("candidates", [])),
                "related_task": bool(context.get("relatedTask")),
                "context_bytes": context.get("payloadBytes", 0),
                "retrieval_ms": context.get("recovery_ms", 0),
                "public_reused": sum(bool(item.get("memory_reused")) for item in available),
                "requires_reverification": len(reverify),
                "model_context_tokens_from_memory": 0,
            },
            "completion": completion,
            "market_leads": [{**lead, "url": "" if lead.get("destination_status") else lead["url"],
                              "title": redact(lead.get("title", "")), "excerpt": redact(lead.get("excerpt", ""))}
                             for lead in leads],
            "market_metrics": {key: value for key, value in market.items() if key != "leads"},
            "browser_metrics": {
                "references_discovered": len(leads),
                "unique_urls_attempted": len(inspected_urls),
                "duplicate_seed_urls_skipped": len(skipped_urls),
                "domains_visited": len({target(item["url"])[0] for item in visited
                                        if item["navigation"].get("domains_visited")}),
                "pages_inspected": sum(report.get("pages_inspected", 0) for report in reports),
                "loaded_resources": dict(sum((Counter(report.get("loaded_resources", {}))
                                              for report in reports), Counter())),
                "blocked_resources": dict(sum((Counter(report.get("blocked_resources", {}))
                                               for report in reports), Counter())),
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
            "requested_amount": objective.get("amount"),
            "requested_term_months": objective.get("term_months"),
            "amount_summary": summarize_amounts(available, objective.get("amount")),
            "candidate_requirements": sorted({field for item in available if item["status"] != "ERROR" for field in candidates(item)}),
            "offers_verified": 0,
            "mode": "discovery" if any(evidence_found(item) for item in
                                       [*visited, *(item for item in available if item.get("memory_reused"))])
                    else "unavailable",
            "results": available,
            "message": "Condiciones públicas; ninguna entidad evaluó tu solicitud.",
        }, objective.get("amount"), objective.get("term_months"))
        for item in result["results"]:
            item["matched_range"] = range_evidence(item, objective.get("amount"))
        return annotate(result, objective.get("amount"), objective.get("term_months"))

    def publish():
        callback = getattr(progress, "publish", None)
        if callback:
            callback(snapshot())

    search_seconds = min(45, research.market_seconds if research else market_seconds())

    def redact_leads(rows):
        if research:
            for row in rows:
                try:
                    row["url"] = public_citation(row["url"])
                except ValueError as exc:
                    row["url"] = ""
                    row["destination_status"] = ("UNSUPPORTED_QUERY" if str(exc) == "UNSUPPORTED_QUERY"
                                                 else "DESTINATION_REJECTED")
                for key in ("title", "excerpt"):
                    row[key] = redact(row.get(key, ""))
        return rows

    def search_remaining():
        used = (market or {}).get("search_requests", 0)
        return max(0, search_requests - max(used, research.searches if research else 0))

    if market is None:
        if progress:
            progress("Buscando fuentes de crédito", "INVESTIGATING")
        plan.enter("discover_sources")
        begin_search = monotonic()
        market = await research_market(plan.objective, seconds=max(0, min(search_seconds * .55, deadline - begin_search)),
                                       max_requests=min(2, search_remaining()), report=progress, yield_candidates=True)
        search_spent = monotonic() - begin_search
        market["elapsed_before_navigation_ms"] = round(search_spent * 1000)
        leads = redact_leads(market.pop("leads"))
        await checkpoint()

    async def refine():
        nonlocal leads, search_spent
        requests = search_remaining()
        seconds = min(search_seconds - search_spent, deadline - monotonic())
        if requests <= 0 or seconds < 2 or market.get("stop_reason") in {
            "SEARCH_NOT_CONFIGURED", "AI_BUDGET_EXHAUSTED",
        } or market.get("refinement_stop_reason") not in {None, "READY_TO_NAVIGATE"}:
            return False
        plan.enter("discover_sources")
        started = monotonic()
        followup = await research_market(objective, seconds=seconds, max_requests=requests,
                                        report=progress, refinement=True, prior_leads=leads, yield_candidates=True,
                                        prior_queries=[row["id"] for row in market.get("queries", [])], gaps=plan.gaps)
        search_spent += monotonic() - started
        known = {(item["url"], item.get("excerpt", "")) for item in leads}
        leads += [item for item in redact_leads(followup["leads"])
                  if (item["url"], item.get("excerpt", "")) not in known]
        for key in ("search_requests", "search_failures"):
            market[key] = market.get(key, 0) + followup.get(key, 0)
        market["domains_discovered"] = len({item.get("host") for item in leads if item.get("host")})
        market["search_errors"] = dict(Counter(market.get("search_errors", {}))
                                       + Counter(followup.get("search_errors", {})))
        market["refinement_stop_reason"] = followup.get("stop_reason")
        market["queries"] = market.get("queries", []) + followup.get("queries", [])
        return followup.get("search_requests", 0) > 0

    async def scan(bank, url):
        if progress:
            progress(bank, "INVESTIGATING")
        item = await asyncio.wait_for(inspect(url, objective, previous_urls=frozenset(inspected_urls)), max(0, deadline - monotonic()))
        item["bank"] = bank
        visited.append(item)
        inspected_urls.update(attempted_urls(item))
        observe()
        if item["status"] != "ERROR":
            results[:] = [row for row in results if row["url"] != url]
            results.append(item)
        elif not any(row["url"] == url for row in results):
            results.append(item)
        if progress:
            progress(bank, "REVIEWED" if item["status"] != "ERROR" else "UNAVAILABLE")
        if item["navigation"]["stop_reason"] not in TRANSIENT_BROWSER_ERRORS:
            pending[:] = [entry for entry in pending if entry[1] != url]
            await checkpoint()
        if not research and item["status"] != "ERROR":
            await asyncio.to_thread(catalog.save, item)
        publish()

    limit = plan.limits["seed_pages"]
    if entries is None:
        entries, rejections = plan_candidates(leads, objective)
        if not entries:
            await refine()
            entries, rejections = plan_candidates(leads, objective)
        if not entries:
            fallback_reason = "NO_ELIGIBLE_REFERENCES" if leads else market.get("stop_reason", "NO_REFERENCES")
            stop_reason = "NO_DISCOVERED_SOURCES"
        if research:
            entries.extend(related_public_sources(context, objective.get("purpose", "general"), entries))
            if entries and stop_reason == "NO_DISCOVERED_SOURCES":
                stop_reason = "MEMORY_SOURCES"
        considered = {url for _, url in entries}
        if monotonic() < deadline:
            if research:
                # Keep the first target live and reuse at most two exact, fresh citations.
                for _, url in entries[1:limit]:
                    item = public_facts.get(url)
                    # A cached amount alone cannot answer a term-specific comparison.
                    if objective.get("term_months") and item:
                        kinds = {e["kind"] for e in item["public_evidence"]}
                        if not {"amount", "term"}.issubset(kinds) or not item.get("observed_products"):
                            continue
                    if item and fresh_public_item(item) and len(results) < 2:
                        results.append(deepcopy(item))
            else:
                results = [item for item in await asyncio.to_thread(catalog.load) if item["url"] in considered]
        pending = list(entries[:limit])
        reused_urls = {item["url"] for item in results if item.get("memory_reused")}
        pending = [entry for entry in pending if entry[1] not in reused_urls]
        if len(entries) > limit and not fallback_reason:
            stop_reason = "PAGE_BUDGET"
        plan.enter("prioritize_products")
        await checkpoint()
    publish()

    async def scan_pending(batch):
        plan.enter("inspect_public_evidence")
        queue = list(batch)
        while queue and plan.gaps:
            primary = queue.pop(0)
            host = provider_key(primary[1])
            partner = next((index for index, (_, url) in enumerate(queue)
                            if provider_key(url) != host), None)
            wave = [primary] if partner is None else [primary, queue.pop(partner)]
            tasks = []
            for bank, url in wave:
                if url in inspected_urls:
                    skipped_urls.add(url)
                    pending[:] = [entry for entry in pending if entry[1] != url]
                else:
                    tasks.append(asyncio.create_task(scan(bank, url)))
            if not tasks:
                await checkpoint()
            try:
                await asyncio.gather(*tasks)
            finally:
                for task in tasks:
                    if not task.done():
                        task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)

    try:
        if plan.stage != "summarize_evidence":
            if deadline <= monotonic():
                raise TimeoutError
            if progress:
                progress("Investigando productos y requisitos", "INVESTIGATING")
            await scan_pending(pending)
            while not fallback_reason and len(visited) < limit and plan.gaps:
                refined = await refine()
                if not refined:
                    break
                plan.enter("prioritize_products")
                alternatives, rejections = plan_candidates(leads, objective)
                counts = Counter(provider_key(item["url"]) for item in visited)
                new_entries = []
                for bank, url in alternatives:
                    if url not in considered and counts[provider_key(url)] < 3:
                        new_entries.append((bank, url))
                        counts[provider_key(url)] += 1
                considered.update(url for _, url in new_entries)
                batch = new_entries[:limit - len(visited)]
                pending.extend(batch)
                await checkpoint()
                await scan_pending(batch)
    except TimeoutError:
        stop_reason = "TIME_LIMIT"
    if progress:
        progress("Preparando resultados", "INVESTIGATING")
    plan.enter("summarize_evidence")
    if not plan.gaps and stop_reason in {"FINISHED", "PAGE_BUDGET"}:
        stop_reason = "EVIDENCE_SUFFICIENT"
    has_evidence = snapshot()["mode"] == "discovery"
    if (stop_reason == "FINISHED" and plan.gaps and any(
            item["navigation"]["stop_reason"] == "AI_BUDGET_EXHAUSTED" for item in visited)):
        stop_reason = "AI_BUDGET_EXHAUSTED"
    completion = ("BUDGET_EXHAUSTED" if stop_reason in {"TIME_LIMIT", "PAGE_BUDGET", "AI_BUDGET_EXHAUSTED"} else
                  "USER_ACTION_REQUIRED" if not has_evidence and any(
                      item["navigation"]["stop_reason"] == "USER_ACTION_REQUIRED" for item in visited) else
                  "SERVICE_UNAVAILABLE" if visited and all(item["navigation"]["stop_reason"] in TRANSIENT_BROWSER_ERRORS
                                                           for item in visited) else
                  "INSUFFICIENT_SOURCES" if not visited else
                  "NAVIGATION_DEGRADED" if not any(item["status"] != "ERROR" for item in visited) else
                  "INSUFFICIENT_SOURCES" if not has_evidence else
                  "PARTIAL" if plan.gaps or any(item["status"] == "ERROR" or item["navigation"].get("errors")
                                   for item in visited) else "COMPLETED")
    if completion != "SERVICE_UNAVAILABLE":
        await checkpoint()
    result = snapshot()
    result["candidate_requirements"] = await summarize(result["results"])
    if research and completion != "SERVICE_UNAVAILABLE":
        await research.save({"plan": plan.snapshot(), "result": result})
    logger.info("credit_research id=%s status=%s stop=%s fallback=%s references=%d rejections=%s search_errors=%s "
                "domains=%d pages=%d forms=%d model_calls=%d elapsed_ms=%d elapsed_before_navigation_ms=%d usage=%s",
                usage.id, completion, stop_reason, fallback_reason, len(leads), rejections, market.get("search_errors", {}),
                result["browser_metrics"]["domains_visited"], result["browser_metrics"]["pages_inspected"],
                result["browser_metrics"]["forms_found"], result["browser_metrics"]["model_calls"],
                round((monotonic() - started) * 1000), market["elapsed_before_navigation_ms"], result["research_usage"])
    return result


def evidence_found(item):
    return item.get("public_evidence") or any(
        form["kind"] in EVALUATION_FORMS for form in item.get("observed_forms", []))


def related_public_sources(context, purpose, entries):
    known = {url for _, url in entries}
    by_host = Counter(provider_key(url) for url in known)
    related = []
    for entry in context.get("publicKnowledge", [])[:6]:
        if entry.get("kind") != "PRODUCT_TERMS" or entry.get("topic") not in {purpose, "general"}:
            continue
        try:
            url = public_citation(entry.get("sourceUrl"))
        except ValueError:
            continue
        host = provider_key(url)
        if host and url not in known and by_host[host] < 3:
            related.append((host, url))
            known.add(url)
            by_host[host] += 1
        if len(related) >= 2:
            break
    return related


async def discover(progress=None, objective=None):
    if _discovery_lock.locked():
        return {"mode": "busy", "results": [], "candidate_requirements": [], "offers_verified": 0,
                "message": "Hay una investigación en curso. Intenta nuevamente."}
    async with _discovery_lock:
        return await _discover(progress, objective)
