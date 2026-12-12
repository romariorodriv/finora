import os
import secrets
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field
from .agents.credit.discovery import discover
from .runtime import orchestrator
from .core.brain import Intake, Decision, interpret
from .core.tasks import finish_summary
from .core.worker import start_workers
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
    workers = start_workers(orchestrator)
    try:
        yield
    finally:
        for worker in workers:
            worker.cancel()
        await asyncio.gather(*workers, return_exceptions=True)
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

class CreditJob(BaseModel):
    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    agent: str = Field(pattern=r"^credit$")
    state: str
    objective: dict
    activity: dict = Field(default_factory=dict)
    result: dict

    def completed(self):
        if self.state != "COMPLETED":
            raise HTTPException(404, "Job not found")
        return self.model_dump()


class SummaryRequest(BaseModel):
    job: CreditJob
    input: Finish


@app.post("/internal/v1/credit/summary")
async def summary(request: SummaryRequest, x_sarela_agent_key: str = Header(default="")):
    authorized(x_sarela_agent_key)
    try:
        body = request.input
        return finish_summary(orchestrator.get("credit"), request.job.model_dump(),
                              body.amount, body.consent, body.term_months)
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
    reserve_slot(x_sarela_owner)
    async with _chat_slots:
        return await intake(body.message,body.objective)


@app.post("/internal/v1/brain", response_model=Decision)
async def brain(body: Intake, x_sarela_agent_key: str = Header(default=""), x_sarela_owner: str = Header(default="")):
    authorized(x_sarela_agent_key)
    reserve_slot(x_sarela_owner)
    async with _chat_slots:
        return await interpret(body, orchestrator)


def reserve_slot(x_sarela_owner):
    if not x_sarela_owner: raise HTTPException(400,"Owner required")
    now=time.monotonic()
    for owner, (started, count) in list(_chat_limits.items()):
        if now-started>=60: del _chat_limits[owner]
    started,count=_chat_limits.get(x_sarela_owner,(now,0))
    if count>=6 or len(_chat_limits)>=256 and x_sarela_owner not in _chat_limits or _chat_slots.locked():
        raise HTTPException(429,"Intake busy")
    _chat_limits[x_sarela_owner]=(started,count+1)

class Followup(BaseModel):
    message: str = Field(min_length=1,max_length=500)

class FollowupRequest(BaseModel):
    job: CreditJob
    input: Followup

@app.post("/internal/v1/credit/ask")
async def ask_credit(request: FollowupRequest, x_sarela_agent_key: str = Header(default="")):
    authorized(x_sarela_agent_key)
    from .agents.credit.followup import answer
    return {"reply": answer(request.job.completed(), request.input.message)}

class PilotSnapshot(BaseModel):
    profile: FinancialProfile
    amount: float = Field(ge=0.01, le=1000000, allow_inf_nan=False)
    term_months: int = Field(ge=1, le=120)
    consent: bool

class SnapshotRequest(BaseModel):
    job: CreditJob
    input: PilotSnapshot

@app.post("/internal/v1/credit/snapshot")
async def pilot_snapshot(request: SnapshotRequest, x_sarela_agent_key: str = Header(default="")):
    authorized(x_sarela_agent_key)
    body = request.input
    if not body.consent:
        raise HTTPException(400,"Consent required")
    snapshot = request.job.completed()
    snapshot["result"]["affordability"]=estimate(body.profile,body.amount,body.term_months)
    snapshot["result"]["simulation_amount"]=body.amount
    snapshot["result"]["simulation_term_months"]=body.term_months
    return snapshot

class ApplicationPlanRequest(BaseModel):
    job: CreditJob

_application_scans = set()

@app.post("/internal/v1/credit/application-plan")
async def credit_application_plan(request: ApplicationPlanRequest, x_sarela_agent_key: str = Header(default="")):
    authorized(x_sarela_agent_key)
    job = request.job.completed()
    from .agents.credit.autonomous_browser import discover_forms
    from .agents.credit.discovery import inspect
    if job["id"] in _application_scans or len(_application_scans) >= 2:
        raise HTTPException(429, "Scan in progress")
    _application_scans.add(job["id"])
    try:
        return await discover_forms(job, inspect)
    finally:
        _application_scans.discard(job["id"])
