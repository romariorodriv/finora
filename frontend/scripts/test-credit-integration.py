"""Production Angular build + loopback Java/H2 + real FastAPI with synthetic web/model fixtures."""
import asyncio
from contextlib import ExitStack, contextmanager
from datetime import date
from functools import partial
import hashlib
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright
import uvicorn

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from agent_service.main import app
from agent_service.core.research import current_budget
from agent_service.tools import browser as browser_module


class QuietAssets(SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass


@contextmanager
def assets():
    directory = ROOT / "frontend/dist/frontend/browser"
    if not (directory / "index.html").is_file():
        raise RuntimeError("Build frontend before running integration")
    with ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietAssets, directory=directory)) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


def wait_until(check, message):
    deadline = time.monotonic() + 25
    while time.monotonic() < deadline:
        if check():
            return
        time.sleep(0.15)
    raise RuntimeError(message)


def free_port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


@contextmanager
def agent(port):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", port))
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
        thread = threading.Thread(target=lambda: server.run(sockets=[listener]), daemon=True)
        thread.start()
        try:
            wait_until(lambda: server.started, "Synthetic FastAPI did not start")
            yield f"http://127.0.0.1:{port}"
        finally:
            server.should_exit = True
            thread.join(timeout=10)


@contextmanager
def java(origin, agent_url, key, worker_key, session, port):
    jar = ROOT / "backend/target/finora-mvp-0.1.0.jar"
    if not jar.is_file():
        raise RuntimeError("Package backend before running integration")
    endpoint = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryDirectory(prefix="sarela-credit-it-") as directory:
        seed = Path(directory) / "seed.sql"
        digest = hashlib.sha256(session.encode()).hexdigest()
        seed.write_text(
            "INSERT INTO app_users(id,name,email,password_hash,role,created_at) "
            "VALUES (101,'QA Credit','qa-credit@example.invalid','unused','USER',CURRENT_TIMESTAMP);\n"
            "INSERT INTO account_sessions(token_hash,user_id,expires_at,created_at) "
            f"VALUES ('{digest}',101,TIMESTAMP '2099-01-01 00:00:00',CURRENT_TIMESTAMP);\n",
            encoding="utf-8",
        )
        settings = {
            "SERVER_ADDRESS": "127.0.0.1", "SERVER_PORT": str(port), "SPRING_PROFILES_ACTIVE": "",
            "SPRING_DATASOURCE_URL": "jdbc:h2:mem:sarela-credit-it;MODE=PostgreSQL",
            "SPRING_DATASOURCE_USERNAME": "sa", "SPRING_DATASOURCE_PASSWORD": "",
            "SPRING_JPA_HIBERNATE_DDL_AUTO": "create-drop",
            "SPRING_JPA_DEFER_DATASOURCE_INITIALIZATION": "true",
            "SPRING_SQL_INIT_MODE": "always", "SPRING_SQL_INIT_DATA_LOCATIONS": seed.as_uri(),
            "FRONTEND_BASE_URL": origin, "CORS_ALLOWED_ORIGIN": origin,
            "AUTH_SECURE_COOKIES": "false", "DEMO_DATA": "false", "APP_CATEGORIES_SEED_DEFAULTS": "true", "SARELA_GMAIL_ENABLED": "false",
            "SARELA_AGENT_URL": agent_url, "SARELA_AGENT_INTERNAL_KEY": key,
            "SARELA_TASK_WORKER_KEY": worker_key,
            "SARELA_TASK_LEASE_SECONDS": "6", "SARELA_TASK_RETRY_SECONDS": "1",
            "JWT_SECRET": secrets.token_hex(32), "TOKEN_ENCRYPTION_KEY": secrets.token_hex(32),
        }
        # Supply only system process settings and the synthetic test configuration.
        system = {name: os.environ[name] for name in ("PATH", "SystemRoot", "TEMP", "TMP", "HOME") if name in os.environ}
        executable = str(Path(os.environ["JAVA_HOME"]) / "bin/java") if "JAVA_HOME" in os.environ else "java"
        log = Path(directory) / "java.log"
        with log.open("wb") as output:
            process = subprocess.Popen([executable, "-jar", str(jar)], cwd=directory,
                                       env={**system, **settings}, stdout=output, stderr=output)
            try:
                def ready():
                    if process.poll() is not None:
                        raise RuntimeError("Disposable Java process exited before readiness")
                    try:
                        with urlopen(endpoint + "/api/v1/health", timeout=0.5) as response:
                            return response.status == 200
                    except OSError:
                        return False
                wait_until(ready, "Disposable Java did not start")
                yield endpoint
            except RuntimeError:
                for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
                    if "Caused by:" in line or "Description:" in line:
                        # Avoid emitting configured credentials or session values.
                        print(line.replace(key, "[redacted]").replace(worker_key, "[redacted]")
                              .replace(session, "[redacted]").replace(digest, "[redacted]"))
                raise
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()


def smoke_api(endpoint, origin, session):
    def call(path, body=None):
        headers = {"Cookie": f"sarela_session={session}", "Origin": origin, "Content-Type": "application/json"}
        data = json.dumps(body).encode() if body is not None else None
        with urlopen(Request(endpoint + "/api/v1" + path, data=data, headers=headers,
                             method="POST" if data else "GET"), timeout=5) as response:
            return json.load(response)
    assert call("/account")["email"] == "qa-credit@example.invalid"
    transaction = call("/transactions", {
        "description": "Synthetic test transaction", "merchant": "QA",
        "amount": 42, "date": date.today().isoformat(), "category": "Suscripciones",
        "type": "EXPENSE", "recurring": True, "currency": "PEN",
    })
    assert call("/transactions/history")["items"][0]["id"] == transaction["id"]
    assert call("/dashboard")["expenses"] == 42
    print("PASS Java session, transaction history and dashboard on disposable H2")


def durable_debt(endpoint, origin, session, task_id=None):
    headers = {"Cookie": f"sarela_session={session}", "Origin": origin, "Content-Type": "application/json",
               "Idempotency-Key": "durable-debt-smoke"}
    url = endpoint + "/api/v1/agents/debt/jobs"
    if task_id is None:
        body = json.dumps({"debts": [{"label": "QA", "balance": 100, "payment": 10}]}).encode()
        with urlopen(Request(url, data=body, headers=headers), timeout=5) as response:
            snapshot = json.load(response)
        assert snapshot["state"] == "QUEUED", snapshot["state"]
        return snapshot["id"]

    def completed():
        with urlopen(Request(url + "/" + task_id, headers=headers), timeout=5) as response:
            snapshot = json.load(response)
        if snapshot["state"] == "COMPLETED":
            assert snapshot["result"]["total"] == 100
            return True
        assert snapshot["state"] in {"QUEUED", "INVESTIGATING"}, snapshot["state"]
        return False

    wait_until(completed, "Worker did not recover a debt task submitted before FastAPI started")
    print("PASS persisted debt completed after the submitting connection closed and FastAPI restarted")


def recover_credit(stack, endpoint, origin, session, agent_port):
    url = endpoint + "/api/v1/agents/credit/jobs"
    headers = {"Cookie": f"sarela_session={session}", "Origin": origin, "Content-Type": "application/json",
               "Idempotency-Key": "durable-credit-checkpoint"}
    body = json.dumps({"amount": 2500, "purpose": "housing", "research_only": True}).encode()
    with urlopen(Request(url, data=body, headers=headers), timeout=5) as response:
        job = json.load(response)
    first = "https://one.example/prestamo"
    second = "https://two.example/prestamo"
    confirmed = threading.Event()
    inspected = []
    searches = []

    async def market(_objective, **_options):
        searches.append(True)
        budget = current_budget.get()
        ticket = await budget.authorize("search")
        await budget.settle(ticket, kind="search", total_tokens=1234)
        return {"leads": [{"url": first}, {"url": second}], "search_requests": 1,
                "stop_reason": "FINISHED", "refinement_stop_reason": "SATURATION"}

    async def inspect(source, _objective):
        inspected.append(source)
        if source == second and not confirmed.is_set():
            budget = current_budget.get()
            while not (budget.checkpoint or {}).get("visited"):
                await asyncio.sleep(0.02)
            assert await budget.authorize("model")
            confirmed.set()
            await asyncio.Future()
        return {"url": source, "status": "CHANNEL_REVIEW_REQUIRED", "fields": [], "observed_forms": [],
                "navigation": {"stop_reason": "FINISHED", "errors": [], "page_urls": [source],
                               "domains_visited": 1, "pages_inspected": 1},
                "public_evidence": [{"kind": "amount", "source": source, "text": "Desde S/ 1000"}]}

    with patch("agent_service.agents.credit.discovery.research_market", market), \
         patch("agent_service.agents.credit.discovery.inspect", inspect):
        with agent(agent_port):
            wait_until(confirmed.is_set, "Credit did not persist evidence and a pending reservation")
        stack.enter_context(agent(agent_port))

        def completed():
            with urlopen(Request(url + "/" + job["id"], headers=headers), timeout=5) as response:
                snapshot = json.load(response)
            if snapshot["state"] == "COMPLETED":
                usage = snapshot["result"]["research_usage"]
                assert usage["attempt"] == 2 and usage["calls"] == 2
                assert usage["reported_tokens"] == 1234 and usage["interrupted_calls"] == 1
                assert snapshot["result"]["browser_metrics"]["pages_inspected"] == 2
                return True
            assert snapshot["state"] in {"QUEUED", "INVESTIGATING"}, snapshot["state"]
            return False

        wait_until(completed, "Replacement worker did not finish the checkpointed Credit investigation")
    assert len(searches) == 1 and inspected == [first, second, second], inspected
    print("PASS Credit resumed after FastAPI restarted, retaining inspected evidence and provider usage")


def browse(origin, endpoint, session, *, webkit=False):
    api = "https://api.sarelaapp.com"
    started = []
    requested = []
    with sync_playwright() as playwright:
        browser = (playwright.webkit if webkit else playwright.chromium).launch(headless=True)
        try:
            device = playwright.devices["iPhone 13"] if webkit else {}
            context = browser.new_context(service_workers="block", **device)

            def intercept(route):
                request = route.request
                if request.url.startswith(origin + "/"):
                    return route.continue_()
                if not request.url.startswith(api + "/api/v1/"):
                    return route.abort()
                path = request.url[len(api):]
                requested.append((request.method, path))
                if request.method == "POST" and path == "/api/v1/agents/credit/jobs":
                    started.append(request.post_data_json)
                if request.method == "OPTIONS":
                    return route.fulfill(status=204, headers={
                        "access-control-allow-origin": origin, "access-control-allow-credentials": "true",
                        "access-control-allow-headers": "content-type", "access-control-allow-methods": "GET,POST,OPTIONS",
                    })
                response = route.fetch(url=endpoint + path, headers={
                    "origin": origin, "cookie": f"sarela_session={session}", "content-type": "application/json",
                }, max_redirects=0)
                route.fulfill(response=response, headers={**response.headers,
                    "access-control-allow-origin": origin, "access-control-allow-credentials": "true"})

            context.route("**/*", intercept)
            page = context.new_page()
            page.goto(origin)
            page.locator("#goal-entry").fill("Necesito un prestamo de S/ 1000 para pagar mis deudas")
            page.locator(".goal-compose button").click()
            expect(page.get_by_text("Rangos compatibles", exact=True)).to_be_visible(timeout=18000)
            assert started[-1]["purpose"] == "debt"
            expect(page.locator("#credit-followup")).to_be_visible()
            for width in (360, 390, 430, 768, 1024, 1440):
                page.set_viewport_size({"width": width, "height": 840})
                assert page.evaluate("document.documentElement.scrollWidth") <= width + 1, width
                expect(page.locator("#credit-followup")).to_be_visible()
            page.locator("#credit-followup").fill("Que significa el monto publicado?")
            page.locator(".credit-conversation button").click()
            expect(page.locator(".credit-conversation [role=status]")).to_be_visible()
            page.get_by_role("button", name="Ver investigación completa").click()
            page.get_by_text("Cobertura de navegación", exact=True).click()
            coverage = page.locator('details[aria-label="Cobertura de navegación"]')
            expect(coverage.locator("dd").nth(2)).to_have_text("2")
            expect(coverage.locator("dd").nth(3)).to_have_text("1")
            expect(coverage.locator("dd").nth(5)).to_have_text("email")
            expect(coverage.locator("dd").nth(6)).to_have_text("Ninguno")
            page.get_by_role("button", name="Revisar formularios públicos").click()
            expect(page.get_by_text("Formulario encontrado", exact=True)).to_be_visible()
            assert any(method == "GET" and path.endswith("/application-plan") for method, path in requested)
            assert not any(path.endswith("/application-execute") for _, path in requested)
            page.get_by_role("button", name="Nueva búsqueda").click()
            page.locator("#credit-message").fill("Quiero una tarjeta de credito")
            page.locator(".credit-compose button").click()
            expect(page.locator("#credit-followup")).to_be_visible(timeout=18000)
            assert started[-1]["purpose"] == "card"
        finally:
            browser.close()
    print(f"PASS {('WebKit mobile emulation' if webkit else 'Chromium')} Angular -> Java -> FastAPI -> Browser Engine")


def main():
    key, session = secrets.token_urlsafe(), secrets.token_urlsafe()
    worker_key = secrets.token_urlsafe()

    async def market(_objective, **_kwargs):
        return {"leads": [{"host": "fixture.example", "url": "https://fixture.example/"}],
                "search_requests": 1, "domains_discovered": 1, "stop_reason": "FINISHED"}

    def transport(url, _origin, _method, _ip):
        markup = ('<a href="/options">Ver opciones</a>' if urlsplit(url).path == "/" else
            '<p>Desde S/ 500 hasta S/ 3,000</p><details><summary>Requisitos</summary>'
            '<form><label>Correo<input type="email" required></label><label>DNI<input name="dni">'
            '</label><button>Precalificar crédito</button></form></details>')
        return 200, {"content-type": "text/html; charset=utf-8"}, markup.encode()

    async def model(messages, **_options):
        context = json.loads(messages[-1]["content"])
        state = context.get("page", context)
        if links := state.get("links"):
            return {"tool_calls": [{"id": "fixture-link", "type": "function",
                      "function": {"name": "follow_public_link", "arguments": json.dumps({"index": links[0]["index"]})}}]}
        if controls := state.get("controls"):
            return {"tool_calls": [{"id": "fixture-control", "type": "function",
                      "function": {"name": "expand_public_section",
                                   "arguments": json.dumps({"element_id": controls[0]["id"]})}}]}
        return {}

    with ExitStack() as stack:
        stack.enter_context(patch.dict(os.environ, {"SARELA_AGENT_INTERNAL_KEY": key, "OPENAI_API_KEY": ""}))
        stack.enter_context(patch("agent_service.agents.credit.discovery.research_market", market))
        stack.enter_context(patch("agent_service.agents.credit.discovery.catalog.load", return_value=[]))
        stack.enter_context(patch("agent_service.agents.credit.discovery.catalog.save"))

        class FixtureBrowser(browser_module.BrowserEngine):
            async def explore(self, *args, **kwargs):
                return await super().explore(*args, **kwargs, ask=model)

        origin = stack.enter_context(assets())
        java_port = free_port()
        agent_port = free_port()
        while java_port == agent_port:
            agent_port = free_port()
        python = f"http://127.0.0.1:{agent_port}"
        endpoint = stack.enter_context(java(origin, python, key, worker_key, session, java_port))
        task_id = durable_debt(endpoint, origin, session)
        stack.enter_context(patch.dict(os.environ, {"SARELA_TASK_BACKEND_URL": endpoint, "SARELA_TASK_WORKER_KEY": worker_key}))
        leased = threading.Event()

        async def pause_specialist(*_args):
            leased.set()
            await asyncio.Future()

        with patch("agent_service.core.worker.investigate", pause_specialist), agent(agent_port):
            wait_until(leased.is_set, "First worker did not acquire the detached task")
        recover_credit(stack, endpoint, origin, session, agent_port)
        browser_module._shared = FixtureBrowser(resolve=lambda _host: ["93.184.216.34"], fetch=transport, sandbox=False)
        durable_debt(endpoint, origin, session, task_id)
        smoke_api(endpoint, origin, session)
        browse(origin, endpoint, session, webkit="--webkit" in sys.argv[1:])


if __name__ == "__main__":
    main()
