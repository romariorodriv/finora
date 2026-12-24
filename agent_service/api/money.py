"""Authenticated MoneyCambio API, separate from Credit."""
from decimal import Decimal
from os import getenv
from threading import Lock
from time import monotonic
from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator
from ..money import alerts, quotes, discovery
from ..observability import traced, emit


class Pair(BaseModel):
    currency: str = Field(pattern=r"^[A-Z]{3}$", min_length=3, max_length=3)
    counter: str = Field(default="PEN", pattern=r"^[A-Z]{3}$", min_length=3, max_length=3)

    @model_validator(mode="after")
    def distinct(self):
        if self.currency == self.counter:
            raise ValueError("currency pair")
        return self


class Comparison(Pair):
    side: Literal["BUY", "SELL"]
    amount: Decimal = Field(gt=0, le=1000000, max_digits=9, decimal_places=2)


class AlertRequest(Pair):
    side: Literal["BUY", "SELL"]
    condition: Literal["LTE", "GTE"]
    target: Decimal = Field(gt=0, le=100000, max_digits=12, decimal_places=6)
    channel: Literal["APP", "EMAIL"]


def router(db, current, origin):
    api = APIRouter(prefix="/api/v1/money")
    lock = Lock()
    last_discovery = float("-inf")

    def enabled():
        if getenv("SARELA_MONEY_ENABLED") != "1":
            raise HTTPException(503, "MONEY_DISABLED")

    def alert_enabled():
        enabled()
        if getenv("SARELA_MONEY_ALERTS") != "1":
            raise HTTPException(503, "MONEY_ALERTS_DISABLED")

    @api.get("/capabilities")
    def capabilities(profile=Depends(current)):
        active = getenv("SARELA_MONEY_ENABLED") == "1"
        tracking = active and getenv("SARELA_MONEY_ALERTS") == "1"
        return {"enabled": active, "alerts": tracking, "email": tracking and alerts.email_ready(),
                "discovery": active and getenv("SARELA_MONEY_DISCOVERY") == "1", "whatsapp": False}

    @api.post("/compare", dependencies=[Depends(origin), Depends(enabled)])
    @traced("money", "compare")
    def compare(body: Comparison, profile=Depends(current)):
        data = quotes.snapshot(body.currency, body.counter)
        rows = quotes.compare(data, body.side, body.amount)
        emit("money.comparison", sources_checked=data["sources_checked"], candidate_count=len(rows))
        # Preserve exact decimal values on the wire rather than binary floats.
        wire = [{k: str(v) if isinstance(v, Decimal) else v for k,v in row.items()} for row in rows]
        return {"status": "QUOTES_FOUND" if rows else "NO_QUOTES", "quotes": wire,
                "unavailable": data["unavailable"], "sources_checked": data["sources_checked"],
                "api_requests": 0, "total_tokens": 0}

    @api.post("/discover", dependencies=[Depends(origin), Depends(enabled)])
    @traced("money", "discovery")
    def discover(body: Pair, profile=Depends(current)):
        nonlocal last_discovery
        if getenv("SARELA_MONEY_DISCOVERY") != "1":
            raise HTTPException(503, "MONEY_DISCOVERY_DISABLED")
        with lock:
            if monotonic() - last_discovery < 30:
                raise HTTPException(429, "MONEY_DISCOVERY_COOLDOWN")
            last_discovery = monotonic()
        try:
            return discovery.discover(body.currency, body.counter)
        except RuntimeError:
            raise HTTPException(502, "MONEY_DISCOVERY_FAILED") from None

    @api.get("/alerts", dependencies=[Depends(alert_enabled)])
    def list_alerts(profile=Depends(current)):
        return [{k: str(v) if isinstance(v, Decimal) else v for k,v in row.items()}
                for row in alerts.list_alerts(db, profile["userId"])]

    @api.post("/alerts", dependencies=[Depends(origin), Depends(alert_enabled)])
    def create_alert(body: AlertRequest, profile=Depends(current)):
        if not any(s[2] != "dxp" or body.side == "BUY" for s in quotes.eligible(body.currency, body.counter)):
            raise HTTPException(422, "MONEY_PAIR_UNSUPPORTED")
        if body.channel == "EMAIL" and not alerts.email_ready():
            raise HTTPException(503, "MONEY_EMAIL_DISABLED")
        row = alerts.create(db, profile["userId"], body)
        if row is None:
            raise HTTPException(429, "MONEY_ALERT_LIMIT")
        return {k: str(v) if isinstance(v, Decimal) else v for k,v in row.items()}

    @api.delete("/alerts/{alert_id}", dependencies=[Depends(origin), Depends(alert_enabled)], status_code=204)
    def cancel_alert(alert_id: UUID, profile=Depends(current)):
        if not alerts.cancel(db, profile["userId"], alert_id):
            raise HTTPException(404, "MONEY_ALERT_NOT_FOUND")

    return api
