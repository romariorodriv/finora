import asyncio
import logging
import os
from urllib.parse import urlsplit, urlunsplit

from playwright.async_api import async_playwright, Error, TimeoutError

from .classification import summarize
from .evidence import extract_evidence
from .planning import plan
from .market import research_market
from ...core.budget import investigation_seconds
from .comparison import summarize_amounts
from datetime import datetime, timezone
from ...tools.browser import explore
from ...core.guardrails import public_request_allowed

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

# Read public field metadata only; never read values or submit forms.
FIELD_SCRIPT = """() => Array.from(document.querySelectorAll('input, select, textarea'))
    .filter(el => !['hidden', 'password', 'submit', 'button', 'reset', 'file'].includes(el.type)
        && el.getClientRects().length > 0)
    .slice(0, 30)
    .map(el => ({
        tag: el.tagName.toLowerCase(),
        type: el.type || '',
        name: (el.name || '').slice(0, 120),
        label: (Array.from(el.labels || []).map(l => l.innerText).join(' ')
            || el.getAttribute('aria-label') || el.placeholder || '').trim().slice(0, 160),
        required: el.required || el.getAttribute('aria-required') === 'true'
    }))"""

def safe_url(url):
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.hostname or "", parts.path, "", ""))


async def inspect(browser, bank, url, objective=None):
    result = {"bank": bank, "status": "ERROR", "url": url,
              "http_status": None, "fields": []}
    context = await browser.new_context(accept_downloads=False, service_workers="block")
    try:
        async def filter_request(route):
            request=route.request
            if public_request_allowed(request.url,url,request.method):
                await route.continue_()
            else:
                await route.abort()
        await context.route("**/*",filter_request)
        page = await context.new_page()
        if hasattr(page,"route_web_socket"):
            await page.route_web_socket("**/*",lambda ws: ws.close())
        response = await page.goto(url, wait_until="domcontentloaded", timeout=18000)
        result["http_status"] = response.status if response else None
        result["final_url"] = safe_url(page.url)
        if not response or response.status >= 400 or not public_request_allowed(page.url,url,"GET"):
            result["error_code"] = "HTTP_ERROR" if response else "NO_RESPONSE"
            return result
        result["title"] = (await page.title())[:160]
        # Give dynamically embedded public forms a short opportunity to render.
        await page.wait_for_timeout(1500)
        result["status"] = "CHANNEL_REVIEW_REQUIRED"
        result["observed_at"] = datetime.now(timezone.utc).isoformat()
        try:
            if urlsplit(page.url).scheme == "https" and urlsplit(page.url).hostname == urlsplit(url).hostname:
                public_text = await asyncio.wait_for(page.evaluate("() => (document.body?.innerText || '').slice(0,60000)"), timeout=2)
                result["public_evidence"] = extract_evidence(public_text, safe_url(page.url))
        except (Error, asyncio.TimeoutError):
            result["inspection_partial"] = True
        for index, frame in enumerate(page.frames[:8]):
            try:
                fields = await asyncio.wait_for(frame.evaluate(FIELD_SCRIPT), timeout=1.5)
                result["fields"].extend(
                    dict(field, frame_index=index) for field in fields
                )
            except (Error, asyncio.TimeoutError):
                result["inspection_partial"] = True
        result["fields"] = result["fields"][:60]
        kinds={e["kind"] for e in result.get("public_evidence",[])}
        if not {"amount","term","rate"}.issubset(kinds) or not result["fields"] or all(f["type"] in ("checkbox","search","range") for f in result["fields"]):
            try:
                extra, state, documents = await asyncio.wait_for(explore(page, url, objective), timeout=13)
                result["fields"] = (result["fields"] + extra)[:60]
                result["tool_status"] = state
                for doc in documents:
                    if public_request_allowed(doc["source"],url,"GET"):
                        result.setdefault("public_evidence",[]).extend(extract_evidence(doc["text"],doc["source"]))
                result["public_evidence"]=result.get("public_evidence",[])[:12]
            except Exception:
                result["inspection_partial"]=True
    except TimeoutError:
        result["status"] = "ERROR"
        result["error_code"] = "NAVIGATION_TIMEOUT"
    except Error as error:
        result["status"] = "ERROR"
        # Keep raw browser exceptions out of API responses and logs.
        result["error_code"] = "BROWSER_ERROR"
        result["error_type"] = type(error).__name__
    finally:
        await context.close()
        logger.info("credit discovery: %s status=%s http=%s fields=%s error=%s",
                    bank, result["status"], result["http_status"],
                    len(result["fields"]), result.get("error_code"))
    return result


async def bounded_inspect(browser, bank, url, objective=None):
    try:
        return await asyncio.wait_for(inspect(browser, bank, url, objective), timeout=38)
    except asyncio.TimeoutError:
        return {"bank": bank, "status": "ERROR", "url": url,
                "error_code": "INSPECTION_TIMEOUT", "fields": []}
    except Error:
        return {"bank": bank, "status": "ERROR", "url": url,
                "error_code": "BROWSER_ERROR", "fields": []}


async def _discover(progress=None, objective=None):
    def report(bank,status):
        if progress:
            progress(bank,status)
    # Search first; use approved local browser only as a fallback.
    market = await research_market(objective or {},report=report)
    leads=market["leads"]
    results=[]
    research_plan={"mode":"OPEN_MARKET","ordered_portals":[]}
    if not leads:
        research_plan=await plan(objective,BANKS) if objective else {"mode":"FALLBACK","ordered_portals":list(BANKS)}
        async def inspect_with_progress(browser,bank,url):
            report(bank,"INVESTIGATING")
            result=await bounded_inspect(browser,bank,url,objective)
            report(bank,"UNAVAILABLE" if result["status"]=="ERROR" else "REVIEWED")
            return result
        for bank in research_plan["ordered_portals"]: report(bank,"PENDING")
        async def fallback():
            async with async_playwright() as p:
                browser=await p.chromium.launch(headless=True)
                try:
                    entries=[(name,BANKS[name]) for name in research_plan["ordered_portals"]]
                    for offset in range(0,len(entries),2):
                        results.extend(await asyncio.gather(*(inspect_with_progress(browser,bank,url) for bank,url in entries[offset:offset+2])))
                finally:
                    await browser.close()
        try:
            await asyncio.wait_for(fallback(),timeout=min(90,investigation_seconds()-35))
        except Exception:
            logger.warning("Credit fallback incomplete")
    requirements = await summarize(results)
    return {
        "research_plan": research_plan,
        "market_leads": leads,
        "market_metrics": {k:v for k,v in market.items() if k!="leads"},
        "amount_summary": summarize_amounts(results, (objective or {}).get("amount")),
        "candidate_requirements": requirements,
        "offers_verified": 0,
        "mode": "discovery" if leads or any(item["status"]!="ERROR" for item in results) else "unavailable",
        "results": results,
        "message": "Investigación pública. Las referencias web no han sido verificadas independientemente. No se enviaron solicitudes ni se evaluaron ofertas."
    }


async def discover(progress=None, objective=None):
    if _discovery_lock.locked():
        return {"mode": "busy", "results": [], "candidate_requirements": [], "offers_verified": 0,
                "message": "Hay una investigación en curso. Intenta nuevamente."}
    async with _discovery_lock:
        return await _discover(progress, objective)
