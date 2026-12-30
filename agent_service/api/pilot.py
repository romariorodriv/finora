"""Daily pilot totals, server-confirmed OAuth outcomes and single-use ratings."""
import base64
import hmac
import logging
import time
from datetime import date
from os import getenv
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator

from .metrics import transaction

Tag = Annotated[str, Field(pattern=r"^[a-z0-9_-]{0,48}$")]
Product = Literal["credit", "fx", "home"]


class Tags(BaseModel):
    model_config = ConfigDict(extra="forbid")
    utm_source: Tag = ""
    utm_medium: Tag = ""
    utm_campaign: Tag = ""
    utm_content: Tag = ""


class Attribution(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product: Product
    tags: Tags = Field(default_factory=Tags)


class Start(BaseModel):
    attribution: Attribution | None = None
    receipt: str | None = Field(default=None, max_length=180)


class Feedback(Attribution):
    product: Literal["credit", "fx"]
    receipt: str = Field(max_length=180)
    helpful: StrictBool
    reason: Literal["coverage", "incorrect", "unclear", "slow", "irrelevant", "other"] | None = None
    comment: str | None = Field(default=None, max_length=500, pattern=r"^[^\x00]*$")

    @model_validator(mode="after")
    def consistent(self):
        if self.helpful and self.reason:
            raise ValueError("reason only applies to negative feedback")
        return self


def enabled():
    return getenv("SARELA_CREDIT_METRICS") == "1"


def count(conn, ctx, event):
    conn.execute("""INSERT INTO product_event_counts(day,event)
        VALUES ((now() AT TIME ZONE 'America/Lima')::date,%s)
        ON CONFLICT (day,event) DO UPDATE SET hits=product_event_counts.hits+1""",
        (f"{ctx.product}:{event}",))
    conn.execute("""INSERT INTO pilot_counts(day,product,utm_source,utm_medium,utm_campaign,utm_content,event)
        VALUES ((now() AT TIME ZONE 'America/Lima')::date,%s,%s,%s,%s,%s,%s)
        ON CONFLICT (day,product,utm_source,utm_medium,utm_campaign,utm_content,event)
        DO UPDATE SET hits=pilot_counts.hits+1""",
        (ctx.product, *ctx.tags.model_dump().values(), event))


def signature(settings, purpose, value):
    return hmac.digest(settings.encryption_key.encode(), f"pilot:{purpose}:{value}".encode(), "sha256").hex()


def receipt(settings, product, has_results):
    if not enabled():
        return {}
    value = f"{uuid4()}.{int(time.time())}.{int(has_results)}"
    return {"receipt": value + "." + signature(settings, product, value)}


def verify_receipt(settings, product, token):
    try:
        key, issued, found, mac = token.split(".")
        value = f"{key}.{issued}.{found}"
        if (0 <= time.time() - int(issued) <= 1200 and
                hmac.compare_digest(mac, signature(settings, product, value))):
            return UUID(key), found == "1"
    except (ValueError, TypeError):
        pass
    return None, False


def store_feedback(settings, db, body, reserve):
    if not enabled():
        raise HTTPException(503, "METRICS_UNAVAILABLE")
    query_id, _ = verify_receipt(settings, body.product, body.receipt)
    if not query_id:
        raise HTTPException(422, "INVALID_RECEIPT")
    reserve()
    with transaction(db) as conn:
        inserted = conn.execute("""INSERT INTO pilot_feedback
            (query_id,product,utm_source,utm_medium,utm_campaign,utm_content,helpful,reason,comment)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT (query_id) DO NOTHING RETURNING query_id""",
            (query_id, body.product, *body.tags.model_dump().values(), body.helpful,
             body.reason, (body.comment or "").strip() or None)).fetchone()
        if not inserted:
            raise HTTPException(409, "ALREADY_RATED")
        count(conn, body, "feedback_yes" if body.helpful else "feedback_no")
    return {"stored": True}


def flow_cookie(settings, flow, body):
    ctx = body.attribution
    _, found = verify_receipt(settings, ctx.product, body.receipt or "")
    # Keep only the fact a verified non-empty preview preceded this flow.
    payload = str(int(found)) + base64.urlsafe_b64encode(ctx.model_dump_json().encode()).decode()
    return payload + "." + signature(settings, "oauth", flow + ":" + payload)


def finish(settings, db, request, event):
    # OAuth success must not depend on analytics availability. The existing
    # account flow verifies and consumes state before this function runs.
    token = request.cookies.get(settings.cookie("pilot"))
    flow = request.cookies.get(settings.cookie("google_flow"))
    if not token or not flow or not enabled():
        return
    try:
        payload, _, mac = token.partition(".")
        if not hmac.compare_digest(mac, signature(settings, "oauth", flow + ":" + payload)):
            return
        ctx = Attribution.model_validate_json(base64.urlsafe_b64decode(payload[1:]))
        with transaction(db) as conn:
            count(conn, ctx, event)
            if payload[0] == "1" and event == "signup_completed":
                count(conn, ctx, "signup_after_result")
    except Exception:
        logging.getLogger(__name__).warning("Pilot conversion unavailable")


def register(app, db, current):
    register_admin(app, db, current)
    @app.get("/api/v1/credit/metrics/pilot")
    def report(product: Product, campaign: Tag | None = None, start: date | None = None,
               end: date | None = None, offset: int = Query(0, ge=0), profile=Depends(current)):
        if profile["role"] != "ADMIN":
            raise HTTPException(403, "ADMIN_REQUIRED")
        if not enabled():
            raise HTTPException(503, "METRICS_UNAVAILABLE")
        filters = """product=%s AND (%s::text IS NULL OR utm_campaign=%s)
            AND day BETWEEN coalesce(%s::date,(now() AT TIME ZONE 'America/Lima')::date-29)
            AND coalesce(%s::date,(now() AT TIME ZONE 'America/Lima')::date)"""
        args = (product, campaign, campaign, start, end)
        with transaction(db) as conn:
            events = conn.execute(f"""SELECT utm_source,utm_medium,utm_campaign,utm_content,event,sum(hits)::bigint hits
                FROM pilot_counts WHERE {filters} GROUP BY 1,2,3,4,5 ORDER BY 1,2,3,4,5""", args).fetchall()
            feedback = conn.execute(f"""SELECT * FROM (SELECT *,
                (created_at AT TIME ZONE 'America/Lima')::date AS day FROM pilot_feedback) f
                WHERE {filters} ORDER BY created_at DESC,query_id LIMIT 100 OFFSET %s""", (*args, offset)).fetchall()
        return {"events": events, "feedback": feedback}



def _admin_only(profile):
    if profile["role"] != "ADMIN":
        raise HTTPException(403, "ADMIN_REQUIRED")


def _report_dates(start, end):
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    today = datetime.now(ZoneInfo("America/Lima")).date()
    end = end or today
    start = start or end - timedelta(days=29)
    if start > end or (end - start).days > 365:
        raise HTTPException(422, "INVALID_DATE_RANGE")
    return start, end


def _report_filters(product, campaign, source, traffic, start, end):
    filters = ["day BETWEEN %s AND %s"]
    args = [start, end]
    for column, value in (("product", product), ("utm_campaign", campaign), ("utm_source", source)):
        if value is not None:
            filters.append(f"{column}=%s")
            args.append(value)
    # Explicit tags only: untagged manual tests cannot be identified.
    qa = "(utm_campaign ~ '^(qa|test|internal)(_|-|$)' OR utm_source IN ('qa','test','internal'))"
    if traffic != "all":
        filters.append(qa if traffic == "qa" else f"NOT {qa}")
    return " AND ".join(filters), tuple(args)


def register_admin(app, db, current):
    """Read-only pilot dashboard, separate from legacy lifetime metrics."""
    @app.get("/api/v1/admin/pilot")
    def admin_pilot(product: Product | None = None, campaign: Tag | None = None,
                    source: Tag | None = None,
                    traffic: Literal["external", "qa", "all"] = "external",
                    start: date | None = None, end: date | None = None,
                    offset: int = Query(0, ge=0, le=100000), profile=Depends(current)):
        _admin_only(profile)
        if not enabled():
            raise HTTPException(503, "METRICS_UNAVAILABLE")
        start, end = _report_dates(start, end)
        filters, args = _report_filters(product, campaign, source, traffic, start, end)
        options_filter, options_args = _report_filters(product, None, None, traffic, start, end)
        with transaction(db) as conn:
            events = conn.execute(f"""SELECT product,utm_source,utm_medium,utm_campaign,
                event,sum(hits)::bigint AS hits
                FROM pilot_counts WHERE {filters} GROUP BY 1,2,3,4,5 ORDER BY 1,2,3,4,5
                LIMIT 10001""", args).fetchall()
            if len(events) > 10000:
                raise HTTPException(422, "REPORT_TOO_LARGE")
            feedback = conn.execute(f"""SELECT created_at,product,utm_source,utm_medium,
                utm_campaign,utm_content,helpful,reason,comment FROM
                (SELECT *, (created_at AT TIME ZONE 'America/Lima')::date AS day FROM pilot_feedback) f
                WHERE {filters} ORDER BY created_at DESC,query_id LIMIT 51 OFFSET %s""",
                (*args, offset)).fetchall()
            options = conn.execute(f"""SELECT DISTINCT utm_source,utm_campaign
                FROM pilot_counts WHERE {options_filter} ORDER BY 1,2 LIMIT 200""", options_args).fetchall()
        return {"start": start, "end": end, "events": events, "feedback": feedback[:50],
                "has_more_feedback": len(feedback) > 50, "options": options}

    @app.get("/api/v1/admin/users")
    def admin_users(offset: int = Query(0, ge=0, le=100000), profile=Depends(current)):
        _admin_only(profile)
        with transaction(db) as conn:
            total = conn.execute("SELECT count(*) AS total FROM app_users").fetchone()["total"]
            users = conn.execute("""SELECT email,role,created_at
                FROM app_users ORDER BY created_at DESC,id DESC LIMIT 51 OFFSET %s""",
                (offset,)).fetchall()
        return {"total": total, "users": users[:50], "has_more": len(users) > 50}

    @app.get("/api/v1/admin/credit-feedback")
    def admin_credit_feedback(start: date | None = None, end: date | None = None,
                              offset: int = Query(0, ge=0, le=100000), profile=Depends(current)):
        _admin_only(profile)
        start, end = _report_dates(start, end)
        with transaction(db) as conn:
            rows = conn.execute("""SELECT rated_at AS created_at,helpful,reason,comment
                FROM credit_research WHERE rated_at IS NOT NULL
                AND (rated_at AT TIME ZONE 'America/Lima')::date BETWEEN %s AND %s
                ORDER BY rated_at DESC,id LIMIT 51 OFFSET %s""", (start, end, offset)).fetchall()
        return {"start": start, "end": end, "feedback": rows[:50], "has_more": len(rows)>50}
