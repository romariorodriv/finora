"""Bounded execution of explicitly authorized, reviewed credit connectors.

No production connectors are registered until their channel and response contract
are verified. Test connectors are injected only by unit tests.
"""
import asyncio
from dataclasses import dataclass
from typing import Awaitable, Callable
from .application import prepare

ALLOWED_FIELDS=frozenset({"document_type","dni","email","phone","name","income","birth_date","amount","term"})
STATUSES=frozenset({"OFFER_AVAILABLE","PREQUALIFIED","NO_OFFER","WAITING_EMAIL","MORE_DATA","USER_ACTION_REQUIRED","INCONCLUSIVE"})
@dataclass(frozen=True)
class Receipt:
    status: str
    reference: str
    amount: float | None = None

@dataclass(frozen=True)
class Connector:
    provider: str
    action: str
    fields: frozenset[str]
    execute: Callable[[dict,dict,str],Awaitable[Receipt]]

# Deliberately empty. Only reviewed, deployed connector implementations belong here.
REGISTRY: dict[str,Connector]={}

def available(job, registry=None):
    registry=REGISTRY if registry is None else registry
    rows=prepare(job)["entities"]
    return {r["provider"]:registry[r["provider"]] for r in rows
            if r["provider"] in registry and registry[r["provider"]].provider==r["provider"]
            and registry[r["provider"]].action in {"CONSULT","APPLY"}
            and registry[r["provider"]].fields<=ALLOWED_FIELDS}

async def execute(job, authorizations, profile, *, registry=None):
    """Run selected connectors once per job, with no automatic retry on uncertain outcomes."""
    connectors=available(job,registry)
    if not authorizations or len(authorizations)>5 or len({a["provider"] for a in authorizations})!=len(authorizations):
        raise ValueError("Select one to five distinct entities")
    required=set()
    for a in authorizations:
        c=connectors.get(a["provider"])
        if not c or a["action"]!=c.action or a.get("consent") is not True:
            raise ValueError("Channel or specific consent unavailable")
        required.update(c.fields)
    if set(profile)!=required or any(profile[k] is None or profile[k]=="" for k in required):
        raise ValueError("Provide only required fields")
    # Reserve before any await. In-memory guard only: real deployment requires a durable ledger.
    ledger=job.setdefault("application_executions",{})
    if any(a["provider"] in ledger for a in authorizations):
        raise ValueError("Already attempted; do not resend")
    for a in authorizations:
        ledger[a["provider"]]={"provider":a["provider"],"status":"CHECKING","submitted":None}
    async def one(a):
        c=connectors[a["provider"]]
        row=ledger[c.provider]
        try:
            receipt=await asyncio.wait_for(c.execute({k:profile[k] for k in c.fields},
                {k:v for k,v in job.get("objective",{}).items() if k in {"amount","term_months","purpose"}},
                job["id"]+":"+c.provider),timeout=20)
            if not isinstance(receipt,Receipt) or receipt.status not in STATUSES or not receipt.reference or len(receipt.reference)>120:
                raise ValueError("Invalid response")
            # Reference is an opaque provider receipt; never return raw response or profile.
            row.update(status=receipt.status,submitted=True)
        except Exception:
            row.update(status="INCONCLUSIVE",submitted=None)
        return dict(row)
    return await asyncio.gather(*(one(a) for a in authorizations))
