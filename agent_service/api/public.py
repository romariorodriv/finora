"""Read-only previews. Anonymous routes must never invoke a model or browser."""
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
from os import getenv, urandom
from threading import BoundedSemaphore, Lock
from time import monotonic
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict
from psycopg import Error

from . import pilot
from .credit import Objective
from .money import Comparison
from ..credit.memory import RouteMemory, VERIFIED
from ..credit.browser import public_host
from ..money import quotes


class PreviewBudget:
    """Bounded per-worker quotas. IP keys are salted, never persisted or logged."""
    def __init__(self):
        self.lock = Lock()
        self.salt = urandom(32)
        self.day = monotonic()
        self.minute = self.day
        self.daily = Counter()
        self.global_hits = Counter()

    def reserve(self, product, session, host):
        now = monotonic()
        ip = sha256(self.salt + host.encode()).hexdigest()
        keys = ((product, "session", session), (product, "network", ip))
        limits = (1, 8) if product == "credit" else (12, 60)
        with self.lock:
            if now - self.day >= 86400:
                self.day = now
                self.daily.clear()
            if now - self.minute >= 60:
                self.minute = now
                self.global_hits.clear()
            if (self.global_hits[product] >= 30 or
                    any(self.daily[k] >= limit for k, limit in zip(keys, limits)) or
                    len(self.daily) + sum(k not in self.daily for k in keys) > 8192):
                raise HTTPException(429, "PUBLIC_LIMIT")
            self.global_hits[product] += 1
            for k in keys:
                self.daily[k] += 1


class PublicComparison(Comparison):
    model_config = ConfigDict(extra="forbid")


class Event(pilot.Attribution):
    model_config = ConfigDict(extra="forbid")
    attempt: UUID | None = None
    visit: UUID
    event: Literal["landing_view", "visit_started_query", "visit_got_result", "product_view", "preview_started", "preview_completed",
                   "preview_empty", "preview_failed", "result_source_clicked",
                   "signup_cta_clicked", "signup_started", "result_viewed",
                   "advanced_action_completed", "comparable_result"]
    acquisition: Literal["direct", "google", "meta", "other"] = "direct"


def router(settings, db, origin):
    api = APIRouter(prefix="/api/v1/public", dependencies=[Depends(origin)])
    budget = PreviewBudget()
    fx_slots = BoundedSemaphore(2)
    event_lock = Lock()
    events_seen = set()
    events_window = monotonic()
    event_minute = events_window
    event_hits = 0

    def flag(name):
        if getenv("SARELA_PUBLIC_" + name) != "1":
            raise HTTPException(503, "PUBLIC_DISABLED")

    def reserve(request, response, product):
        name = settings.cookie("preview")
        try:
            session = str(UUID(request.cookies.get(name, "")))
        except ValueError:
            session = str(uuid4())
        # Uvicorn's trusted-proxy configuration supplies client.host. Do not
        # read arbitrary X-Forwarded-For headers directly.
        budget.reserve(product, session, request.client.host if request.client else "unknown")
        response.set_cookie(name, session, max_age=86400, secure=settings.secure_cookies,
                            httponly=True, samesite="lax", path="/")

    @api.post("/credit/preview")
    def credit(body: Objective, request: Request, response: Response):
        flag("CREDIT")
        if getenv("SARELA_CREDIT_SEARCH") != "1":
            raise HTTPException(503, "PUBLIC_DISABLED")
        reserve(request, response, "credit")
        memory = RouteMemory.configured()
        records = memory.records() if memory else []
        candidates, domains = [], set()
        for row in sorted(records, key=lambda r: r["checked_at"], reverse=True):
            domain = public_host(row["url"])
            if row["status"] not in VERIFIED or domain in domains:
                continue
            domains.add(domain)
            candidates.append({"domain": domain, "url": row["url"],
                               "title": "Canal de crédito · " + domain,
                               "checked_at": datetime.fromtimestamp(row["checked_at"], timezone.utc).isoformat()})
            if len(candidates) == 3:
                break
        return {**pilot.receipt(settings, "credit", bool(candidates)), "status": "CANDIDATES_FOUND" if candidates else "NO_REVIEWABLE_CANDIDATES",
                "candidates": candidates, "discovery_source": "MEMORY",
                "api_requests": 0, "total_tokens": 0, "submitted": False,
                "execution_enabled": False, "search_id": None}

    @api.post("/fx/compare")
    def fx(body: PublicComparison, request: Request, response: Response):
        flag("FX")
        if getenv("SARELA_MONEY_ENABLED") != "1":
            raise HTTPException(503, "PUBLIC_DISABLED")
        if (body.currency, body.counter) != ("USD", "PEN"):
            raise HTTPException(422, "PUBLIC_PAIR_UNSUPPORTED")
        if not fx_slots.acquire(blocking=False):
            raise HTTPException(429, "PUBLIC_BUSY")
        try:
            reserve(request, response, "fx")
            data = quotes.snapshot(body.currency, body.counter)
            rows = quotes.compare(data, body.side, body.amount)
            wire = [{k: str(v) if isinstance(v, Decimal) else v for k, v in row.items()} for row in rows]
            return {**pilot.receipt(settings, "fx", bool(rows)), "status": "QUOTES_FOUND" if rows else "NO_QUOTES", "quotes": wire,
                    "sources_checked": data["sources_checked"], "unavailable": data["unavailable"],
                    "api_requests": 0, "total_tokens": 0}
        finally:
            fx_slots.release()

    def reserve_write(key=None):
        nonlocal events_window, event_minute, event_hits
        now = monotonic()
        with event_lock:
            if now - events_window >= 86400:
                events_seen.clear()
                events_window = now
            if now - event_minute >= 60:
                event_hits = 0
                event_minute = now
            if key in events_seen:
                return False
            # A visit is credited once per stage, not once per click. A global
            # cap bounds storage writes even if fabricated IDs are sent.
            if event_hits >= 300 or len(events_seen) >= 16384:
                raise HTTPException(429, "EVENT_LIMIT")
            event_hits += 1
            if key is not None:
                events_seen.add(key)
            return True

    @api.post("/feedback", status_code=201)
    def feedback(body: pilot.Feedback):
        return pilot.store_feedback(settings, db, body, reserve_write)

    @api.post("/events", status_code=204)
    def event(body: Event):
        if not pilot.enabled():
            return Response(status_code=204)
        if (body.product == "home") != (body.event == "landing_view"):
            raise HTTPException(422, "INVALID_PRODUCT")
        per_query = body.event.startswith("preview_") or body.event in {
            "result_viewed", "result_source_clicked", "comparable_result"}
        key = (body.visit, body.product, body.event, body.attempt if per_query else None)
        if not reserve_write(key):
            return Response(status_code=204)
        try:
            with db.tx() as conn:
                pilot.count(conn, body, body.event)
                if body.event == "product_view":
                    conn.execute("""INSERT INTO product_event_counts(day,event)
                        VALUES ((now() AT TIME ZONE 'America/Lima')::date,%s)
                        ON CONFLICT (day,event) DO UPDATE SET hits=product_event_counts.hits+1""",
                        (f"{body.product}:acquisition:{body.acquisition}",))
        except Error:
            with event_lock:
                events_seen.discard(key)
            raise HTTPException(503, "METRICS_UNAVAILABLE") from None
        return Response(status_code=204)

    return api
