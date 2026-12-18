"""Shared schema for public knowledge. No identifiers, form values or free-text routes."""
import re
from urllib.parse import urlsplit

from .guardrails import target
from .institution_domains import same_public_site

PRIVATE = re.compile(r"(?:^|/)(?:login|signin|auth|otp|session|token|account|mi-cuenta|callback|profile|perfil|usuario|private|privado)(?:[./_-]|$)|[0-9]{7,}|(?:^|/)[a-z0-9_-]{40,}(?:/|$)", re.I)
FIELDS = frozenset({"document_type", "dni", "email", "phone", "name", "birth_date", "income", "amount", "term", "employment", "tenure"})
FORM_KINDS = frozenset({"CREDIT_PREQUALIFICATION", "CREDIT_EVALUATION", "CREDIT_APPLICATION",
                        "CREDIT_SIMULATOR", "COMPARISON", "CONTACT"})
MONEY=r"(?:S/|PEN) ?(?:[0-9]{1,3}(?:,[0-9]{3}){1,2}|[0-9]{1,8})(?:\.[0-9]{1,2})?"
PATTERNS={
    "amount":rf"(?:(?:desde|(?:montos? )?de) {MONEY}(?: (?:hasta|a) {MONEY})?|hasta {MONEY})\.?",
    "term":r"(?:plazo )?(?:(?:de|desde|entre) [0-9]{1,4} (?:a|hasta|y) |hasta )?[0-9]{1,4} (?:meses|días|semanas|cuotas|años)\.?",
    "rate":r"(?:TCEA|TEA) *:? *[0-9]{1,3}(?:[.,][0-9]{1,4})? ?%\.?",
    "fee":rf"(?:comisión|seguro de desgravamen|gastos administrativos) *:? *{MONEY}\.?",
}

ROUTE_FAILURES = frozenset({"HTTP_FORBIDDEN", "HTTP_AUTH_REQUIRED", "HTTP_NOT_FOUND", "HTTP_RATE_LIMITED",
                            "HTTP_SERVER_ERROR", "DNS_FAILURE", "NAVIGATION_TIMEOUT", "USER_ACTION_REQUIRED"})
ROUTE_STOPS = ROUTE_FAILURES | {"FINISHED", "STEP_LIMIT", "NO_PROGRESS", "TIME_LIMIT", "EVIDENCE_SUFFICIENT",
                               "MODEL_NOT_CONFIGURED", "AI_BUDGET_EXHAUSTED", "MODEL_TIMEOUT", "MODEL_API_ERROR"}


def canonical(url):
    try:
        if not isinstance(url, str) or len(url) > 512:
            return None
        parsed = urlsplit(url)
        if parsed.query or parsed.fragment or not re.fullmatch(r"/[a-zA-Z0-9/._~-]*", parsed.path or "/"):
            return None
        if PRIVATE.search(parsed.path) or any(x in (".", "..") for x in parsed.path.split("/")):
            return None
        host, path = target(url)
        return "https://" + host + path
    except (ValueError, TypeError):
        return None


def same_site_urls(left, right):
    return bool(left and right and same_public_site(urlsplit(left).hostname, urlsplit(right).hostname))


def form_shape(form):
    """Names of field categories only; no labels, text, actions, or entered values."""
    if not isinstance(form, dict) or form.get("kind") not in FORM_KINDS:
        return None
    # Only deterministically recognized public forms. Model suggestions stay advisory.
    if form.get("verification_status") != "PUBLIC_PURPOSE_VERIFIED" or form.get("requires_intervention"):
        return None
    fields = form.get("fields")
    required = form.get("required_fields")
    if not isinstance(fields, list) or not isinstance(required, list):
        return None
    if not all(isinstance(value, str) and value in FIELDS for value in fields + required):
        return None
    if not fields or not set(required) <= set(fields):
        return None
    return {"kind": form["kind"], "fields": sorted(set(fields)), "required_fields": sorted(set(required))}


def product_topic(url):
    path = urlsplit(url).path.lower()
    for name, pattern in (("card","tarjeta|card"),("vehicle","vehicular|automovil"),
                          ("housing","hipotec|vivienda"),("business","negocio|microempresa|capital-de-trabajo"),
                          ("debt","compra-de-deuda|refinanci|consolid"),("personal","personal|consumo")):
        if re.search(pattern, path):
            return name
    return "general"
