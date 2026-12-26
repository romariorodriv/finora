"""Public API: accounts, Google login and account privacy."""
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, Field

from . import pilot
from .accounts import AccountError, Accounts
from .config import Settings
from .database import Database
from .security import Google
from .privacy import PrivacyError, router as privacy_router
from .credit import router as credit_router
from .money import router as money_router
from .public import router as public_router
from fastapi.exceptions import RequestValidationError


class LinkRequest(BaseModel):
    password: str = Field(max_length=256)


def create_app(settings=None, db=None, accounts=None, privacy=None):
    settings = settings if settings is not None else Settings.from_env()
    db = db if db is not None else Database(settings)
    accounts = accounts if accounts is not None else Accounts(db, Google(settings))
    @asynccontextmanager
    async def lifespan(_):
        db.open()
        try:
            yield
        finally:
            db.close()

    app = FastAPI(title="Sarela API", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(CORSMiddleware, allow_origins=[settings.frontend],
                       allow_credentials=True, allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
                       allow_headers=["Content-Type", "Authorization"])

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

    @app.exception_handler(PrivacyError)
    def privacy_error(_, exc):
        return JSONResponse(status_code=exc.status, content={"code": exc.code, "message": "No se pudo completar la operación."})

    @app.exception_handler(RequestValidationError)
    def invalid_request(_, exc):
        # Do not reflect private input values in validation errors.
        return JSONResponse(status_code=422, content={"code": "INVALID_INPUT", "message": "Revisa los datos ingresados."})

    @app.exception_handler(HTTPException)
    def http_error(_, exc):
        return JSONResponse(status_code=exc.status_code, content={
            **(exc.detail if isinstance(exc.detail, dict) and exc.detail.get("code") == "CREDIT_SEARCH_FAILED"
               else {"code": exc.detail}), "message": "No se pudo completar la operación."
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
    def google_start(response: Response, body: pilot.Start | None = None):
        url, cookie = accounts.start()
        put_cookie(response, "google_flow", cookie, 600)
        if body and body.attribution and pilot.enabled():
            put_cookie(response, "pilot", pilot.flow_cookie(settings, cookie, body), 600)
        else:
            clear_cookie(response, "pilot")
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
                                    (("&new=1" if getattr(session, "created", False) is True else "") if status == "connected" else "#acceso"), status_code=303)
        if session:
            put_cookie(response, "session", session, 28800)
            pilot.finish(settings, db, request, "signup_completed" if getattr(session, "created", False) is True else "login_completed")
        if status != "link_required":
            clear_cookie(response, "pilot")
            clear_cookie(response, "google_flow")
        return response

    @app.post("/api/v1/auth/google/link", dependencies=[Depends(origin)])
    def google_link(body: LinkRequest, request: Request, response: Response):
        token = accounts.link(request.cookies.get(settings.cookie("google_flow")), body.password)
        put_cookie(response, "session", token, 28800)
        clear_cookie(response, "google_flow")
        pilot.finish(settings, db, request, "login_completed")
        clear_cookie(response, "pilot")
        return {"status": "LINKED"}

    @app.post("/api/v1/auth/google/logout", dependencies=[Depends(origin)])
    def logout(request: Request):
        accounts.revoke(request.cookies.get(settings.cookie("session")))
        response = Response(status_code=204)
        for name in ("session", "google_flow", "gmail_flow", "pilot"):
            clear_cookie(response, name)
        return response

    app.include_router(privacy_router(db,settings,current,origin,clear_cookie,privacy))
    app.include_router(credit_router(settings, current, origin, db))
    app.include_router(money_router(db, current, origin))
    pilot.register(app, db, current)
    app.include_router(public_router(settings, db, origin))
    return app

