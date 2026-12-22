"""Minimal Credit API. Public search; local-only reviewed read and fixture tests."""
import os
from collections import OrderedDict
from threading import Lock
from time import monotonic
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from playwright.sync_api import Error, sync_playwright

from ..credit.flow import discover_and_explore, rank_candidates, run_demo_flow, run_public_fill_test
from ..credit.search import search


class Objective(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    amount: int = Field(gt=0, le=100_000_000)
    term_months: int = Field(gt=0, le=360)


class Inspection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    search_id: str = Field(min_length=32, max_length=32)
    confirmed: StrictBool
    fill_test: StrictBool = False


class Demo(Objective):
    confirmed: StrictBool


def with_browser(operation):
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, chromium_sandbox=True)
            try:
                return operation(browser)
            finally:
                browser.close()
    except Error:
        raise HTTPException(503, "CREDIT_BROWSER_UNAVAILABLE") from None


def router(settings, current, origin):
    api = APIRouter(prefix="/api/v1/credit")
    # Local browser diagnosis is deliberately impossible with production cookies.
    local = not settings.secure_cookies and os.getenv("SARELA_CREDIT_LOCAL_RESEARCH") == "1"
    enabled = os.getenv("SARELA_CREDIT_SEARCH") == "1"
    lock = Lock()
    last_search = float("-inf")
    pending = OrderedDict()

    def gate():
        if not lock.acquire(blocking=False):
            raise HTTPException(429, "CREDIT_BUSY")

    @api.post("/search", dependencies=[Depends(origin)])
    def discover(body: Objective, profile=Depends(current)):
        nonlocal last_search
        if not enabled:
            raise HTTPException(503, "CREDIT_SEARCH_DISABLED")
        gate()
        try:
            if monotonic() - last_search < 10:
                raise HTTPException(429, "CREDIT_COOLDOWN")
            last_search = monotonic()
            pending.pop(profile["userId"], None)
            try:
                found = search(body.amount, body.term_months)
            except (RuntimeError, ValueError):
                raise HTTPException(502, "CREDIT_SEARCH_FAILED") from None
            candidates, _ = rank_candidates(found["candidates"] if found["status"] == "CANDIDATES_FOUND" else [])
            ticket = None
            if local and candidates:
                # Only URLs from this user's actual search; one-use, short-lived,
                # no arbitrary URL input and no personal values.
                owner = profile["userId"]
                ticket = uuid4().hex
                pending[owner] = (ticket, monotonic() + 300, body, found)
                while len(pending) > 32:
                    pending.popitem(last=False)
            return {"status": found["status"] if candidates else (
                        "NO_REVIEWABLE_CANDIDATES" if found["status"] == "CANDIDATES_FOUND" else found["status"]),
                    "candidates": candidates, "search_id": ticket,
                    "api_requests": found["api_requests"], "total_tokens": found["total_tokens"],
                    "submitted": False, "execution_enabled": False}
        finally:
            lock.release()

    @api.post("/inspect", dependencies=[Depends(origin)])
    def inspect(body: Inspection, profile=Depends(current)):
        if not local:
            raise HTTPException(403, "LOCAL_RESEARCH_DISABLED")
        if not body.confirmed:
            raise HTTPException(422, "CONFIRM_REVIEWED_DESTINATIONS")
        gate()
        try:
            owner = profile["userId"]
            entry = pending.get(owner)
            if not entry or entry[0] != body.search_id or entry[1] <= monotonic():
                raise HTTPException(409, "CREDIT_SEARCH_EXPIRED")
            del pending[owner]
            _, _, objective, found = entry
            def fill_candidate(browser, url, amount, term, max_pages):
                return run_public_fill_test(browser, url, amount, term, lambda *_: True,
                                            max_pages=max_pages)

            def run(browser):
                return discover_and_explore(
                    browser, objective.amount, objective.term_months,
                    lambda candidates: list(range(1, len(candidates) + 1)),
                    search_fn=lambda *_: found,
                    candidate_runner=fill_candidate if body.fill_test else None)
            result = with_browser(run)
            research = result.get("research") or {}
            continuation = research.get("continuation")
            return {"status": result["status"], "source": research.get("source"),
                    "requirements": research.get("requirements"), "attempts": result["attempts"],
                    "fill_test": ({"status": continuation["status"],
                                   "filled_fields": continuation.get("filled_fields", []),
                                   "network_frozen": continuation.get("network_frozen", False)}
                                  if body.fill_test and continuation is not None else None),
                    "pages_attempted": result["pages_attempted"], "api_requests": result["api_requests"],
                    "total_tokens": result["total_tokens"], "submitted": False,
                    "execution_enabled": False}
        finally:
            lock.release()

    @api.post("/demo", dependencies=[Depends(origin)])
    def demo(body: Demo, profile=Depends(current)):
        if not local:
            raise HTTPException(403, "LOCAL_RESEARCH_DISABLED")
        if not body.confirmed:
            raise HTTPException(422, "CONFIRM_FIXTURE_SUBMISSION")
        gate()
        try:
            result = with_browser(lambda browser: run_demo_flow(
                browser, body.amount, body.term_months, lambda _: True,
                confirm_submit=lambda: True))
            continuation = (result.get("research") or {}).get("continuation") or {}
            return {"status": result["status"], "synthetic_data": True,
                    "fixture_submitted": result["fixture_submitted"], "submitted": False,
                    "filled_fields": continuation.get("filled_fields", []),
                    "review_fields": continuation.get("review_fields", []),
                    "api_requests": result["api_requests"], "total_tokens": result["total_tokens"]}
        finally:
            lock.release()

    return api
