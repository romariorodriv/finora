"""Conservative public screening. No underwriting, personal submission or credit scoring."""
from urllib.parse import urlsplit
import re
from .sources import product_source, source_kind
from ...core.institution_domains import same_public_site
from ...core.public_memory import product_topic
from .comparison import compare, range_evidence
from .classification import EVALUATION_FORMS
from .evidence import relevant_statement

def host(url):
    try:
        p = urlsplit(url)
        return (p.hostname or "").removeprefix("www.") if p.scheme == "https" and not p.username and not p.password else ""
    except (ValueError, TypeError):
        return ""

def annotate(result, amount=None, term=None):
    """Reuse observations already collected by the durable discovery task."""
    amount = result.get("requested_amount", amount)
    term = result.get("requested_term_months", term)
    purpose = result.get("requested_purpose")
    counts = {"compatible_objective": 0, "incompatible_objective": 0,
              "pending": 0, "references": 0, "confirmed": 0}
    for item in result.get("results", []):
        origin = item.get("url", "")
        source = product_source(item)
        # A discovered public source is never a verified legal institution.
        item["offer_status"] = "NOT_EVALUATED"
        dimensions = item.get("public_comparison", {})
        item["preliminary_status"] = "PUBLIC_EVIDENCE_ONLY" if any(
            v != "UNKNOWN" for v in dimensions.values()) else "INSUFFICIENT_INFORMATION"
        forms = [f for f in item.get("observed_forms", [])
                 if f.get("kind") in EVALUATION_FORMS and same_public_site(host(f.get("source")), host(origin))
                 and host(origin)]
        item["public_screening"] = {
            "form_status": "OBSERVED" if forms else "NOT_FOUND" if item.get("navigation", {}).get("pages_inspected") else "NOT_INSPECTED",
            "required_fields": sorted({field for f in forms for field in f.get("required_fields", [])
                                       if field in {"amount", "term", "income", "employment", "tenure"}}),
            "personal_evaluation": "NOT_EVALUATED",
            "identity_status": "UNVERIFIED",
        }
        screen = item["public_screening"]
        if source_kind(origin) in {"COMPARATOR", "EDITORIAL", "PUBLIC_INFORMATION"} or (not source and any(
                f.get("kind") == "COMPARISON" for f in item.get("observed_forms", []))):
            status, reason, key = "REFERENCE", "Fuente informativa; no es un producto de crédito verificado.", "references"
        elif item.get("status") == "ERROR" and source_kind(origin) == "CREDIT_PRODUCT_CANDIDATE":
            status, reason, key = "PENDING", "No se pudo revisar el canal público.", "pending"
        elif not source:
            # Observed credit forms can remain candidates even without comparable terms.
            if forms:
                status, reason, key = "PENDING", "Formulario público observado; falta verificar entidad y producto.", "pending"
            else:
                status, reason, key = "REFERENCE", "Identidad de la entidad y producto pendientes de verificar.", "references"
        elif (purpose and purpose not in {"other","general"} and product_topic(source) not in {purpose,"general"}):
            status, reason, key = "INCOMPATIBLE_OBJECTIVE", "El tipo de producto publicado no coincide con tu objetivo.", "incompatible_objective"
            screen["product_source"] = source
        else:
            # A single live observed product; no brand-specific URLs or mixed pages.
            product_evidence = [e for e in item.get("public_evidence", [])
                                if e.get("source") == source and relevant_statement(e.get("text", ""))
                                and (e.get("kind") != "amount" or re.match(
                                    r"(?:desde|hasta|entre|monto|pr[eé]stamo|cr[eé]dito|solicita|financia)\b",
                                    e.get("text", ""), re.I))]
            # Keep the product URL and only explicit, attributed thresholds.
            screen["product_source"] = source
            screen["criteria"] = []
            # Expose only evidence from the reviewed product, not the entire domain.
            screen["product_evidence"] = product_evidence
            for e in product_evidence:
                if e.get("kind") != "requirement":
                    continue
                line = e.get("text", "")
                if re.search(r"ejemplo|referencial|hasta|aproximad|según|segun", line, re.I):
                    continue
                income = re.search(r"(?:ingresos?|sueldo|salario)(?:\s+mensual(?:es)?)?\s+m[ií]nim[oa]s?\s*(?:de|:)?\s*S/\s*(\d{1,3}(?:,\d{3})+|\d+)(?![\d.,])", line, re.I)
                if income:
                    value = int(income.group(1).replace(",", ""))
                    if 0 < value <= 1000000:
                        screen["criteria"].append({"field": "income", "minimum": value, "source": source, "text": line})
                tenure = re.search(r"antig[uü]edad(?:\s+laboral)?\s+m[ií]nima\s*(?:de|:)?\s*(\d{1,2})\s+meses", line, re.I)
                if tenure and int(tenure.group(1)) > 0:
                    screen["criteria"].append({"field": "tenure", "minimum": int(tenure.group(1)), "source": source, "text": line})
            screen["criteria"] = screen["criteria"][:6]
            row = {"public_evidence": product_evidence, "status": item.get("status")}
            compare({"results": [row]}, amount, term)
            dims = row["public_comparison"]
            matched = range_evidence(row, amount)
            if "OUTSIDE_TEXT_RANGE" in dims.values():
                status, reason, key = "INCOMPATIBLE_OBJECTIVE", "Una condición publicada del producto no coincide con tu objetivo.", "incompatible_objective"
            elif amount and term and matched and dims["term"] == "WITHIN_TEXT_RANGE":
                status, reason, key = "COMPATIBLE_OBJECTIVE", "Monto y plazo publicados coinciden; identidad y evaluación personal sin confirmar.", "compatible_objective"
            else:
                status, reason, key = "PENDING", "Falta confirmar el producto, monto o plazo aplicable.", "pending"
        screen.update(status=status, reason=reason)
        if status != "COMPATIBLE_OBJECTIVE":
            screen["criteria"] = []
        counts[key] += 1
    result["public_screening_summary"] = counts
    result["offers_verified"] = 0
    return result
