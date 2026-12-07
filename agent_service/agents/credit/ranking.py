def order_by_evidence(result):
    """Order by evidence availability, not likelihood of approval."""
    result["results"].sort(key=lambda x:(x.get("status")=="ERROR",
        -len(x.get("public_evidence",[])), x.get("bank","")))
    return result
