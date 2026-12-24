"""Minimal Credit API. Public search and reviewed read; synthetic fills stay local."""
import os
from collections import OrderedDict
from threading import Lock
from time import monotonic
from uuid import uuid4
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from playwright.sync_api import Error, sync_playwright

from . import metrics
from ..observability import traced, trace_id, correlate, emit, identifier, domain, number
from ..credit.flow import discover_and_explore, rank_candidates, run_demo_flow, run_public_fill_test
from ..credit.search import search
from ..credit.memory import RouteMemory, fresh_discovery
from ..credit.public_proxy import PublicProxy


class Objective(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    amount: int = Field(gt=0, le=100_000_000)
    term_months: int = Field(gt=0, le=360)


class SearchObjective(Objective):
    fresh: StrictBool = False


class Inspection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    search_id: str = Field(min_length=32, max_length=32)
    confirmed: StrictBool
    fill_test: StrictBool = False


class Demo(Objective):
    confirmed: StrictBool


def with_browser(operation, *, public=False):
    try:
        with sync_playwright() as p:
            def launch(**options):
                browser = p.chromium.launch(headless=True, chromium_sandbox=True, **options)
                try:
                    return operation(browser)
                finally:
                    browser.close()
            if public:
                # Public research never inherits the backend's database or IA
                # credentials into Chromium. Require the public-only proxy,
                # including for loopback destinations; no direct fallback.
                safe_env = {key: os.environ[key] for key in ("PATH", "HOME", "LANG", "LC_ALL",
                            "TZ", "TMPDIR", "XDG_CACHE_HOME", "SYSTEMROOT", "TEMP", "USERPROFILE")
                            if key in os.environ}
                with PublicProxy() as proxy:
                    # Exclude the actual proxy endpoint from the DNS deny rule,
                    # without allowing websites to bypass the proxy.
                    proxy_host = urlsplit(proxy).hostname
                    return launch(proxy={"server": proxy, "bypass": "<-loopback>"},
                                  args=["--disable-quic", "--disable-background-networking",
                                        "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
                                        f"--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE {proxy_host}"],
                                  env=safe_env)
            return launch()
    except (Error, OSError):
        raise HTTPException(503, "CREDIT_BROWSER_UNAVAILABLE") from None


def router(settings, current, origin, db=None):
    api = APIRouter(prefix="/api/v1/credit")
    tracking = db if os.getenv("SARELA_CREDIT_METRICS") == "1" else None
    metrics.register(api, tracking, current, origin)
    # Synthetic tests remain separate from public read-only research.
    local = not settings.secure_cookies and os.getenv("SARELA_CREDIT_LOCAL_RESEARCH") == "1"
    public = settings.secure_cookies and os.getenv("SARELA_CREDIT_PUBLIC_RESEARCH") == "1"
    research_enabled = local or public
    memory = RouteMemory.configured() if public else None
    enabled = os.getenv("SARELA_CREDIT_SEARCH") == "1"
    lock = Lock()
    last_search = float("-inf")
    pending = OrderedDict()

    def gate():
        if not lock.acquire(blocking=False):
            raise HTTPException(429, "CREDIT_BUSY")

    @api.post("/search", dependencies=[Depends(origin)])
    @traced("credit", "search")
    def discover(body: SearchObjective, profile=Depends(current)):
        nonlocal last_search
        if not enabled:
            raise HTTPException(503, "CREDIT_SEARCH_DISABLED")
        gate()
        try:
            if monotonic() - last_search < 10:
                raise HTTPException(429, "CREDIT_COOLDOWN")
            last_search = monotonic()
            started = monotonic()
            pending.pop(profile["userId"], None)
            try:
                found = memory.discovery() if memory and not body.fresh else None
                emit("credit.memory.lookup", hit=found is not None, configured=memory is not None, fresh=body.fresh)
                if found is None:
                    found = fresh_discovery(memory, body.amount, body.term_months, search)
            except (RuntimeError, ValueError):
                key = metrics.record(tracking, profile["userId"], "CREDIT_SEARCH_FAILED", 0, started)
                raise HTTPException(502, {"code": "CREDIT_SEARCH_FAILED", "research_id": key}) from None
            candidates, _ = rank_candidates(found["candidates"] if found["status"] == "CANDIDATES_FOUND" else [])
            ticket = None
            if research_enabled and candidates:
                # Only URLs from this user's actual search; one-use, short-lived,
                # no arbitrary URL input and no personal values.
                owner = profile["userId"]
                ticket = uuid4().hex
                pending[owner] = (ticket, monotonic() + 300, body, found, trace_id())
                while len(pending) > 32:
                    pending.popitem(last=False)
            status = found["status"]
            if not candidates and status == "CANDIDATES_FOUND":
                status = "NO_REVIEWABLE_CANDIDATES"
            key = metrics.record(tracking, profile["userId"], status, len(candidates), started)
            return {"status": status, "research_id": key,
                    "candidates": candidates, "search_id": ticket,
                    "discovery_source": found.get("discovery_source", "WEB_SEARCH"),
                    "api_requests": found["api_requests"], "total_tokens": found["total_tokens"],
                    "submitted": False, "execution_enabled": False}
        finally:
            lock.release()

    @api.post("/inspect", dependencies=[Depends(origin)])
    @traced("credit", "inspect")
    def inspect(body: Inspection, profile=Depends(current)):
        if not research_enabled:
            raise HTTPException(403, "CREDIT_RESEARCH_DISABLED")
        if body.fill_test and not local:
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
            _, _, objective, found, previous_trace = entry
            correlate(previous_trace)
            def fill_candidate(browser, url, amount, term, max_pages):
                return run_public_fill_test(browser, url, amount, term, lambda *_: True,
                                            max_pages=max_pages)

            def run(browser):
                return discover_and_explore(
                    browser, objective.amount, objective.term_months,
                    lambda candidates: list(range(1, len(candidates) + 1)),
                    search_fn=lambda *_: found,
                    candidate_runner=fill_candidate if body.fill_test else None)
            result = with_browser(run, public=True) if public else with_browser(run)
            for attempt in result["attempts"]:
                emit("credit.candidate.completed", domain=domain(attempt.get("url")),
                     status=identifier(attempt.get("status")), pages_attempted=number(attempt.get("pages_attempted")),
                     api_requests=number(attempt.get("api_requests")), total_tokens=number(attempt.get("total_tokens")))
            emit("credit.inspection.result", status=identifier(result.get("status")),
                 stop_reason=identifier(result.get("stop_reason")),
                 selected_domain=domain(result.get("selected_url")))
            if memory and not body.fill_test and result["attempts"]:
                memory.remember(result["attempts"])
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
    @traced("credit", "demo")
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


