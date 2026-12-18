"""Separate public discovery from explicitly reviewed application channels.

Discovery and model outputs cannot register a connector or authorize submission.
The production registry stays empty until an institution's channel and response
contract have been verified and an operator has enabled that implementation.
"""
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from decimal import Decimal, InvalidOperation
import hashlib
import json
import re

from .application import host
from .application_executor import Connector, ALLOWED_FIELDS
from .sources import provider_key
from ...core.guardrails import target
from ...core.institution_domains import same_public_site


@dataclass(frozen=True)
class ReviewedChannel:
    connector: Connector
    product_source: str
    revision: str
    privacy_url: str
    web_page: str | None = None
    web_endpoint: str | None = None


REVIEWED_CHANNELS: dict[str, ReviewedChannel] = {}


def objective_scope(job):
    objective = job.get("objective") or {}
    try:
        amount = Decimal(str(objective["amount"]))
        term = objective["term_months"]
        if (not amount.is_finite() or not 0 < amount <= 1000000
                or amount != amount.quantize(Decimal("0.01"))
                or type(term) is not int or not 1 <= term <= 120
                or objective.get("purpose", "personal") != "personal"):
            return None
        return {"amount": format(amount, ".2f"), "term_months": term, "purpose": "personal"}
    except (KeyError, TypeError, ValueError, InvalidOperation):
        return None


def _recent(value):
    try:
        observed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        age = datetime.now(timezone.utc) - observed
        return timedelta(0) <= age <= timedelta(hours=24)
    except (AttributeError, TypeError, ValueError):
        return False


def _item_results(job, provider, channel=None):
    key = provider_key(channel.product_source) if channel else provider
    return [item for item in (job.get("result") or {}).get("results", [])
            if key and provider_key(item.get("url", "")) == key
            and (channel is None or (item.get("public_screening") or {}).get("product_source") == channel.product_source)]


def _valid_channel(provider, channel):
    # Explicit operator-reviewed exact URLs are the trust boundary, not the
    # discovery model or a static directory. A common site is only a sanity check.
    c = channel.connector
    try:
        target(channel.product_source)
    except ValueError:
        return False
    return (bool(provider_key(channel.product_source))
            and c.provider == provider and c.action in {"CONSULT", "APPLY"}
            and c.fields <= ALLOWED_FIELDS
            and same_public_site(host(channel.privacy_url), host(channel.product_source))
            and re.fullmatch(r"[a-zA-Z0-9._-]{1,80}", channel.revision))


def _scope(job, provider, channel):
    c = channel.connector
    scope = {"job_id": job["id"], "provider": provider, "action": c.action,
             "objective": objective_scope(job), "fields": sorted(c.fields),
             "product_source": channel.product_source, "privacy_url": channel.privacy_url,
             "revision": channel.revision}
    if channel.web_page:
        scope.update(web_page=channel.web_page, web_endpoint=channel.web_endpoint)
    scope["scope_id"] = hashlib.sha256(json.dumps(scope, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return scope


def eligible(job, registry=None):
    """Only fresh, attributed, compatible products and reviewed channels."""
    registry = REVIEWED_CHANNELS if registry is None else registry
    objective = objective_scope(job)
    result = job.get("result") or {}
    if job.get("state") != "COMPLETED" or not objective:
        return {}
    try:
        if (Decimal(str(result.get("requested_amount"))) != Decimal(objective["amount"])
                or type(result.get("requested_term_months")) is not int
                or result["requested_term_months"] != objective["term_months"]):
            return {}
    except (InvalidOperation, ValueError, TypeError):
        return {}
    channels = {}
    for provider, channel in registry.items():
        if not _valid_channel(provider, channel):
            continue
        items = _item_results(job, provider, channel)
        if any((item.get("public_screening") or {}).get("status") == "INCOMPATIBLE_OBJECTIVE" for item in items):
            continue
        if any(item.get("status") != "ERROR" and not item.get("cached") and not item.get("memory_reused")
               and _recent(item.get("observed_at"))
               and (screen := item.get("public_screening") or {}).get("status") in (
                   {"COMPATIBLE_OBJECTIVE", "PENDING"} if channel.web_page and channel.connector.action == "CONSULT"
                   else {"COMPATIBLE_OBJECTIVE"})
               and screen.get("product_source") == channel.product_source for item in items):
            channels[provider] = channel
    return channels


def enrich(job, plan, registry=None):
    """Public display states; neither a form nor a compatible amount is approval."""
    reviewed = {} if registry is None else registry
    ready = eligible(job, reviewed)
    scopes = []
    for row in plan.get("entities", []):
        public_key = row["provider"]
        # A configured label can be displayed only for its one reviewed site.
        matches = [(name, channel) for name, channel in reviewed.items()
                   if _valid_channel(name, channel) and provider_key(channel.product_source) == public_key]
        provider, channel = matches[0] if len(matches) == 1 else (public_key, None)
        items = _item_results(job, provider, channel) if channel else _item_results(job, public_key)
        if channel:
            row["provider"] = provider
        screens = [(item.get("public_screening") or {}).get("status") for item in items]
        blocked = row.get("status") == "USER_ACTION_REQUIRED" or any(
            form.get("requires_intervention") for form in row.get("forms", [])
            if form.get("kind") in {"CREDIT_APPLICATION", "CREDIT_PREQUALIFICATION", "CREDIT_EVALUATION"})
        row["official_product"] = channel.product_source if channel else None
        if "INCOMPATIBLE_OBJECTIVE" in screens:
            state, message = "NOT_COMPATIBLE", "El producto publicado no coincide con tu objetivo."
        elif provider in ready:
            scope = _scope(job, provider, ready[provider])
            scopes.append(scope)
            state, message = "READY_FOR_CONSENT", ("Consulta revisada. La entidad determinará si existe una oferta; el monto y plazo no están confirmados."
                if ready[provider].web_page and "COMPATIBLE_OBJECTIVE" not in screens
                else "Canal revisado. Puedes autorizar esta evaluación.")
        elif blocked:
            state, message = "USER_ACTION_REQUIRED", "La entidad requiere intervención personal."
        elif row.get("status") == "CHANNEL_NOT_INSPECTED":
            state, message = "CHANNEL_NOT_INSPECTED", "Fuente descubierta; no se inspeccionó en esta investigación."
        elif row.get("status") in {"CHANNEL_UNAVAILABLE", "FORM_NOT_FOUND"}:
            state, message = "CHANNEL_UNAVAILABLE", "No se pudo confirmar un canal de evaluación."
        elif any(form.get("verification_status") == "PUBLIC_PURPOSE_VERIFIED"
                 and form.get("kind") in {"CREDIT_PREQUALIFICATION", "CREDIT_EVALUATION", "CREDIT_APPLICATION"}
                 and not form.get("requires_intervention") and provider_key(form.get("source", "")) == public_key
                 for form in row.get("forms", [])):
            state, message = "FORM_DISCOVERED", "Encontré un formulario público de crédito. Verifica la identidad del sitio antes de compartir datos; el envío automatizado no está validado."
        elif "COMPATIBLE_OBJECTIVE" not in screens:
            state, message = "OBJECTIVE_UNVERIFIED", "Falta verificar el producto, monto o plazo."
        else:
            state, message = "MANUAL_ONLY", "No existe un canal de envío automatizado validado."
        row.update(execution_status=state, execution_message=message)
    plan.update(ready_count=len(scopes), scopes=scopes,
                execution_enabled=bool(scopes),
                submitted_count=0, confirmed_count=0)
    return plan


def consent_scope(job, provider, registry=None):
    channel = eligible(job, registry).get(provider)
    if channel is None:
        raise ValueError("No reviewed channel available")
    return _scope(job, provider, channel), channel
