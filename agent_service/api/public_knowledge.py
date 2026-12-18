"""Publish only bounded, attributed public product terms from fenced research."""
import re
import json
from datetime import datetime,timedelta
from urllib.parse import urlsplit
from uuid import uuid4
from ..core.guardrails import target
from ..core.institution_domains import same_public_site

MONEY=r"(?:S/|PEN) ?(?:[0-9]{1,3}(?:,[0-9]{3}){1,2}|[0-9]{1,8})(?:\.[0-9]{1,2})?"
PATTERNS={
    "amount":rf"(?:desde {MONEY}(?: hasta {MONEY})?|hasta {MONEY})\.?",
    "term":r"(?:(?:de|desde|entre) [0-9]{1,3} (?:a|hasta|y) )?[0-9]{1,3} (?:meses|días|cuotas|años)\.?",
    "rate":r"(?:TCEA|TEA) *:? *[0-9]{1,3}(?:[.,][0-9]{1,4})? ?%\.?",
    "fee":rf"(?:comisión|seguro de desgravamen|gastos administrativos) *:? *{MONEY}\.?",
}
PRIVATE=re.compile(r"(?:^|/)(?:login|signin|auth|otp|session|token|account|mi-cuenta|callback|profile|perfil|usuario|private|privado)(?:[./_-]|$)|[0-9]{7,}|(?:^|/)[a-z0-9_-]{40,}(?:/|$)",re.I)


def canonical(url):
    try:
        if not isinstance(url,str) or len(url)>512:
            return None
        parsed=urlsplit(url)
        if parsed.query or parsed.fragment or not re.fullmatch(r"/[a-zA-Z0-9/._~-]*",parsed.path or "/"):
            return None
        if PRIVATE.search(parsed.path) or any(x in (".","..") for x in parsed.path.split("/")):
            return None
        host,path=target(url)
        return "https://"+host+path
    except (ValueError,TypeError):
        return None


def topic(url):
    path=urlsplit(url).path.lower()
    for name,pattern in (("card","tarjeta|card"),("vehicle","vehicular|automovil"),("housing","hipotec|vivienda"),
                         ("business","negocio|microempresa|capital-de-trabajo"),("debt","compra-de-deuda|refinanci|consolid"),
                         ("personal","personal|consumo")):
        if re.search(pattern,path):
            return name
    return "general"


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
                    facts[page] = (at, content)
    return facts


def publish(conn,result,now):
    facts=observations(result,now)
    if not facts:
        return
    conn.execute("SELECT pg_advisory_xact_lock(73910652020)")
    for source,(at,content) in facts.items():
        current=conn.execute("""SELECT * FROM agent_public_knowledge WHERE source_url=%s
            AND kind='PRODUCT_TERMS' FOR UPDATE""",(source,)).fetchone()
        if current and current["verified_at"]>=at:
            continue
        changed=bool(current and current["content"]!=content)
        review=changed or any(len(v)>1 for v in content["statements"].values())
        if current:
            previous = current["content"] if changed else current["previous_content"]
            # SQL NULL and JSON null are distinct. Existing PostgreSQL checks require
            # an object or SQL NULL, paired with previous_verified_at.
            previous_json = None if previous is None else json.dumps(previous)
            conn.execute("""UPDATE agent_public_knowledge SET content=%s::jsonb,
              previous_content=%s::jsonb,previous_verified_at=%s,verified_at=%s,
              expires_at=%s,needs_review=%s,version=version+1 WHERE id=%s""",
              (json.dumps(content),previous_json,
               current["verified_at"] if changed else current["previous_verified_at"],at,at+timedelta(hours=48),review,current["id"]))
        else:
            conn.execute("""INSERT INTO agent_public_knowledge
              (id,source_url,topic,kind,content,verified_at,expires_at,needs_review,version)
              VALUES (%s,%s,%s,'PRODUCT_TERMS',%s::jsonb,%s,%s,%s,0)""",
              (uuid4(),source,topic(source),json.dumps(content),at,at+timedelta(hours=48),review))
