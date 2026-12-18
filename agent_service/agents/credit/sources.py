"""Open-market source discovery and attributed public product evidence.

A website can claim to offer credit without being a verified lender. Distinguish
technical domain grouping, observed product content and an operator-reviewed
submission destination. None implies regulator verification or approval.
"""
import re
from urllib.parse import urlsplit

from ...core.guardrails import target
from ...core.institution_domains import site_key, same_public_site

_PRODUCT = re.compile(r"cr[eé]dit|pr[eé]stam|financiam|tarjet|microfinanz", re.I)
_REFERENCE = re.compile(r"comparador|compare (?:rates|loans)|comparaci[oó]n de (?:bancos|pr[eé]stamos)|"
                        r"compara (?:cr[eé]ditos|pr[eé]stamos|tasas)|ranking de|mejores (?:bancos|pr[eé]stamos)|c[oó]mo compararlo|comparador de|comparativa de", re.I)
_EDITORIAL = re.compile(r"/(?:blog|noticias|gu[ií]as?|art[ií]culos)(?:/|$)", re.I)
_DIRECT = re.compile(r"solicit[aáe]|simul[aáe]|pre.?calif|pre.?aproba|te ofrecemos|nuestro[s]? (?:cr[eé]dit|pr[eé]stam)|"
                     r"pide tu|obt[eé]n tu|consulta tu|elige tu", re.I)


def provider_key(url):
    try:
        host, _ = target(url)
        return site_key(host) or ""
    except (ValueError, TypeError):
        return ""


def source_kind(url, title="", heading=""):
    try:
        host, path = target(url)
    except (ValueError, TypeError):
        return "OTHER"
    context = " ".join((path, str(title), str(heading)))
    if host == "gob.pe" or host.endswith(".gob.pe"):
        return "PUBLIC_INFORMATION"
    if _REFERENCE.search(context) or re.search(r"/comparar(?:/|$)", path, re.I):
        return "COMPARATOR"
    if _EDITORIAL.search(path):
        return "EDITORIAL"
    if _PRODUCT.search(context):
        return "CREDIT_PRODUCT_CANDIDATE"
    return "OTHER"


def observed_product(document, forms):
    """Only live rendered product context plus direct purpose evidence; no model guesses."""
    source = document.get("source", "")
    title, heading, text = (str(document.get(k, "")) for k in ("title", "heading", "text"))
    if source_kind(source, title, heading) != "CREDIT_PRODUCT_CANDIDATE":
        return False
    if not _PRODUCT.search(title + " " + heading):
        return False
    # Comparison pages can have a credit-product title; require a direct
    # product call to action or a contextual credit form on this exact page.
    if _REFERENCE.search(title + " " + heading) or any(
            form.get("source") == source and form.get("kind") == "COMPARISON" for form in forms):
        return False
    return bool(_DIRECT.search(text[:16000]) or any(
        form.get("source") == source and form.get("verification_status") == "PUBLIC_PURPOSE_VERIFIED"
        for form in forms))


def product_source(item):
    """One observed product URL; do not mix evidence from unrelated pages."""
    origin = item.get("url", "")
    pages = item.get("observed_products", [])
    try:
        root, _ = target(origin)
    except (ValueError, TypeError):
        return None
    if not isinstance(pages, list):
        return None
    candidates = []
    for url in pages[:20]:
        try:
            host, _ = target(url)
        except (ValueError, TypeError):
            continue
        if same_public_site(root, host) and url not in candidates:
            candidates.append(url)
    # Prefer the seed if it is an actual product; otherwise choose a rendered
    # product that has attributed public conditions. Never merge two products.
    def rank(url):
        kinds = {e.get("kind") for e in item.get("public_evidence", []) if e.get("source") == url}
        return ("amount" in kinds and "term" in kinds, url == origin, len(kinds))
    return max(candidates, key=rank) if candidates else None


def linked_form(product, form_source, edges=()):
    """Observed read-only navigation, not a guessed association or identity proof.
    Direct product→form links (including same public-site subdomains) are enough.
    """
    if not product or not form_source:
        return False
    try:
        if not same_public_site(target(product)[0], target(form_source)[0]):
            return False
    except ValueError:
        return False
    if product == form_source:
        return True
    if not isinstance(edges, (list, tuple)):
        return False
    return any(isinstance(edge, dict) and edge.get("from") == product
               and edge.get("to") == form_source for edge in edges[:20])


def consultation_forms(item, product):
    """Live public purpose only; never grants execution or identity verification."""
    from .classification import CONSULTATION_FORMS
    if (item.get("cached") or item.get("memory_reused") or item.get("status") == "ERROR"
            or item.get("navigation", {}).get("stop_reason") == "USER_ACTION_REQUIRED"):
        return []
    edges = item.get("navigation", {}).get("linked_pages", [])
    return [form for form in item.get("observed_forms", [])
            if isinstance(form, dict) and form.get("kind") in CONSULTATION_FORMS
            and form.get("verification_status") == "PUBLIC_PURPOSE_VERIFIED"
            and form.get("required_fields") and not form.get("requires_intervention")
            and linked_form(product, form.get("source"), edges)]
