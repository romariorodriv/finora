import os
import secrets
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field
from .agents.credit.discovery import discover
from .runtime import tasks
from .agents.credit.profile import FinancialProfile
from .agents.credit.affordability import estimate
from .agents.credit.conversation import intake
import time
import asyncio
import logging
from contextlib import asynccontextmanager
from .tools.browser import close_shared_browser


@asynccontextmanager
async def lifespan(_app):
    for name in ("agent_service.tools.browser", "agent_service.tools.web_search", "agent_service.agents.credit.discovery"):
        logger = logging.getLogger(name)
        logger.setLevel(logging.INFO)
        if not logger.handlers:
            logger.handlers.extend(logging.getLogger("uvicorn.error").handlers or [logging.StreamHandler()])
        logger.propagate = False
    try:
        yield
    finally:
        await close_shared_browser()


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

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

class Objective(BaseModel):
    amount: float | None = Field(default=None, ge=0.01, le=1000000, allow_inf_nan=False)
    term_months: int | None = Field(default=None, ge=1, le=120)
    purpose: str | None = Field(default=None, pattern=r"^(personal|vehicle|business|debt|housing|other|card)$")
    research_only: bool = False

@app.post("/internal/v1/credit/jobs")
async def start_job(body: Objective | None = None, x_sarela_agent_key: str = Header(default=""), x_sarela_owner: str = Header(default="")):
    authorized(x_sarela_agent_key)
    if not x_sarela_owner:
        raise HTTPException(400,"Owner required")
    try:
        return tasks.start(x_sarela_owner,"credit",body.model_dump(exclude_none=True) if body else None)
    except ValueError:
        raise HTTPException(429,"Agent busy")

@app.get("/internal/v1/credit/jobs/{job_id}")
async def get_job(job_id: str, x_sarela_agent_key: str = Header(default=""), x_sarela_owner: str = Header(default="")):
    authorized(x_sarela_agent_key)
    try:
        job=tasks.lookup(x_sarela_owner,job_id)
        if job["agent"]!="credit": raise KeyError(job_id)
        return tasks.view(job)
    except KeyError:
        raise HTTPException(404,"Job not found")

@app.post("/internal/v1/credit/jobs/{job_id}/finish")
async def finish_job(job_id: str, body: Finish, x_sarela_agent_key: str = Header(default=""), x_sarela_owner: str = Header(default="")):
    authorized(x_sarela_agent_key)
    try:
        job=tasks.lookup(x_sarela_owner,job_id)
        if job["agent"]!="credit": raise KeyError(job_id)
        return tasks.finish(job,body.amount,body.consent,body.term_months)
    except KeyError:
        raise HTTPException(404,"Job not found")
    except ValueError:
        raise HTTPException(400,"Invalid state or consent")

# Bounded, per-process intake quota. No conversation text is persisted.
_chat_limits = {}
_chat_slots = asyncio.Semaphore(2)

class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=500)
    objective: dict = Field(default_factory=dict)

@app.post("/internal/v1/credit/chat")
async def chat(body: ChatRequest, x_sarela_agent_key: str = Header(default=""), x_sarela_owner: str = Header(default="")):
    authorized(x_sarela_agent_key)
    if not x_sarela_owner: raise HTTPException(400,"Owner required")
    now=time.monotonic()
    for owner, (started, count) in list(_chat_limits.items()):
        if now-started>=60: del _chat_limits[owner]
    started,count=_chat_limits.get(x_sarela_owner,(now,0))
    if count>=6 or len(_chat_limits)>=256 and x_sarela_owner not in _chat_limits or _chat_slots.locked():
        raise HTTPException(429,"Intake busy")
    _chat_limits[x_sarela_owner]=(started,count+1)
    async with _chat_slots:
        return await intake(body.message,body.objective)

class DebtItem(BaseModel):
    label: str = Field(min_length=1,max_length=80)
    balance: float = Field(gt=0,le=10000000,allow_inf_nan=False)
    payment: float | None = Field(default=None,ge=0,le=10000000,allow_inf_nan=False)

class DebtObjective(BaseModel):
    debts: list[DebtItem] = Field(min_length=1,max_length=60)
    income: float | None = Field(default=None,ge=0,le=10000000,allow_inf_nan=False)
    expenses: float | None = Field(default=None,ge=0,le=10000000,allow_inf_nan=False)

@app.post("/internal/v1/debt/jobs")
async def debt_start(body: DebtObjective, x_sarela_agent_key: str = Header(default=""), x_sarela_owner: str = Header(default="")):
    authorized(x_sarela_agent_key)
    if not x_sarela_owner: raise HTTPException(400,"Owner required")
    try:
        return tasks.start(x_sarela_owner,"debt",{**body.model_dump(),"research_only":True})
    except ValueError:
        raise HTTPException(429,"Agent busy")

@app.get("/internal/v1/debt/jobs/{job_id}")
async def debt_status(job_id: str, x_sarela_agent_key: str = Header(default=""), x_sarela_owner: str = Header(default="")):
    authorized(x_sarela_agent_key)
    try:
        job=tasks.lookup(x_sarela_owner,job_id)
        if job["agent"]!="debt": raise KeyError(job_id)
        return tasks.view(job)
    except KeyError:
        raise HTTPException(404,"Job not found")

class Followup(BaseModel):
    message: str = Field(min_length=1,max_length=500)

@app.post("/internal/v1/credit/jobs/{job_id}/ask")
async def ask_credit(job_id: str, body: Followup, x_sarela_agent_key: str = Header(default=""), x_sarela_owner: str = Header(default="")):
    authorized(x_sarela_agent_key)
    try:
        job=tasks.lookup(x_sarela_owner,job_id)
        if job["agent"]!="credit" or job["state"]!="COMPLETED": raise KeyError(job_id)
    except KeyError:
        raise HTTPException(404,"Job not found")
    from .agents.credit.followup import answer
    return {"reply":answer(job,body.message)}

class PilotSnapshot(BaseModel):
    profile: FinancialProfile
    amount: float = Field(ge=0.01, le=1000000, allow_inf_nan=False)
    term_months: int = Field(ge=1, le=120)
    consent: bool

@app.post("/internal/v1/credit/jobs/{job_id}/snapshot")
async def pilot_snapshot(job_id: str, body: PilotSnapshot, x_sarela_agent_key: str = Header(default=""), x_sarela_owner: str = Header(default="")):
    authorized(x_sarela_agent_key)
    if not body.consent:
        raise HTTPException(400,"Consent required")
    try:
        job=tasks.lookup(x_sarela_owner,job_id)
        if job["agent"]!="credit" or job["state"]!="COMPLETED": raise KeyError(job_id)
    except KeyError:
        raise HTTPException(404,"Job not found")
    snapshot=tasks.view(job)
    snapshot["result"]["affordability"]=estimate(body.profile,body.amount,body.term_months)
    snapshot["result"]["simulation_amount"]=body.amount
    snapshot["result"]["simulation_term_months"]=body.term_months
    return snapshot

@app.get("/internal/v1/credit/jobs/{job_id}/application-plan")
async def credit_application_plan(job_id: str, x_sarela_agent_key: str = Header(default=""), x_sarela_owner: str = Header(default="")):
    authorized(x_sarela_agent_key)
    try:
        job=tasks.lookup(x_sarela_owner,job_id)
        if job["agent"]!="credit" or job["state"]!="COMPLETED": raise KeyError(job_id)
    except KeyError:
        raise HTTPException(404,"Job not found")
    from .agents.credit.autonomous_browser import discover_forms
    from .agents.credit.discovery import inspect
    if job.get("application_scan_running"): raise HTTPException(429,"Scan in progress")
    if "application_scan" in job: return job["application_scan"]
    job["application_scan_running"]=True
    try:
        job["application_scan"]=await discover_forms(job, inspect)
        return job["application_scan"]
    finally:
        job.pop("application_scan_running",None)

# Execution is intentionally fail-closed until a reviewed connector AND durable
# application ledger are installed. Never accept personal data at this boundary
# in the current pilot.
@app.post("/internal/v1/credit/jobs/{job_id}/application-execute")
async def credit_application_execute(job_id: str, x_sarela_agent_key: str = Header(default=""), x_sarela_owner: str = Header(default="")):
    authorized(x_sarela_agent_key)
    try:
        job=tasks.lookup(x_sarela_owner,job_id)
        if job["agent"]!="credit" or job["state"]!="COMPLETED": raise KeyError(job_id)
    except KeyError:
        raise HTTPException(404,"Job not found")
    from .agents.credit.application_executor import available
    return {"job_id":job_id,"status":"EXECUTION_DISABLED","available_connectors":len(available(job)),
            "submitted_count":0,"message":"No hay ejecución bancaria habilitada en esta versión."}
