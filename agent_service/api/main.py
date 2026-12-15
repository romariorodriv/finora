"""Candidate public API. Not yet a replacement for all Spring routes.

Run via uvicorn agent_service.api.main:create_app --factory on a private test port.
"""
from contextlib import asynccontextmanager
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, Field

from .accounts import AccountError, Accounts
from .config import Settings
from .database import Database
from .history import History, Status
from .security import Google
from .jobs import CreditJobs, JobError, Objective
from .applications import ApplicationAttempts, Approval
from .worker_routes import router as worker_router
from .credit_extras import router as credit_extras_router
from .privacy import router as privacy_router
from .legacy_preferences import router as legacy_router
from fastapi.exceptions import RequestValidationError
import asyncio


class LinkRequest(BaseModel):
    password: str = Field(max_length=256)


def create_app(settings=None, db=None, accounts=None, history=None, jobs=None, applications=None, queue=None, privacy=None):
    settings = settings if settings is not None else Settings.from_env()
    db = db if db is not None else Database(settings)
    accounts = accounts if accounts is not None else Accounts(db, Google(settings))
    history = history if history is not None else History(db)

    jobs = jobs if jobs is not None else CreditJobs(db)

    applications = applications if applications is not None else ApplicationAttempts(db)

    @asynccontextmanager
    async def lifespan(_):
        db.open()
        try:
            yield
        finally:
            from ..tools.browser import close_shared_browser
            try:
                await close_shared_browser()
            finally:
                db.close()

    app = FastAPI(title="Sarela API", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.include_router(worker_router(db, queue))
    app.add_middleware(CORSMiddleware, allow_origins=[settings.frontend],
                       allow_credentials=True, allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
                       allow_headers=["Content-Type", "Authorization", "Idempotency-Key"])

    @app.middleware("http")
    async def private_headers(request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.exception_handler(AccountError)
    def account_error(_, exc):
        return JSONResponse(status_code=exc.status,
                            content={"code": exc.code, "message": "No se pudo completar el acceso."})

    @app.exception_handler(JobError)
    def job_error(_, exc):
        return JSONResponse(status_code=exc.status, content={"code": exc.code, "message": "No se pudo completar la tarea."}, headers={"Retry-After": "60"} if exc.code == "RESEARCH_LIMIT" else None)

    @app.exception_handler(RequestValidationError)
    def invalid_request(_, exc):
        # Do not reflect private input values in validation errors.
        return JSONResponse(status_code=422, content={"code": "INVALID_INPUT", "message": "Revisa los datos ingresados."})

    @app.exception_handler(HTTPException)
    def http_error(_, exc):
        return JSONResponse(status_code=exc.status_code, content={
            "code": exc.detail, "message": "No se pudo completar la operación."
        })

    def origin(request: Request):
        if request.headers.get("Origin") != settings.frontend:
            raise HTTPException(403, "ORIGIN_NOT_ALLOWED")

    def current(request: Request):
        profile = accounts.profile(request.cookies.get(settings.cookie("session")))
        if profile is None:
            raise HTTPException(401, "ACCOUNT_NOT_FOUND")
        return profile

    def put_cookie(response, name, value, max_age):
        response.set_cookie(settings.cookie(name), value, max_age=max_age,
                            secure=settings.secure_cookies, httponly=True, samesite="lax", path="/")

    def clear_cookie(response, name):
        put_cookie(response, name, "", 0)

    @app.get("/api/v1/health")
    def health():
        return {"app": "Sarela", "status": "UP"}

    @app.get("/api/v1/account")
    def account(profile=Depends(current)):
        return profile

    @app.post("/api/v1/auth/google/start", dependencies=[Depends(origin)])
    def google_start(response: Response):
        url, cookie = accounts.start()
        put_cookie(response, "google_flow", cookie, 600)
        return {"authorizationUrl": url}

    @app.get("/api/v1/auth/google/callback")
    def google_callback(request: Request, code: str | None = None, state: str | None = None,
                        error: str | None = None):
        try:
            session = accounts.callback(code, state, request.cookies.get(settings.cookie("google_flow")), error)
            status = "connected" if session else "link_required"
        except AccountError as exc:
            session = None
            status = "cancelled" if exc.code == "GOOGLE_CANCELLED" else "failed"
        response = RedirectResponse(settings.frontend + "/?auth=" + status +
                                    ("" if status == "connected" else "#acceso"), status_code=303)
        if session:
            put_cookie(response, "session", session, 28800)
        if status != "link_required":
            clear_cookie(response, "google_flow")
        return response

    @app.post("/api/v1/auth/google/link", dependencies=[Depends(origin)])
    def google_link(body: LinkRequest, request: Request, response: Response):
        token = accounts.link(request.cookies.get(settings.cookie("google_flow")), body.password)
        put_cookie(response, "session", token, 28800)
        clear_cookie(response, "google_flow")
        return {"status": "LINKED"}

    @app.post("/api/v1/auth/google/logout", dependencies=[Depends(origin)])
    def logout(request: Request):
        accounts.revoke(request.cookies.get(settings.cookie("session")))
        response = Response(status_code=204)
        for name in ("session", "google_flow", "gmail_flow"):
            clear_cookie(response, name)
        return response

    @app.get("/api/v1/agents/tasks")
    def list_tasks(agent: str | None = None, status: Status | None = None,
                   page: int = Query(default=0, ge=0, le=5000), profile=Depends(current)):
        return [] if agent not in (None, "credit") else history.list(
            profile["userId"], status.value if status else None, page)

    @app.get("/api/v1/agents/tasks/{task_id}")
    def task(task_id: UUID, profile=Depends(current)):
        result = history.detail(profile["userId"], task_id)
        if result is None:
            raise HTTPException(404, "TASK_NOT_FOUND")
        return result

    @app.post("/api/v1/agents/credit/jobs", dependencies=[Depends(origin)])
    def create_job(body: Objective | None = None, idempotency_key: str | None = Header(default=None),
                   profile=Depends(current)):
        return jobs.enqueue(profile["userId"], body or Objective(), idempotency_key)

    @app.get("/api/v1/agents/credit/jobs/{task_id}")
    def get_job(task_id: str, profile=Depends(current)):
        return jobs.get(profile["userId"], task_id)

    @app.delete("/api/v1/agents/credit/jobs/{task_id}", dependencies=[Depends(origin)])
    def cancel_job(task_id: str, profile=Depends(current)):
        return jobs.cancel(profile["userId"], task_id)

    application_scans = set()

    @app.get("/api/v1/agents/credit/jobs/{task_id}/application-plan")
    async def application_plan(task_id: str, profile=Depends(current)):
        source = await asyncio.to_thread(jobs.get, profile["userId"], task_id)
        if source["state"] != "COMPLETED":
            raise HTTPException(409, "APPLICATION_BLOCKED")
        from ..agents.credit.autonomous_browser import discover_forms
        from ..agents.credit.discovery import inspect
        # This is public-only navigation. Personal data never enters this scan.
        if task_id in application_scans or len(application_scans) >= 2:
            raise HTTPException(429, "SCAN_IN_PROGRESS")
        application_scans.add(task_id)
        try:
            plan = applications.plan(source, await discover_forms(source, inspect))
            plan["attempts_supported"] = True
            return plan
        finally:
            application_scans.discard(task_id)

    @app.get("/api/v1/agents/credit/jobs/{task_id}/application-attempts")
    def application_history(task_id: str, profile=Depends(current)):
        jobs.get(profile["userId"], task_id)
        return applications.list(profile["userId"], task_id)

    @app.post("/api/v1/agents/credit/jobs/{task_id}/application-execute", dependencies=[Depends(origin)])
    async def application_execute(task_id: str, approval: Approval, profile=Depends(current)):
        return await applications.submit(profile["userId"], task_id, approval)

    app.include_router(credit_extras_router(db,current,origin))
    app.include_router(privacy_router(db,settings,current,origin,clear_cookie,privacy))
    app.include_router(legacy_router(db,settings,current,origin))
    return app
