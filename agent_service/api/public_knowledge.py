"""Publish only bounded, attributed public product terms from fenced research."""
import re
import json
from datetime import datetime,timedelta
from urllib.parse import urlsplit
from uuid import uuid4
from ..core.institution_domains import same_public_site
from ..core.public_memory import canonical, PATTERNS, form_shape, same_site_urls, ROUTE_STOPS, ROUTE_FAILURES, product_topic

topic = product_topic

def observations(result,now):
    facts={}
    if not isinstance(result,dict):
        return facts
    for item in result.get("results",[]):
        if not isinstance(item,dict) or item.get("cached") or item.get("memory_reused"):
            continue
        product=canonical(item.get("url"))
        if not product:
            continue
        try:
            at=datetime.fromisoformat(item["observed_at"].replace("Z","+00:00"))
            if not now-timedelta(hours=1)<=at<=now:
                continue
        except (KeyError,TypeError,ValueError,AttributeError):
            continue
        if item.get("status")!="CHANNEL_REVIEW_REQUIRED":
            continue
        pages={p for raw in (item.get("navigation") or {}).get("page_urls",[])[:8]
               if (p:=canonical(raw)) and same_public_site(urlsplit(p).hostname, urlsplit(product).hostname)}
        for page in pages:
            statements={}
            for row in item.get("public_evidence",[]):
                if not isinstance(row,dict):
                    continue
                kind,text=row.get("kind"),row.get("text")
                if (kind in PATTERNS and isinstance(text,str) and len(text)<=120
                        and canonical(row.get("source"))==page and re.fullmatch(PATTERNS[kind],text.strip(),re.I)):
                    values=statements.setdefault(kind,set())
                    if len(values)<3:
                        values.add(text.strip().removesuffix("."))
            if statements and (len(facts)<48 or page in facts):
                if page not in facts or facts[page][0]<=at:
                    content = {"statements": {k: sorted(v) for k, v in statements.items()}}
                    if page in {canonical(url) for url in item.get("observed_products", [])[:20]}:
                        content["product_observed"] = True
                        content["evidence_schema"] = 2
                    facts[page] = (at, content)
    return facts


def navigation_observations(result, now):
    """Record exact safe public paths and enum-only form shapes, never user data."""
    records = {}
    inspected_pages = {}
    for item in (result or {}).get("results", [])[:48]:
        if not isinstance(item, dict) or item.get("cached") or item.get("memory_reused"):
            continue
        source = canonical(item.get("url"))
        nav = item.get("navigation") or {}
        try:
            at = datetime.fromisoformat(item["observed_at"].replace("Z", "+00:00"))
            if not source or not now-timedelta(hours=1) <= at <= now:
                continue
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        status = nav.get("stop_reason")
        if status not in ROUTE_STOPS:
            continue
        pages = sorted({page for raw in nav.get("page_urls", [])[:8]
                        if (page := canonical(raw)) and same_site_urls(source, page)})
        if not nav.get("pages_inspected"):
            pages = []
        # Only the seed's outcome is known; do not claim that a nested attempted
        # URL returned the seed's HTTP status.
        if pages or status in ROUTE_FAILURES:
            records[(source, "ROUTE")] = (at, {"stop_reason": status, "pages": pages})
        outcomes = nav.get("route_outcomes") or {}
        if isinstance(outcomes, dict):
            for raw, code in list(outcomes.items())[:12]:
                url = canonical(raw)
                if url and url != source and same_site_urls(source, url) and code in ROUTE_STOPS:
                    records[(url, "ROUTE")] = (at, {"stop_reason": code,
                                                   "pages": [url] if url in pages else []})
        if item.get("status") != "CHANNEL_REVIEW_REQUIRED":
            continue
        for page in pages:
            shapes = []
            for form in item.get("observed_forms", [])[:20]:
                if isinstance(form, dict) and canonical(form.get("source")) == page:
                    shape = form_shape(form)
                    if shape and shape not in shapes:
                        shapes.append(shape)
            records[(page, "FORM")] = (at, {"forms": sorted(shapes, key=lambda v: json.dumps(v, sort_keys=True))[:4]})
            inspected_pages[page] = at
    return records, inspected_pages


def publish(conn,result,now):
    product_facts = observations(result,now)
    facts = {(source, "PRODUCT_TERMS"): row for source, row in product_facts.items()}
    routes, inspected = navigation_observations(result, now)
    facts.update(routes)
    if not facts:
        return
    conn.execute("SELECT pg_advisory_xact_lock(73910652020)")
    # A new successful inspection without the old terms invalidates their reuse.
    for page, at in inspected.items():
        if page not in product_facts:
            conn.execute("""UPDATE agent_public_knowledge SET needs_review=true,version=version+1
                WHERE source_url=%s AND kind='PRODUCT_TERMS' AND verified_at<%s AND NOT needs_review""",
                         (page, at))
    for (source,kind),(at,content) in facts.items():
        current=conn.execute("""SELECT * FROM agent_public_knowledge WHERE source_url=%s
            AND kind=%s FOR UPDATE""",(source,kind)).fetchone()
        if current and current["verified_at"]>=at:
            continue
        changed=bool(current and current["content"]!=content)
        review=(changed or any(len(v)>1 for v in content["statements"].values())) if kind=="PRODUCT_TERMS" else False
        hours = 48 if kind == "PRODUCT_TERMS" else 24 if kind == "FORM" or content.get("pages") else 2
        if current:
            previous = current["content"] if changed else current["previous_content"]
            # SQL NULL and JSON null are distinct under the production CHECK.
            previous_json = None if previous is None else json.dumps(previous)
            conn.execute("""UPDATE agent_public_knowledge SET content=%s::jsonb,
              previous_content=%s::jsonb,previous_verified_at=%s,verified_at=%s,
              expires_at=%s,needs_review=%s,version=version+1 WHERE id=%s""",
              (json.dumps(content),previous_json,
               current["verified_at"] if changed else current["previous_verified_at"],at,at+timedelta(hours=hours),review,current["id"]))
        else:
            conn.execute("""INSERT INTO agent_public_knowledge
              (id,source_url,topic,kind,content,verified_at,expires_at,needs_review,version)
              VALUES (%s,%s,%s,%s,%s::jsonb,%s,%s,%s,0)""",
              (uuid4(),source,topic(source),kind,json.dumps(content),at,at+timedelta(hours=hours),review))
