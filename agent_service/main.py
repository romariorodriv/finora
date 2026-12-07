import os
import secrets
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field
from .agents.credit.discovery import discover
from .runtime import tasks
from .agents.credit.profile import FinancialProfile
from .agents.credit.affordability import estimate
from .agents.credit.eligibility import annotate
from .agents.credit.ranking import order_by_evidence

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

class Request(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    dni: str | None = Field(default=None, pattern=r"^[0-9]{8}$")
    consent: bool

@app.get("/health")
def health():
    return {"status": "ok"}

@app.post("/internal/v1/credit/search")
async def search(body: Request, x_sarela_agent_key: str = Header(default="")):
    key = os.getenv("SARELA_AGENT_INTERNAL_KEY", "")
    if not key or not secrets.compare_digest(key, x_sarela_agent_key):
        raise HTTPException(401, "Unauthorized")
    if not body.consent:
        raise HTTPException(400, "Consent required")
    # Personal data is deliberately not forwarded during discovery.
    return await discover()


def authorized(key):
    expected=os.getenv("SARELA_AGENT_INTERNAL_KEY","")
    if not expected or not secrets.compare_digest(expected,key):
        raise HTTPException(401,"Unauthorized")

class Finish(BaseModel):
    amount: float = Field(ge=0.01, le=1000000, allow_inf_nan=False)
    consent: bool
    term_months: int | None = Field(default=None, ge=1, le=120)
    profile: FinancialProfile | None = None

@app.post("/internal/v1/credit/jobs")
async def start_job(x_sarela_agent_key: str = Header(default=""), x_sarela_owner: str = Header(default="")):
    authorized(x_sarela_agent_key)
    if not x_sarela_owner:
        raise HTTPException(400,"Owner required")
    try:
        return tasks.start(x_sarela_owner,"credit")
    except ValueError:
        raise HTTPException(429,"Agent busy")

@app.get("/internal/v1/credit/jobs/{job_id}")
async def get_job(job_id: str, x_sarela_agent_key: str = Header(default=""), x_sarela_owner: str = Header(default="")):
    authorized(x_sarela_agent_key)
    try:
        return tasks.view(tasks.lookup(x_sarela_owner,job_id))
    except KeyError:
        raise HTTPException(404,"Job not found")

@app.post("/internal/v1/credit/jobs/{job_id}/finish")
async def finish_job(job_id: str, body: Finish, x_sarela_agent_key: str = Header(default=""), x_sarela_owner: str = Header(default="")):
    authorized(x_sarela_agent_key)
    try:
        if body.profile is not None and body.term_months is None:
            raise ValueError("Term required")
        job=tasks.lookup(x_sarela_owner,job_id)
        finished=tasks.finish(job,body.amount,body.consent,body.term_months)
        if body.profile is not None:
            result=finished["result"]
            result["affordability"]=estimate(body.profile,body.amount,body.term_months)
            order_by_evidence(annotate(result))
            # Do not retain the financial profile in the Python task store.
            job["result"]=result
        return finished
    except KeyError:
        raise HTTPException(404,"Job not found")
    except ValueError:
        raise HTTPException(400,"Invalid state or consent")
