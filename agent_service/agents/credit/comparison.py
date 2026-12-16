"""Only compare explicit public ranges, never combine independent product statements."""
import re
from .evidence import relevant_statement
from decimal import Decimal, InvalidOperation

MONEY = r"(?:S/\s*\.?\s*|PEN\s*)"
NUM = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?"
AMOUNT = re.compile(r"\b(?:desde\s+|(?:montos?\s+)?de\s+)"+MONEY+"("+NUM+r")\s+(?:hasta|a)\s+"+MONEY+"("+NUM+r")(?![\d.,])",re.I)
TERM = re.compile(r"\b(?:de|desde|entre)\s+(\d{1,4})\s+(?:a|hasta|y)\s+(\d{1,4})\s+(d[ií]as|semanas|meses|a[nñ]os)\b",re.I)

REFERENCE = re.compile(r"ejemplo|referencial|ilustrativ|simulaci[oó]n|representativ", re.I)
DAY_CAP = re.compile(r"(?:hasta|m[aá]ximo(?: de)?|plazo(?: de)?|a)\s*:?\s*(\d{1,4})\s*d[ií]as\b", re.I)
MONTH_CAP = re.compile(r"(?:hasta|m[aá]ximo(?: de)?)\s*:?\s*(\d{1,3})\s*meses\b", re.I)


def term_relation(text, term):
    """Conservative calendar bounds; boundary overlap remains unknown."""
    if not term or REFERENCE.search(text) or not relevant_statement(text):
        return None
    matches = list(TERM.finditer(text))
    if len(matches) != 1:
        return None
    low, high, unit = matches[0].groups()
    low, high = int(low), int(high)
    if not 0 < low <= high:
        return None
    value = Decimal(str(term))
    if unit.lower() == "meses":
        lower = upper = value
    elif unit.lower().startswith("a"):
        lower = upper = value / 12
    else:
        divisor = 7 if unit.lower() == "semanas" else 1
        lower, upper = value * 28 / divisor, value * 31 / divisor
    if high < lower or low > upper:
        return "OUTSIDE_TEXT_RANGE"
    if low <= lower and upper <= high:
        return "WITHIN_TEXT_RANGE"
    return None


def compare(result, amount, term):
    """Evidence per dimension, not a combined offer or a recommendation."""
    for item in result.get("results",[]):
        dimensions={"amount":"UNKNOWN","term":"UNKNOWN"}
        observations={"amount":set(),"term":set()}
        if item.get("status")!="ERROR":
            for evidence in item.get("public_evidence",[]):
                kind=evidence.get("kind")
                if kind not in dimensions:
                    continue
                pattern=AMOUNT if kind=="amount" else TERM
                text=evidence.get("text","")
                if REFERENCE.search(text) or not relevant_statement(text):
                    continue
                if kind == "term" and term:
                    # Explicit caps can establish incompatibility even without a full range.
                    if any(int(days) < 28 * term for days in DAY_CAP.findall(text)) or any(
                            int(months) < term for months in MONTH_CAP.findall(text)):
                        observations[kind].add("OUTSIDE_TEXT_RANGE")
                        continue
                if kind == "term":
                    relation = term_relation(text, term)
                    if relation:
                        observations[kind].add(relation)
                    continue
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
        if "OUTSIDE_TEXT_RANGE" in observations["term"]:
            dimensions["term"] = "OUTSIDE_TEXT_RANGE"
        item["public_comparison"]=dimensions
        if term:
            item["requested_term_months"] = term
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
            if REFERENCE.search(text): continue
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
    if item.get("public_comparison", {}).get("term") == "OUTSIDE_TEXT_RANGE": return None
    if amount is None or item.get("public_comparison",{}).get("amount")!="WITHIN_TEXT_RANGE": return None
    for e in item.get("public_evidence",[]):
        if e.get("kind")!="amount" or not e.get("source"): continue
        if REFERENCE.search(e.get("text","")) or not relevant_statement(e.get("text","")): continue
        matches=list(AMOUNT.finditer(e.get("text","")))
        if len(matches)!=1: continue
        low,high=(Decimal(x.replace(",","")) for x in matches[0].groups())
        if item.get("requested_term_months") and not any(
                v.get("kind") == "term" and v.get("source") == e["source"]
                and term_relation(v.get("text", ""), item["requested_term_months"]) == "WITHIN_TEXT_RANGE"
                and item["public_comparison"].get("term") == "WITHIN_TEXT_RANGE"
                for v in item.get("public_evidence", [])):
            continue
        if 0<low<=Decimal(str(amount))<=high:
            return {"minimum":float(low),"maximum":float(high),"source":e["source"]}
    return None
