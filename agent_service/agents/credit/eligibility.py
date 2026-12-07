"""Public evidence matching, not credit scoring or approval."""
def annotate(result):
    for item in result.get("results", []):
        dimensions=item.get("public_comparison", {})
        # Statements may describe different products: never aggregate as eligibility.
        item["preliminary_status"]="PUBLIC_EVIDENCE_ONLY" if any(
            v!="UNKNOWN" for v in dimensions.values()) else "INSUFFICIENT_INFORMATION"
        item["offer_status"]="NOT_EVALUATED"
    return result
