"""Bounded context selected by Spring for the active task."""
from contextvars import ContextVar
from datetime import datetime, timezone

from .guardrails import public_citation
from .institution_domains import site_key

current_memory = ContextVar("agent_memory", default=None)


def fresh_public_item(item):
    try:
        return datetime.fromisoformat(item["memory_expires_at"]) > datetime.now(timezone.utc)
    except (KeyError, TypeError, ValueError):
        return False


def credit_knowledge(context):
    """Convert only the structured, observed product facts into read-only evidence."""
    facts = {}
    reverify = set()
    for entry in (context or {}).get("publicKnowledge", [])[:6]:
        if entry.get("kind") != "PRODUCT_TERMS":
            continue
        try:
            url = public_citation(entry.get("sourceUrl"))
        except ValueError:
            continue
        item = {"url": url, "status": "CHANNEL_REVIEW_REQUIRED", "fields": [], "observed_forms": [],
                "observed_at": entry.get("verifiedAt"), "memory_expires_at": entry.get("expiresAt"),
                "memory_reused": True, "cached": True, "bank": site_key(url.split("/")[2]),
                "public_evidence": []}
        if entry.get("verification") != "PUBLICLY_OBSERVED" or not fresh_public_item(item):
            reverify.add(url)
            continue
        content = entry.get("content", {})
        item["observed_products"] = [url] if content.get("product_observed") is True else []
        statements = content.get("statements", {})
        for kind in ("amount", "term", "rate", "fee"):
            values = statements.get(kind, [])
            if len(values) == 1 and isinstance(values[0], str):
                item["public_evidence"].append({"kind": kind, "text": values[0], "source": url})
        if item["public_evidence"]:
            facts[url] = item
    return facts, reverify
