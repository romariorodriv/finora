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
            observations={"amount":set(),"term":set()}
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
                    observations[kind].add("WITHIN_TEXT_RANGE" if low<=value<=high else "OUTSIDE_TEXT_RANGE")
                except (InvalidOperation,ValueError,TypeError):
                    continue
            # Contradictory ranges across pages/products are not a single verified offer.
            for kind, values in observations.items():
                if len(values)==1:
                    dimensions[kind]=next(iter(values))
        item["public_comparison"]=dimensions
    return result

# A single maximum is a public statement, never an approval.
MAXIMUM = re.compile(r"\bhasta\s+"+MONEY+"("+NUM+r")(?![\d.,])",re.I)

def summarize_amounts(results, requested):
    alternatives=[]
    for item in results:
        if item.get("status")=="ERROR": continue
        for evidence in item.get("public_evidence",[]):
            if evidence.get("kind")!="amount" or not evidence.get("source"): continue
            text=evidence.get("text","")
            matches=list(MAXIMUM.finditer(text))
            if len(matches)!=1: continue
            maximum=float(matches[0].group(1).replace(",",""))
            if not 0<maximum<=100000000: continue
            alternatives.append({"bank":item["bank"],"published_max":maximum,"source":evidence["source"],"text":text,
                "relation":"LOWER_MAXIMUM" if requested is not None and maximum<requested else "MAXIMUM_ONLY"})
    alternatives.sort(key=lambda a:a["published_max"],reverse=True)
    return {"requested":requested,"alternatives":alternatives,"highest_published":max((a["published_max"] for a in alternatives),default=None)}

# Extract a single explicit range with its original source. Never combine separate
# rate/term observations into a personalized product or rank by unverified price.
def range_evidence(item, amount):
    if amount is None or item.get("public_comparison",{}).get("amount")!="WITHIN_TEXT_RANGE": return None
    for e in item.get("public_evidence",[]):
        if e.get("kind")!="amount" or not e.get("source"): continue
        matches=list(AMOUNT.finditer(e.get("text","")))
        if len(matches)!=1: continue
        low,high=(Decimal(x.replace(",","")) for x in matches[0].groups())
        if 0<low<=Decimal(str(amount))<=high:
            return {"minimum":float(low),"maximum":float(high),"source":e["source"]}
    return None
