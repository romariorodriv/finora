"""Extract short, attributed public statements; never infer eligibility or pricing."""
import re

PATTERNS = {
    "requirement": re.compile(r"\b(?:independientes?|requisitos?|boletas?|honorarios|sustento de ingresos)\b", re.I),
    "rate": re.compile(r"\b(?:TCEA|TEA|tasa (?:de interés|efectiva|anual))\b", re.I),
    "amount": re.compile(r"\b(?:desde|hasta|entre|monto|préstamo|crédito)\b.{0,65}(?:S/\s*\.?\s*\d|PEN\s*\d|\d[\d,. ]*\s*soles)", re.I),
    "term": re.compile(r"\b(?:plazo|cuotas|meses|días)\b", re.I),
    "fee": re.compile(r"\b(?:comisión|comisiones|seguro de desgravamen|gastos administrativos)\b", re.I),
}
NUMBER = re.compile(r"\d")
# Marketing amounts, campaign dates and prizes are not credit conditions.
PROMOTION = re.compile(r"\b(?:sorteos?|premios?|ganadores?|campaña(?:s)?|promoci[oó]n(?:es)?|tipo de cambio|cashback)\b", re.I)

def relevant_statement(text):
    return not PROMOTION.search(text)

def extract_evidence(text, source):
    results = []
    seen = set()
    for raw in text[:60000].splitlines():
        line = " ".join(raw.split())
        # Compact rate labels (e.g. "TCEA 12%") still have a specific kind and numeric validation.
        if not relevant_statement(line):
            continue
        if len(line) > 300 or len(line) < 12 and not PATTERNS["rate"].search(line):
            continue
        if not NUMBER.search(line) and not PATTERNS["requirement"].search(line):
            continue
        for kind, pattern in PATTERNS.items():
            if (kind,line) in seen or sum(e["kind"]==kind for e in results)>=3 or not pattern.search(line):
                continue
            if kind != "requirement" and not NUMBER.search(line):
                continue
            if kind == "requirement" and re.search(r"@|\d{8,}|https?://", line):
                continue
            if kind == "rate" and not re.search(r"\d+(?:[.,]\d+)?\s*%", line):
                continue
            if kind == "term" and not re.search(r"\d+\s*(?:meses|días|cuotas|años)", line, re.I):
                continue
            results.append({"kind":kind,"text":line,"source":source})
            seen.add((kind,line))
    return results
