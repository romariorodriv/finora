"""Credit-specific application planning; no external writes without a reviewed connector."""
from urllib.parse import urlsplit
from .sources import provider_key, source_kind

def host(url):
    try:
        p=urlsplit(url)
        if p.scheme!="https" or p.username or p.password or p.port not in (None,443):
            return ""
        return (p.hostname or "").removeprefix("www.")
    except (ValueError,TypeError):
        return ""

def provider_name(url):
    # Public discovery identifies sites, not legal names or authorized recipients.
    return provider_key(url)


def prepare(job):
    result=job.get("result") or {}
    rows={}
    for item in result.get("results",[]):
        domain=host(item.get("url",""))
        if not domain: continue
        name=provider_name(item["url"])
        if not name: continue
        key=name.casefold()
        # Only explicit ranges are compatible; a maximum is not eligibility.
        dimensions = item.get("public_comparison", {})
        match = dimensions.get("amount") == "WITHIN_TEXT_RANGE" and dimensions.get("term") != "OUTSIDE_TEXT_RANGE"
        if item.get("requested_term_months") or result.get("requested_term_months"):
            match = match and bool(item.get("matched_range")) and dimensions.get("term") == "WITHIN_TEXT_RANGE"
        if item.get("public_screening"):
            match = item["public_screening"].get("status") == "COMPATIBLE_OBJECTIVE"
        row=rows.setdefault(key,{"provider":name,"status":"NOT_EVALUATED","range_matches":False,
            "channel":"UNVERIFIED","required_fields":[],"authorized_fields":[],"submitted":False,
            "message":"No existe un conector de evaluación autorizado y validado en Sarela."})
        row["range_matches"]=row["range_matches"] or match
    for lead in result.get("market_leads",[]):
        domain=host(lead.get("url",""))
        if not domain or source_kind(lead["url"], lead.get("title", "")) in {
                "COMPARATOR", "EDITORIAL", "PUBLIC_INFORMATION"}: continue
        name=provider_name(lead["url"])
        if not name: continue
        rows.setdefault(name.casefold(),{"provider":name,"status":"NOT_EVALUATED","range_matches":False,
            "channel":"UNVERIFIED","required_fields":[],"authorized_fields":[],"submitted":False,
            "message":"Referencia pública; canal de evaluación no validado."})
    ordered=sorted(rows.values(),key=lambda r:(not r["range_matches"],r["provider"].casefold()))
    return {"job_id":job["id"],"stage":"CHANNEL_REVIEW_REQUIRED","entities":ordered[:100],
        "entities_total":len(ordered),"ready_count":0,"submitted_count":0,"confirmed_count":0,
        "required_fields":[],"authorized_fields":[],"message":"Ninguna entidad evaluó tu solicitud."}
