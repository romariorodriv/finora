"""Bounded public reference memory; never pass user history or cached text to tools."""
from contextvars import ContextVar
from datetime import datetime, timezone
import re
from urllib.parse import urlsplit

from .institution_domains import site_key
from .public_memory import canonical, same_site_urls, PATTERNS, ROUTE_STOPS, form_shape

current_memory = ContextVar("agent_memory", default=None)


def fresh_public_item(item):
    try:
        now = datetime.now(timezone.utc)
        observed = datetime.fromisoformat(item["observed_at"])
        return observed <= now < datetime.fromisoformat(item["memory_expires_at"])
    except (KeyError, TypeError, ValueError):
        return False


def public_entries(context, purpose=None):
    for entry in (context or {}).get("publicKnowledge", [])[:32]:
        if not isinstance(entry, dict):
            continue
        if purpose and entry.get("topic", "general") not in {purpose, "general"}:
            continue
        url = canonical(entry.get("sourceUrl"))
        content = entry.get("content")
        if not url or not isinstance(content, dict):
            continue
        at, expiry = entry.get("verifiedAt"), entry.get("expiresAt")
        fresh = entry.get("verification") == "PUBLICLY_OBSERVED" and fresh_public_item(
            {"observed_at": at, "memory_expires_at": expiry})
        yield entry, url, content, fresh


def credit_knowledge(context, purpose=None):
    """Convert structured, attributed terms to read-only evidence before market search."""
    facts, reverify = {}, set()
    for entry, url, content, fresh in public_entries(context, purpose):
        if entry.get("kind") != "PRODUCT_TERMS":
            continue
        if not fresh or (content.get("product_observed") is True and content.get("evidence_schema") != 2):
            reverify.add(url)
            continue
        item = {"url": url, "status": "CHANNEL_REVIEW_REQUIRED", "fields": [], "observed_forms": [],
                "observed_at": entry.get("verifiedAt"), "memory_expires_at": entry.get("expiresAt"),
                "memory_reused": True, "cached": True, "bank": site_key(urlsplit(url).hostname),
                "public_evidence": []}
        item["observed_products"] = [url] if content.get("product_observed") is True else []
        statements = content.get("statements", {})
        if not isinstance(statements, dict):
            continue
        for kind, pattern in PATTERNS.items():
            values = statements.get(kind, [])
            if (isinstance(values, list) and len(values) == 1 and isinstance(values[0], str)
                    and len(values[0]) <= 120 and re.fullmatch(pattern, values[0], re.I)):
                item["public_evidence"].append({"kind": kind, "text": values[0], "source": url})
        if item["public_evidence"]:
            facts[url] = item
    return facts, reverify


def navigation_knowledge(context, purpose=None):
    """Form shapes are hints, not live forms. A route's status never grants access."""
    forms, routes = {}, {}
    for entry, url, content, fresh in public_entries(context, purpose):
        if entry.get("kind") == "FORM":
            shapes = content.get("forms", [])
            if isinstance(shapes, list):
                safe = []
                for shape in shapes[:4]:
                    if isinstance(shape, dict) and (value := form_shape({
                            **shape, "verification_status": "PUBLIC_PURPOSE_VERIFIED", "requires_intervention": False})):
                        safe.append(value)
                if safe:
                    forms[url] = {"forms": safe, "fresh": fresh, "observed_at": entry.get("verifiedAt")}
        elif entry.get("kind") == "ROUTE" and content.get("stop_reason") in ROUTE_STOPS:
            pages = content.get("pages", [])
            if not isinstance(pages, list):
                continue
            routes[url] = {"stop_reason": content["stop_reason"], "fresh": fresh,
                           "pages": sorted({page for raw in pages[:8] if (page := canonical(raw)) and same_site_urls(url,page)}),
                           "observed_at": entry.get("verifiedAt")}
    return forms, routes
