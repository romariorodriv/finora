"""Bounded market discovery, independent of static browser allowlist."""
from ...tools.web_search import search
from urllib.parse import urlsplit

async def discover_market(objective, *, lookup=search):
    purpose={"business":"negocio microempresa","vehicle":"vehicular","housing":"vivienda","debt":"compra de deuda","personal":"personal","other":"personal"}.get(objective.get("purpose"),"personal")
    amount=objective.get("amount")
    query=f"Perú crédito {purpose} bancos cajas financieras productos oficiales"
    if amount: query+=f" monto S/ {amount:g} y montos menores"
    first=await lookup(query)
    second=await lookup(f"Perú {purpose} préstamos cajas municipales financieras cooperativas sitios oficiales montos mínimos máximos SBS")
    unique={}
    for item in first+second:
        url=item.get("url","")
        try:
            p=urlsplit(url)
            if p.scheme!="https" or not p.hostname or p.username or p.password or p.port not in (None,443): continue
        except ValueError: continue
        if url not in unique:
            unique[url]={"url":url,"title":item.get("title","")[:180],"status":"UNVERIFIED_LEAD"}
    return list(unique.values())[:16]
