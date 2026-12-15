"""Conservative public screening. No underwriting, personal submission or credit scoring."""
from urllib.parse import urlsplit
import re
from .directory import identity
from .comparison import compare, range_evidence
from .classification import EVALUATION_FORMS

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
    counts = {"compatible_objective": 0, "incompatible_objective": 0,
              "pending": 0, "references": 0, "confirmed": 0}
    for item in result.get("results", []):
        origin = item.get("url", "")
        known = identity(origin)
        # An unfamiliar domain remains discoverable, but is not an identified lender.
        item["offer_status"] = "NOT_EVALUATED"
        dimensions = item.get("public_comparison", {})
        item["preliminary_status"] = "PUBLIC_EVIDENCE_ONLY" if any(
            v != "UNKNOWN" for v in dimensions.values()) else "INSUFFICIENT_INFORMATION"
        forms = [f for f in item.get("observed_forms", [])
                 if f.get("kind") in EVALUATION_FORMS and host(f.get("source")) == host(origin)
                 and host(origin)]
        item["public_screening"] = {
            "form_status": "OBSERVED" if forms else "NOT_FOUND" if item.get("navigation", {}).get("pages_inspected") else "NOT_INSPECTED",
            "required_fields": sorted({field for f in forms for field in f.get("required_fields", [])
                                       if field in {"amount", "term", "income", "employment", "tenure"}}),
            "personal_evaluation": "NOT_EVALUATED",
        }
        screen = item["public_screening"]
        if not known:
            status, reason, key = "REFERENCE", "Identidad de la entidad y producto pendientes de verificar.", "references"
        elif item.get("status") == "ERROR":
            status, reason, key = "PENDING", "No se pudo revisar el canal público.", "pending"
        else:
            # Restrict positive classification to one exact reviewed product URL.
            # Multiple pages or generic lender directories are not one product.
            source = known["product"]
            product_evidence = [e for e in item.get("public_evidence", []) if e.get("source") == source
                                and not re.search(r"\b(?:BCP|BBVA|Interbank|Scotiabank|Mibanco|Caja Arequipa)\b", e.get("text",""), re.I)
                                or e.get("source") == source and known["name"].casefold() in e.get("text","").casefold()
                                and not any(n.casefold() in e.get("text","").casefold() for n in
                                            ("BCP","BBVA","Interbank","Scotiabank","Mibanco","Caja Arequipa") if n != known["name"])]
            row = {"public_evidence": product_evidence, "status": item.get("status")}
            compare({"results": [row]}, amount, term)
            dims = row["public_comparison"]
            matched = range_evidence(row, amount)
            if "OUTSIDE_TEXT_RANGE" in dims.values():
                status, reason, key = "INCOMPATIBLE_OBJECTIVE", "Una condición publicada del producto no coincide con tu objetivo.", "incompatible_objective"
            elif amount and term and matched and dims["term"] == "WITHIN_TEXT_RANGE":
                status, reason, key = "COMPATIBLE_OBJECTIVE", "Monto y plazo coinciden; falta la evaluación personal de la entidad.", "compatible_objective"
            else:
                status, reason, key = "PENDING", "Falta confirmar el producto, monto o plazo aplicable.", "pending"
        screen.update(status=status, reason=reason)
        counts[key] += 1
    result["public_screening_summary"] = counts
    result["offers_verified"] = 0
    return result
