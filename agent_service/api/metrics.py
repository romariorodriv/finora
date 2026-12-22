"""Aggregate MVP measurements. Never pass a goal, browser ticket, URL or prompt here."""
from contextlib import contextmanager
import logging
from threading import Lock
from time import monotonic
from typing import Literal
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from psycopg import Error

LOG = logging.getLogger(__name__)


class Rating(BaseModel):
    model_config = ConfigDict(extra="forbid")
    research_id: UUID
    helpful: StrictBool
    reason: Literal["found", "incomplete", "irrelevant", "slow", "different", "other", "incorrect"] | None = None
    comment: str | None = Field(default=None, max_length=500, pattern=r"^[^\x00]*$")


class Event(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event: Literal["landing_view", "credit_cta_click", "credit_demo_view", "signup_started",
                   "signup_completed", "credit_search_started", "credit_search_completed",
                   "credit_search_failed", "credit_source_clicked", "credit_feedback_submitted",
                   "credit_repeat_search"]


@contextmanager
def transaction(db):
    try:
        with db.tx() as conn:
            yield conn
    except Error:
        raise HTTPException(503, "METRICS_UNAVAILABLE") from None


def record(db, owner, status, results, started):
    if db is None:
        return None
    key = uuid4()
    try:
        with transaction(db) as conn:
            conn.execute("""
                INSERT INTO credit_research(id,user_id,status,results,elapsed_ms)
                VALUES (%s,%s,%s,%s,%s)
            """, (key, owner, status, results, round((monotonic() - started) * 1000)))
        return str(key)
    except HTTPException:
        LOG.warning("Credit metrics unavailable")
        return None


# Empty searches completed successfully. Denied/invalid requests never started.
SUMMARY = """
    count(*) AS total,
    count(*) FILTER (WHERE status NOT IN
        ('CANDIDATES_FOUND','NO_CITATIONS','NO_REVIEWABLE_CANDIDATES')) AS failed,
    count(*) FILTER (WHERE helpful) AS positive,
    count(*) FILTER (WHERE NOT helpful) AS negative,
    round(avg(elapsed_ms))::int AS average_ms
"""


def register(api, db, current, origin):
    # Fixed storage cardinality and per-process write budget, no client identifiers.
    guard = Lock()
    window, hits = monotonic(), 0

    @api.post("/events", dependencies=[Depends(origin)], status_code=204)
    def event(body: Event):
        nonlocal window, hits
        if db is None:
            return Response(status_code=204)
        with guard:
            if monotonic() - window >= 60:
                window, hits = monotonic(), 0
            if hits >= 600:
                raise HTTPException(429, "EVENT_LIMIT")
            hits += 1
        with transaction(db) as conn:
            conn.execute("""INSERT INTO product_event_counts(day,event)
                VALUES ((now() AT TIME ZONE 'America/Lima')::date,%s)
                ON CONFLICT (day,event) DO UPDATE SET hits=product_event_counts.hits+1""", (body.event,))
        return Response(status_code=204)

    @api.post("/feedback", dependencies=[Depends(origin)], status_code=204)
    def rate(body: Rating, profile=Depends(current)):
        if db is None:
            raise HTTPException(503, "METRICS_UNAVAILABLE")
        with transaction(db) as conn:
            updated = conn.execute("""
                UPDATE credit_research SET helpful=%s,reason=%s,comment=%s,rated_at=now()
                WHERE id=%s AND user_id=%s AND rated_at IS NULL RETURNING id
            """, (body.helpful, body.reason, (body.comment or "").strip() or None,
                  body.research_id, profile["userId"])).fetchone()
            if not updated:
                raise HTTPException(409, "RATING_UNAVAILABLE")
        return Response(status_code=204)

    @api.get("/metrics")
    def dashboard(profile=Depends(current)):
        if profile["role"] != "ADMIN":
            raise HTTPException(403, "ADMIN_REQUIRED")
        if db is None:
            raise HTTPException(503, "METRICS_UNAVAILABLE")
        with transaction(db) as conn:
            total = conn.execute(f"SELECT {SUMMARY} FROM credit_research").fetchone()
            days = conn.execute(f"""SELECT (created_at AT TIME ZONE 'America/Lima')::date AS day,
                {SUMMARY} FROM credit_research GROUP BY 1 ORDER BY 1 DESC LIMIT 30""").fetchall()
            reasons = conn.execute("""SELECT coalesce(reason,'unspecified') AS reason, count(*) AS hits
                FROM credit_research WHERE NOT helpful GROUP BY 1 ORDER BY 2 DESC""").fetchall()
            events = conn.execute("""SELECT event,sum(hits)::bigint AS hits
                FROM product_event_counts GROUP BY 1 ORDER BY 1""").fetchall()
        return {"summary": total, "days": days, "reasons": reasons, "events": events}
