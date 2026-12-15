"""Production Angular build + loopback Java/H2 + real FastAPI with synthetic web/model fixtures."""
import asyncio
from contextlib import ExitStack, contextmanager
from datetime import date, datetime, timezone
from functools import partial
import hashlib
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlsplit
from urllib.error import HTTPError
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
def assets(directory=None):
    directory = directory or Path(os.getenv("SARELA_QA_ANGULAR_DIST", ROOT / "frontend/dist/frontend/browser"))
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
    deadline = time.monotonic() + 65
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
def java(origin, agent_url, key, worker_key, session, port, *, postgres=None, memory_users=(), seed_data=True, simulation=False, disable_debt=False):
    jar = ROOT / "backend/target/finora-mvp-0.1.0.jar"
    if not jar.is_file():
        raise RuntimeError("Package backend before running integration")
    endpoint = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryDirectory(prefix="sarela-credit-it-") as directory:
        seed = Path(directory) / "seed.sql"
        digest = hashlib.sha256(session.encode()).hexdigest()
        default_seed = (
            "INSERT INTO app_users(id,name,email,password_hash,role,created_at) "
            "VALUES (101,'QA Credit','qa-credit@example.invalid','unused','USER',CURRENT_TIMESTAMP);\n"
            "INSERT INTO account_sessions(token_hash,user_id,expires_at,created_at) "
            f"VALUES ('{digest}',101,TIMESTAMP '2099-01-01 00:00:00',CURRENT_TIMESTAMP);\n"
        )
        fixture_seed = []
        for user_id, token in memory_users:
            token_hash = hashlib.sha256(token.encode()).hexdigest()
            fixture_seed.extend((
                "INSERT INTO app_users(id,name,email,password_hash,role,created_at) "
                f"VALUES ({user_id},'QA Memory','memory-{user_id}@example.invalid','unused','USER',CURRENT_TIMESTAMP);",
                "INSERT INTO account_sessions(token_hash,user_id,expires_at,created_at) "
                f"VALUES ('{token_hash}',{user_id},TIMESTAMP '2099-01-01 00:00:00',CURRENT_TIMESTAMP);",
            ))
        seed.write_text("\n".join(fixture_seed) if memory_users else default_seed, encoding="utf-8")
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
            "SARELA_INTERNAL_DEBT": "false" if simulation or disable_debt else "true",
            "SARELA_TASK_LEASE_SECONDS": "6", "SARELA_TASK_RETRY_SECONDS": "1",
            "JWT_SECRET": secrets.token_hex(32), "TOKEN_ENCRYPTION_KEY": secrets.token_hex(32),
        }
        if simulation:
            settings["SARELA_ACTION_MODE"] = "SIMULATION"
            settings["SARELA_REQUIREMENT_KEY"] = secrets.token_hex(32)
            if "SARELA_FIXTURE_PORT" in os.environ:
                port_number = int(os.environ["SARELA_FIXTURE_PORT"])
                settings.update(SPRING_DATASOURCE_URL=f"jdbc:postgresql://127.0.0.1:{port_number}/sarela_disposable",
                                SPRING_DATASOURCE_USERNAME="qa", SPRING_DATASOURCE_PASSWORD=os.environ["PGPASSWORD"])
        if postgres:
            settings.update(postgres)
            settings["SPRING_JPA_HIBERNATE_DDL_AUTO"] = "validate"
            settings["SPRING_SQL_INIT_MODE"] = "always" if seed_data else "never"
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


def browse(origin, endpoint, session, *, webkit=False, receipt=False, scenario=None):
    api = "https://api.sarelaapp.com"
    started = []
    requested = []
    with sync_playwright() as playwright:
        browser = (playwright.webkit if webkit else playwright.chromium).launch(headless=True)
        try:
            device = playwright.devices["iPhone 13"] if webkit else {}
            context = browser.new_context(service_workers="block", **device)

            dropped = []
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
                        "access-control-allow-headers": "content-type", "access-control-allow-methods": "GET,POST,PUT,DELETE,OPTIONS",
                    })
                response = route.fetch(url=endpoint + path, headers={
                    "origin": origin, "cookie": f"sarela_session={session}", "content-type": "application/json",
                }, max_redirects=0)
                if (scenario and path == "/api/v1/brain/chat" and request.method == "POST"
                        and request.post_data_json["message"] == "En 12 meses." and not dropped):
                    assert response.ok
                    dropped.append(request.post_data_json["requestId"])
                    return route.abort("connectionfailed")
                route.fulfill(response=response, headers={**response.headers,
                    "access-control-allow-origin": origin, "access-control-allow-credentials": "true"})

            context.route("**/*", intercept)
            page = context.new_page()
            page.goto(origin)
            expect(page.locator("#goal-entry")).to_be_visible(timeout=15000)
            if scenario:
                return scenario(page, dropped)
            expect(page.locator("app-brain app-task-card").first).to_be_visible()
            capture = ROOT / ".qa" / ("dashboard-mobile.png" if webkit else "dashboard.png")
            capture.parent.mkdir(exist_ok=True)
            page.screenshot(path=str(capture))
            if receipt:
                assert "Sarela Debt" not in page.locator("body").inner_text()
                page.locator("app-brain app-task-card .summary").first.click()
                page.get_by_text("Ver en Credit", exact=True).first.click()
                expect(page.get_by_text("Simulación · Envío de prueba confirmado")).to_be_visible(timeout=15000)
                page.screenshot(path=str(ROOT / ".qa" / ("credit-mobile.png" if webkit else "credit.png")), full_page=True)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                return
            for width in (360, 390, 768, 1024, 1440):
                page.set_viewport_size({"width": width, "height": 840})
                assert page.evaluate("document.documentElement.scrollWidth") <= width + 1, width
            page.set_viewport_size({"width": 390 if webkit else 1366, "height": 840})
            page.locator("#goal-entry").fill("Necesito un prestamo de S/ 1000 a 12 meses para pagar mis deudas")
            page.locator(".goal-compose button").click()
            expect(page.locator(".thread .answer")).to_contain_text("Sarela Credit", timeout=12000)
            page.reload()
            expect(page.locator(".thread .question")).to_contain_text("S/ 1000")
            expect(page.locator(".thread").get_by_text("Ver en Credit")).to_be_visible(timeout=24000)
            page.screenshot(path=str(capture.with_name(capture.stem + "-chat.png")))
            assert sum(method == "POST" and path.endswith("/brain/chat") for method, path in requested) == 1
            page.locator(".thread").get_by_text("Ver en Credit").click()
            expect(page.locator("#credit-followup")).to_be_visible()
            # Retain the direct specialist scenario independently of central dispatch.
            page.get_by_role("button", name="Nueva búsqueda").click()
            page.locator("#credit-message").fill("Necesito un prestamo de S/ 1000 para pagar mis deudas")
            page.locator(".credit-compose button").click()
            page.get_by_text("Alcance de la búsqueda", exact=True).click(timeout=18000)
            expect(page.get_by_text("Rangos compatibles", exact=True)).to_be_visible()
            assert started[-1]["purpose"] == "debt"
            expect(page.locator("#credit-followup")).to_be_visible()
            for width in (360, 390, 430, 768, 1024, 1440):
                page.set_viewport_size({"width": width, "height": 840})
                assert page.evaluate("document.documentElement.scrollWidth") <= width + 1, width
                expect(page.locator("#credit-followup")).to_be_visible()
            page.locator("#credit-followup").fill("Que significa el monto publicado?")
            page.locator(".credit-conversation button").click()
            expect(page.locator(".credit-conversation [role=status]")).to_be_visible()
            page.get_by_text("Otras referencias y fuentes", exact=True).click()
            page.get_by_text("Cobertura de navegación", exact=True).click()
            coverage = page.locator('details[aria-label="Cobertura de navegación"]')
            expect(coverage.locator("dd").nth(2)).to_have_text("2")
            expect(coverage.locator("dd").nth(3)).to_have_text("1")
            expect(coverage.locator("dd").nth(5)).to_have_text("email")
            expect(coverage.locator("dd").nth(6)).to_have_text("Ninguno")
            page.get_by_role("button", name="Revisar requisitos").click()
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


def memory_postgres():
    from uuid import uuid4
    jdbc = os.environ["SARELA_QA_DATABASE_URL"]
    if not re.fullmatch(r"jdbc:postgresql://127\.0\.0\.1:[0-9]{1,5}/sarela_memory_e2e", jdbc):
        raise ValueError("Use a disposable loopback PostgreSQL database named sarela_memory_e2e")
    postgres = {"SPRING_DATASOURCE_URL": jdbc,
                "SPRING_DATASOURCE_USERNAME": os.getenv("SARELA_QA_DATABASE_USER", "sarela_test"),
                "SPRING_DATASOURCE_PASSWORD": os.getenv("SARELA_QA_DATABASE_PASSWORD", "")}
    session, peer, key, worker_key = (secrets.token_urlsafe() for _ in range(4))
    user_id = 1_000_000 + secrets.randbelow(1_000_000_000)
    users = ((user_id, session), (user_id + 1, peer))
    origin = "http://127.0.0.1:4200"
    java_port, agent_port = free_port(), free_port()
    while java_port == agent_port:
        agent_port = free_port()
    endpoint = f"http://127.0.0.1:{java_port}"
    agent_url = f"http://127.0.0.1:{agent_port}"
    nonce = secrets.token_hex(5).translate(str.maketrans("0123456789", "ghijklmnop"))
    sources = [f"https://{host}-{nonce}.example/prestamo" for host in ("one", "two")]
    searches = []
    visits = []

    def api(path, body=None, *, token=session, method=None):
        headers = {"Cookie": f"sarela_session={token}", "Origin": origin, "Content-Type": "application/json"}
        data = json.dumps(body).encode() if body is not None else None
        base = "/api/v1/" if path.startswith("brain/") else "/api/v1/agents/"
        with urlopen(Request(endpoint + base + path, data=data, headers=headers, method=method),
                     timeout=5) as response:
            return json.load(response)

    def credit(amount, *, linked=None, token=session):
        objective = {"purpose": "other", "amount": amount, "research_only": True}
        if linked:
            objective["previous_task_id"] = linked
        task_id = api("credit/jobs", objective, token=token)["id"]
        finished = {}

        def check():
            result = api("credit/jobs/" + task_id, token=token)
            if result["state"] == "COMPLETED":
                finished.update(result)
                return True
            assert result["state"] in {"QUEUED", "INVESTIGATING"}, result["state"]
            return False

        wait_until(check, "Credit did not finish in the durable memory fixture")
        return finished

    async def market(objective, **_options):
        searches.append(objective["amount"])
        budget = current_budget.get()
        ticket = await budget.authorize("search")
        await budget.settle(ticket, kind="search", total_tokens=230)
        return {"leads": [{"url": url} for url in sources], "search_requests": 1,
                "stop_reason": "FINISHED", "refinement_stop_reason": "SATURATION"}

    async def inspect(source, objective):
        visits.append((objective["amount"], source))
        return {"url": source, "status": "CHANNEL_REVIEW_REQUIRED", "fields": [], "observed_forms": [],
                "observed_at": datetime.now(timezone.utc).isoformat(), "navigation": {
                    "stop_reason": "FINISHED", "errors": [], "page_urls": [source],
                    "domains_visited": 1, "pages_inspected": 1},
                "public_evidence": [{"kind": "amount", "source": source, "text": "Desde S/ 500 hasta S/ 6000"}]}

    def service(seed_data):
        return java(origin, agent_url, key, worker_key, session, java_port,
                    postgres=postgres, memory_users=users, seed_data=seed_data)

    with patch.dict(os.environ, {"SARELA_TASK_BACKEND_URL": endpoint, "SARELA_TASK_WORKER_KEY": worker_key,
                                 "OPENAI_API_KEY": "", "SARELA_AGENT_INTERNAL_KEY": key}), \
         patch("agent_service.agents.credit.discovery.research_market", market), \
         patch("agent_service.agents.credit.discovery.inspect", inspect):
        with service(True), agent(agent_port):
            api("memory/preferences/shared/LANGUAGE", {"value": "es", "consent": True, "version": -1}, method="PUT")
            original = credit(3000)
            assert original["result"]["memory_metrics"]["public_reused"] == 0
            assert original["result"]["research_usage"]["reported_tokens"] == 230
            chat = api("brain/conversations", {})["id"]

            def send(message):
                return api("brain/chat", {"message": message, "conversationId": chat, "requestId": str(uuid4())})

            assert send("¿Qué encontraste sobre mi préstamo anterior?")["taskIds"][0].replace("-", "") == original["id"]
        with service(False), agent(agent_port):
            messages = f"brain/conversations/{chat}/messages"
            assert api(messages)[0]["operation"] == "RESULT"
            try:
                api(messages, token=peer)
            except HTTPError as error:
                assert error.code == 404
            else:
                raise AssertionError("Conversation leaked")
            task_id = original["id"]
            restored = api("memory/tasks/" + task_id)
            assert restored["task"]["objective"]["amount"] == 3000
            assert restored["task"]["result"] == original["result"]
            assert api("memory/tasks/" + task_id + "/working")["budget"]["records"][0]["total_tokens"] == 230
            assert searches == [3000]
            try:
                api("memory/tasks/" + task_id, token=peer)
            except HTTPError as error:
                assert error.code == 404
            else:
                raise AssertionError("Another user received private episode data")
            linked = credit(5000, linked=task_id)
            assert linked["parentTaskId"].replace("-", "") == task_id
            assert linked["result"]["memory_metrics"]["related_task"]
            assert linked["result"]["memory_metrics"]["public_reused"] == 1
            assert api("memory/tasks/" + task_id)["task"]["objective"]["amount"] == 3000
            shared = credit(4000, token=peer)
            assert shared["result"]["memory_metrics"]["public_reused"] == 1
            assert shared["result"]["memory_metrics"]["historical_candidates"] == 0
            assert not api("memory/preferences", token=peer)
            assert searches == [3000, 5000, 4000]
            assert visits == [(3000, sources[0]), (3000, sources[1]), (5000, sources[0]), (4000, sources[0])]
            assert shared["result"]["offers_verified"] == 0
            changed = send("Ahora necesito S/ 8,000.")["taskIds"][0]
            wait_until(lambda: api("tasks/" + changed)["status"] == "COMPLETED", "Brain task did not finish")
            assert api("tasks/" + changed)["objective"]["amount"] == 8000
            assert api("memory/tasks/" + changed)["task"]["parentTaskId"].replace("-", "") == task_id
            assert send("Quiero organizar mis deudas")["agent"] == "debt"
            debt = send("S/ 3200")["taskIds"][0]
            # This legacy test explicitly enables Debt in a disposable service only.
            # Public Activity must hide it even when its internal test controller exists.
            try:
                api("tasks/" + debt)
            except HTTPError as error:
                assert error.code == 404
            else:
                raise AssertionError("Internal agent exposed through Activity")
            internal = "debt/jobs/" + debt.replace("-", "")
            wait_until(lambda: api(internal)["state"] == "COMPLETED", "Brain Debt did not finish")
            assert api(internal)["result"]["total"] == 3200
    print("PASS PostgreSQL memory recall after both services restarted, linked Credit objective and cross-user public reuse")


def controlled_application():
    from uuid import uuid4

    session, key, worker_key = (secrets.token_urlsafe() for _ in range(3))
    java_port, agent_port = free_port(), free_port()
    endpoint = f"http://127.0.0.1:{java_port}"

    def api(path, payload=None, method=None):
        headers = {"Cookie": f"sarela_session={session}", "Origin": origin, "Content-Type": "application/json"}
        data = None if payload is None else json.dumps(payload).encode()
        with urlopen(Request(endpoint + "/api/v1/" + path, data=data, headers=headers, method=method), timeout=20) as response:
            return json.load(response)

    async def market(*args, **kwargs):
        return {"leads": [{"url": "https://fixture.example/prestamo"}], "search_requests": 1,
                "stop_reason": "FINISHED", "refinement_stop_reason": "SATURATION"}

    async def inspect(source, objective):
        return {"url": source, "status": "CHANNEL_REVIEW_REQUIRED", "fields": [], "observed_forms": [
                    {"kind": "CREDIT_EVALUATION", "fields": ["employment"], "required_fields": ["employment"],
                     "verification_status": "PUBLIC_PURPOSE_VERIFIED", "source": source, "authorized_fields": [],
                     "requires_intervention": False, "execution_authorized": False}],
                "observed_at": datetime.now(timezone.utc).isoformat(), "navigation": {
                    "stop_reason": "FINISHED", "errors": [], "page_urls": [source],
                    "domains_visited": 1, "pages_inspected": 1},
                "public_evidence": [{"kind": "amount", "source": source, "text": "Desde S/ 500 hasta S/ 6000"}]}

    with ExitStack() as stack:
        origin = stack.enter_context(assets())
        stack.enter_context(patch.dict(os.environ, {"SARELA_ACTION_MODE": "SIMULATION",
            "SARELA_AGENT_INTERNAL_KEY": key, "SARELA_TASK_BACKEND_URL": endpoint,
            "SARELA_TASK_WORKER_KEY": worker_key, "OPENAI_API_KEY": ""}))
        stack.enter_context(patch("agent_service.agents.credit.discovery.research_market", market))
        stack.enter_context(patch("agent_service.agents.credit.discovery.inspect", inspect))
        stack.enter_context(java(origin, f"http://127.0.0.1:{agent_port}", key, worker_key, session, java_port,
                                 simulation=True))
        stack.enter_context(agent(agent_port))
        chat = api("brain/conversations", {})["id"]

        def send(message):
            return api("brain/chat", {"message": message, "conversationId": chat, "requestId": str(uuid4())})

        assert send("Necesito 5,000 soles")["operation"] == "CLARIFY"
        task = send("12 meses")["taskIds"][0]
        wait_until(lambda: api("agents/tasks/" + task)["status"] == "COMPLETED", "Research failed")
        assert api("agents/requirements?task=" + task)[0]["employment"] is None
        api("agents/requirements/" + task, {"employment": "INDEPENDENT", "remember": True}, method="PUT")
        assert api("agents/requirements?task=" + task)[0]["employment"] == "INDEPENDENT"
        print("PASS dynamic employment requirement", flush=True)
        review = api("agents/applications/review/" + task, {})
        assert "5000" in review["scope"] and "12 meses" in review["scope"]
        api("agents/applications/" + review["id"] + "/decision", {"scope": review["scope"], "authorize": True})
        states = []
        def confirmed():
            status = api("agents/applications")[0]["state"]
            if not states or states[-1] != status:
                print("Application state", status, flush=True)
                states.append(status)
            assert status not in {"FAILED", "CANCELLED", "WAITING_FOR_USER", "EXPIRED"}
            return status == "SUBMITTED"
        wait_until(confirmed, "Receipt missing")
        assert api("agents/applications")[0]["evidence"] == "SIM-" + review["id"]
        print("PASS authorized form and receipt", flush=True)
        for mobile in (False, True):
            browse(origin, endpoint, session, webkit=mobile, receipt=True)
            print("PASS mobile" if mobile else "PASS desktop", flush=True)


def brain_validation(simulate=False):
    """Real SPA, session, queue and worker. Only public discovery and observations are fixtures."""
    session, key, worker_key = (secrets.token_urlsafe() for _ in range(3))
    java_port, agent_port = free_port(), free_port()
    endpoint = f"http://127.0.0.1:{java_port}"
    from uuid import UUID
    from agent_service.core import actions
    from agent_service.runtime import orchestrator
    assert "debt" not in orchestrator.names()
    evidence_dir = ROOT / "docs/hito8_1_1"
    evidence_dir.mkdir(parents=True, exist_ok=True)
    receiver = actions.simulate
    held = threading.Event()
    release = threading.Event()

    async def controlled(consent, authorize):
        if case == "revoke":
            held.set()
            await asyncio.to_thread(release.wait, 10)
        return await receiver(consent, authorize, confirm=case != "uncertain")

    def sql(statement):
        port, name = jdbc.rsplit("/", 1)[0].split(":")[-1], jdbc.rsplit("/", 1)[1]
        return subprocess.check_output(["psql", "-X", "-qAt", "-v", "ON_ERROR_STOP=1", "-h", "127.0.0.1",
                                        "-p", port, "-U", "sarela_test", "-d", name, "-c", statement],
                                       text=True).strip()

    def call(path, body=None, token=None, codes=(200,)):
        headers = {"Cookie": "sarela_session=" + (token or session), "Origin": origin, "Content-Type": "application/json"}
        try:
            with urlopen(Request(endpoint + "/api/v1/agents/" + path,
                                data=None if body is None else json.dumps(body).encode(), headers=headers)) as response:
                assert response.status in codes
                return json.load(response)
        except HTTPError as error:
            assert error.code in codes, (path, error.code)

    def capture(page, label):
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), (width, label)
        assert "Sarela Debt" not in page.locator("body").inner_text()
        page.screenshot(path=str(evidence_dir / f"{width}-{label}.png"), scale="css")

    def consent(page, task):
        assert call("applications/simulation") is True
        panel = page.locator("app-credit-agent app-applications")
        def button(name):
            return panel.get_by_role("button", name=name, exact=True)
        panel.locator("select").select_option("INDEPENDENT")
        button("Guardar para este objetivo").click()
        expect(button("Eliminar dato")).to_be_visible()
        assert sql(f"select employment_cipher is not null and employment_cipher not like '%INDEPENDENT%' from agent_tasks where id='{UUID(task)}'") == "t"
        assert call("requirements?task=" + task, token=outsider) == []
        button("Eliminar dato").click()
        expect(panel.locator("select")).to_be_visible()
        assert sql(f"select employment_cipher is null and employment_expiry is null from agent_tasks where id='{UUID(task)}'") == "t"
        button("Revisar solicitud de prueba").click()
        approve = button("Autorizar una simulación")
        expect(approve).to_be_visible()
        review = call("applications")[0]
        assert "5000" in review["scope"] and "12 meses" in review["scope"]
        assert review["state"] == "WAITING_FOR_CONSENT" and not review.get("intentAt")
        route = f"applications/{review['id']}/decision"
        yes = {"scope": review["scope"], "authorize": True}
        call(route, yes, outsider, (404,))
        call(route, dict(yes, scope="invalid"), codes=(409,))
        approve.evaluate("el => el.closest('article').scrollIntoView({block: 'center', behavior: 'instant'})")
        assert approve.evaluate("""el => {
            const r = el.getBoundingClientRect();
            return el.contains(document.elementFromPoint(r.left+r.width/2,r.top+r.height/2));
        }""")
        capture(page, "consentimiento")
        if case == "expire":
            sql(f"update credit_consents set expires_at=created_at where id='{UUID(review['id'])}'")
        approve.click()
        if case == "expire":
            expect(panel).to_contain_text("Vencida")
        elif case == "revoke":
            try:
                expect(button("Revocar")).to_be_visible()
                assert held.wait(6)
                button("Revocar").click()
                expect(panel).to_contain_text("Cancelada")
            finally:
                release.set()
        else:
            wait_until(lambda: call("applications")[0].get("resolvedAt"), "No resolution")
            if button("Actualizar resultado").is_visible():
                button("Actualizar resultado").click()
            if case == "confirm":
                expect(panel).to_contain_text("SIM-" + review["id"])
            else:
                expect(panel).to_contain_text("Envío sin confirmar")
        call(route, yes, codes=(409,))
        current = call("applications")[0]
        if case in ("expire", "revoke"):
            assert not current.get("intentAt")
        if case == "uncertain":
            assert current["state"] == "SUBMISSION_UNCONFIRMED" and not current.get("evidence")
        panel.locator("article").last.evaluate("el => el.scrollIntoView({block:'center', behavior:'instant'})")
        capture(page, "decision")
        print("PASS consent", case, width, flush=True)

    rates = {"alfa.example": "TCEA 21%", "beta.example": "TCEA 12%",
             "corto.example": "TCEA 3%", "solo.example": "TEA 2%"}
    searches = []

    async def market(*args, **kwargs):
        searches.append(1)
        return {"leads": [{"url": f"https://{host}/prestamo"} for host in rates],
                "search_requests": 1, "stop_reason": "FINISHED", "refinement_stop_reason": "SATURATION"}

    async def inspect(source, objective):
        from agent_service.agents.credit.evidence import extract_evidence
        host = urlsplit(source).hostname
        assert host in rates, host
        lines = ["Desde S/ 500 hasta S/ 9000", rates[host],
                 "Plazo máximo de 180 días" if host == "corto.example" else "Plazos de 6 a 24 meses"]
        if host == "beta.example":
            lines.append("Independientes con recibos por honorarios")
        forms = [{"kind": "CREDIT_EVALUATION", "required_fields": ["employment"], "fields": ["employment"],
                  "verification_status": "PUBLIC_PURPOSE_VERIFIED", "source": source, "authorized_fields": [],
                  "requires_intervention": False, "execution_authorized": False}] if simulate else []
        return {"url": source, "status": "CHANNEL_REVIEW_REQUIRED", "fields": [], "observed_forms": forms,
                "observed_at": datetime.now(timezone.utc).isoformat(), "navigation": {
                    "stop_reason": "FINISHED", "errors": [], "page_urls": [source],
                    "domains_visited": 1, "pages_inspected": 1},
                "public_evidence": extract_evidence(chr(10).join(lines), source)}

    def api(path):
        headers = {"Cookie": f"sarela_session={session}", "Origin": origin}
        with urlopen(Request(endpoint + "/api/v1/agents/tasks" + path, headers=headers), timeout=10) as response:
            return json.load(response)

    def exercise(page, dropped):
        entry = page.locator("#goal-entry")
        answers = page.locator("app-brain .thread .answer")
        page.set_viewport_size({"width": width, "height": height})
        page.set_default_timeout(12000)
        expect(entry).to_be_visible()
        before = len(api("?page=0"))
        assert before == 0
        def turn(message, *fragments):
            entry.fill(message)
            with page.expect_response(lambda r: r.request.method == "POST" and r.url.endswith("/brain/chat")) as event:
                entry.press("Enter")
            assert event.value.ok, (message, event.value.status)
            data = event.value.json()
            print(data["operation"], message, data["reply"][:150], flush=True)
            expect(answers.last).to_contain_text(data["reply"].splitlines()[0])
            for fragment in fragments:
                assert fragment.casefold() in data["reply"].casefold(), fragment
            return data

        if simulate:
            task = turn("Busco un crédito personal de 5000 soles a 12 meses")["taskIds"][0]
            wait_until(lambda: api("/" + task)["status"] == "COMPLETED", "Simulation research failed")
            page.reload()
            page.locator(".thread .summary").first.click()
            page.locator(".thread").get_by_text("Ver en Credit").first.click()
            consent(page, task)
            return
        capture(page, "inicio")
        assert turn("¿Cómo ordeno mis deudas?", "saldo")["operation"] == "GENERAL"
        page.locator(".compact button:visible, .sidebar .new-chat:visible").first.click()
        call("debt/jobs", {}, codes=(404, 405))
        assert call("tasks?page=0&agent=debt") == []
        assert call("applications/simulation") is False
        for message, fragments in [
                ("Hola, ¿cómo estás?", ["hola"]), ("¿Qué puedes hacer por mí?", ["crédito"]),
                ("¿Qué es la inflación?", ["precios"]), ("Explícame eso con un ejemplo.", ["100", "105"]),
                ("¿Cuál es la diferencia entre TEA y TCEA?", ["interés", "comisiones"]),
                ("Ahora explícame qué es la inteligencia artificial.", ["patrones"]),
                ("Resume lo que hemos conversado.", ["precios", "TEA", "inteligencia artificial"])]:
            assert turn(message, *fragments)["operation"] == "GENERAL"
        assert len(api("?page=0")) == before
        assert turn("Necesito un préstamo de 5,000 soles.", "5,000")["operation"] == "CLARIFY"
        page.reload()
        expect(answers.last).to_contain_text("5,000")
        entry.fill("En 12 meses.")
        entry.press("Enter")
        expect(page.locator("app-brain [role=alert]")).to_be_visible()
        expect(entry).to_have_value("En 12 meses.")
        replay = turn("En 12 meses.")
        assert dropped == [replay["requestId"]]
        task = replay["taskIds"][0]
        assert turn("Es para un gasto personal.", "personales", "12 meses")["taskIds"] == [task]
        wait_until(lambda: api("/" + task)["status"] in ("COMPLETED", "FAILED"), "worker timeout")
        result = api("/" + task)
        assert result["status"] == "COMPLETED", result["status"]
        assert result["objective"]["amount"] == 5000 and result["objective"]["term_months"] == 12
        page.reload()
        expect(answers.last).to_contain_text("personales")
        turn("Recapitula los temas del chat", "5,000", "personales")
        count = len(searches)
        for message, fragments in [
                ("¿Qué encontraste?", ["alfa.example", "beta.example"]),
                ("¿Cuál tiene el menor costo conocido?", ["beta.example 12%"]),
                ("¿Qué entidades tienen requisitos para independientes?", ["recibos por honorarios"]),
                ("¿De dónde obtuviste esa información?", ["https://beta.example/prestamo"]),
                ("¿Qué información falta confirmar?", ["cargos", "cotización"]),
                ("¿Cuánto terminaría pagando?", ["Estimaciones", "12 meses"]),
                ("¿Qué alternativa es más barata?", ["beta.example 12%"])]:
            response = turn(message, *fragments)
            assert response["operation"] == "RESULT" and response["taskIds"] == [task]
        assert "corto.example" not in response["reply"].splitlines()[0]
        assert len(api("?page=0")) == before + 1 and count == len(searches) and count > 0
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        call("applications/review/" + task, {}, codes=(409,))
        capture(page, "chat")
        compact = page.locator("app-brain .compact")
        if compact.is_visible():
            compact.get_by_text("Nuevo chat", exact=False).click()
            compact.locator("summary").click()
            capture(page, "historial")
            compact.get_by_role("button", name="Hola, ¿cómo estás?").click()
        else:
            page.locator(".sidebar .new-chat").click()
            capture(page, "historial")
            page.locator(".chat-list").get_by_role("button", name="Hola, ¿cómo estás?").click()
        expect(answers.last).to_contain_text("beta.example 12%")
        page.locator(".thread .summary").last.click()
        page.locator(".thread").get_by_text("Ver en Credit").last.click()
        expect(page.locator("#credit-followup")).to_be_visible()
        expect(page.locator(".credit-tag-match")).to_have_count(3)
        assert not page.get_by_text("Revisar solicitud de prueba").count()
        capture(page, "credit")
        page.reload()
        expect(entry).to_be_visible()
        page.get_by_role("button", name="Ver toda").click()
        expect(page.locator("app-brain h1")).to_have_text("Actividad")
        expect(page.locator("app-brain .summary")).to_have_count(1)
        capture(page, "actividad")
        page.reload()
        expect(answers.last).to_contain_text("beta.example 12%")
        changed = turn("Ahora necesito S/ 6500")
        child = api("/" + changed["taskIds"][0])
        assert child["objective"]["amount"] == 6500 and child["objective"]["term_months"] == 12
        assert child["objective"]["purpose"] == "personal"
        assert api("/" + task)["objective"]["amount"] == 5000
        wait_until(lambda: api("/" + child["id"])["status"] == "COMPLETED", "Changed task")
        print("PASS browser", width, height, flush=True)

    database = None
    if os.getenv("SARELA_QA_DATABASE_URL"):
        jdbc = os.environ["SARELA_QA_DATABASE_URL"]
        if not re.fullmatch(r"jdbc:postgresql://127[.]0[.]0[.]1:[0-9]+/sarela_qa811[a-z0-9_]*", jdbc):
            raise ValueError("Expected an isolated local QA database")
        database = {"SPRING_DATASOURCE_URL": jdbc, "SPRING_DATASOURCE_USERNAME": "sarela_test"}
    if simulate and (not database or os.environ.get("SARELA_FIXTURE_PORT")):
        raise RuntimeError("Consent requires a disposable local PostgreSQL QA database")
    with ExitStack() as stack:
        if simulate:
            stack.enter_context(patch.object(actions, "simulate", controlled))
        path = os.getenv("SARELA_QA_ANGULAR_DIST")
        origin = stack.enter_context(assets(Path(path) if path else None))
        stack.enter_context(patch.dict(os.environ, {"SARELA_ACTION_MODE": "SIMULATION" if simulate else "DISABLED",
            "SARELA_AGENT_INTERNAL_KEY": key, "SARELA_TASK_BACKEND_URL": endpoint,
            "SARELA_TASK_WORKER_KEY": worker_key, "OPENAI_API_KEY": "", "SARELA_INTERNAL_DEBT": "false"}))
        stack.enter_context(patch("agent_service.agents.credit.discovery.research_market", market))
        stack.enter_context(patch("agent_service.agents.credit.discovery.inspect", inspect))
        sessions = [session] + [secrets.token_urlsafe() for _ in range(4)]
        outsider = sessions[-1]
        first_user = 10000 + secrets.randbelow(10000000)
        stack.enter_context(java(origin, f"http://127.0.0.1:{agent_port}", key, worker_key, session, java_port,
                                 postgres=database, simulation=simulate, memory_users=list(enumerate(sessions, first_user)), disable_debt=True))
        stack.enter_context(agent(agent_port))
        sizes = [(1440, 900, "confirm"), (1280, 800, "expire"), (390, 844, "revoke"), (360, 800, "uncertain")]
        for session, (width, height, case) in zip(sessions, sizes):
            mobile = width < 600
            browse(origin, endpoint, session, webkit=mobile, scenario=exercise)


if __name__ == "__main__":
    if "--brain-validation" in sys.argv or "--consent-validation" in sys.argv:
        brain_validation("--consent-validation" in sys.argv)
        sys.exit(0)
    if "--actions" not in sys.argv[1:]:
        from agent_service.runtime import orchestrator, debt
        if "debt" not in orchestrator.names():
            orchestrator.register(debt)
    if "--actions" in sys.argv[1:]:
        controlled_application()
    elif "--memory-postgres" in sys.argv[1:]:
        memory_postgres()
    else:
        main()
