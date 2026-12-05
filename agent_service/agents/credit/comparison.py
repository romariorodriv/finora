"""Only compare explicit public ranges, never combine independent product statements."""
import re
from decimal import Decimal, InvalidOperation

MONEY = r"(?:S/\s*\.?\s*|PEN\s*)"
NUM = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?"
AMOUNT = re.compile(r"\bdesde\s+"+MONEY+"("+NUM+r")\s+hasta\s+"+MONEY+"("+NUM+r")(?![\d.,])",re.I)
TERM = re.compile(r"\b(?:de|desde|entre)\s+(\d{1,3})\s+(?:a|hasta|y)\s+(\d{1,3})\s+meses\b",re.I)

def compare(result, amount, term):
    """Evidence per dimension, not a combined offer or a recommendation."""
    for item in result.get("results",[]):
        dimensions={"amount":"UNKNOWN","term":"UNKNOWN"}
        if item.get("status")!="ERROR":
            for evidence in item.get("public_evidence",[]):
                kind=evidence.get("kind")
                if kind not in dimensions:
                    continue
                pattern=AMOUNT if kind=="amount" else TERM
                text=evidence.get("text","")
                matches=list(pattern.finditer(text))
                if len(matches)!=1:
                    continue
                # Ambiguous multi-product text is not a verified offer. Preserve quotation.
                match=matches[0]
                try:
                    low,high=(Decimal(x.replace(",","")) for x in match.groups())
                    value=Decimal(str(amount if kind=="amount" else term))
                    if not 0<low<=high or (kind=="term" and high>120):
                        continue
                    dimensions[kind]="WITHIN_TEXT_RANGE" if low<=value<=high else "OUTSIDE_TEXT_RANGE"
                except (InvalidOperation,ValueError,TypeError):
                    continue
        item["public_comparison"]=dimensions
    return result
