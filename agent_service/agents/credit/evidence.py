"""Extract short, attributed public statements; never infer eligibility or pricing."""
import re

PATTERNS = {
    "rate": re.compile(r"\b(?:TCEA|TEA|tasa (?:de interés|efectiva|anual))\b", re.I),
    "amount": re.compile(r"\b(?:desde|hasta|entre|monto|préstamo|crédito)\b.{0,65}(?:S/\s*\.?\s*\d|PEN\s*\d|\d[\d,. ]*\s*soles)", re.I),
    "term": re.compile(r"\b(?:plazo|cuotas|meses|días)\b", re.I),
    "fee": re.compile(r"\b(?:comisión|comisiones|seguro de desgravamen|gastos administrativos)\b", re.I),
}
NUMBER = re.compile(r"\d")
def extract_evidence(text, source):
    results = []
    seen = set()
    for raw in text[:60000].splitlines():
        line = " ".join(raw.split())
        if not 12 <= len(line) <= 300 or not NUMBER.search(line):
            continue
        for kind, pattern in PATTERNS.items():
            if (kind,line) in seen or sum(e["kind"]==kind for e in results)>=3 or not pattern.search(line):
                continue
            if kind == "rate" and not re.search(r"\d+(?:[.,]\d+)?\s*%", line):
                continue
            if kind == "term" and not re.search(r"\d+\s*(?:meses|días|cuotas|años)", line, re.I):
                continue
            results.append({"kind":kind,"text":line,"source":source})
            seen.add((kind,line))
    return results
