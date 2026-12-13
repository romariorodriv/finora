"""One-shot form execution. Only the local provider is admitted."""
import asyncio
import hashlib
import os
from secrets import token_hex
from urllib.parse import parse_qs
from uuid import UUID

from playwright.async_api import async_playwright
from .budget import integer_env

FORM = """<form method="post" action="apply">
<label>Monto<input name="amount" type="number" step=".01" required></label>
<label>Meses<input name="term" type="number" required></label>
<button>Enviar solicitud de prueba</button></form>"""


async def submit(page, origin, fingerprint, authorize, receipt):
    """Restrict the browser to the reviewed GET and a single exact POST."""
    sent = False
    fields = {}

    async def guard(route):
        nonlocal sent
        req = route.request
        if req.url == origin and req.method == "GET" and not fields:
            return await route.continue_()
        if (req.url == origin + "apply" and req.method == "POST" and not sent and fields
                and parse_qs(req.post_data or "", keep_blank_values=True) == fields):
            sent = True
            return await route.continue_()
        await route.abort()

    await page.route("**/*", guard)
    response = await page.goto(origin)
    if (not response or response.status != 200 or page.url != origin
            or hashlib.sha256(await response.body()).digest() != fingerprint):
        return {"state": "WAITING_FOR_USER"}
    form = page.locator("form")
    if (await form.count() != 1 or await form.get_attribute("action") != "apply"
            or await form.get_attribute("method") != "post"
            or await form.locator("input,select,textarea").count() != 2):
        return {"state": "WAITING_FOR_USER"}
    permit = await authorize()
    if permit.get("mode") != "SIMULATION" or "SIM-" + permit["consent"] != receipt:
        return {"state": "FAILED"}
    for key in ("amount", "term"):
        value = str(permit[key])
        fields[key] = [value]
        await form.locator(f'input[name="{key}"]').fill(value)
    async with page.expect_response(lambda r: r.url == origin + "apply") as result:
        await form.get_by_role("button").click()
    confirmation = await result.value
    if sent and confirmation.status == 201 and await confirmation.text() == receipt:
        return {"state": "SUBMITTED", "reference": receipt}
    return {"state": "SUBMISSION_UNCONFIRMED"}


async def simulate(consent, authorize, html=FORM, confirm=True):
    """Ephemeral HTTP receiver, no external address, redirect or browser storage."""
    receipt = "SIM-" + str(UUID(consent))
    path = "/" + token_hex(16) + "/"
    accepted = False

    async def provider(reader, writer):
        nonlocal accepted
        try:
            async with asyncio.timeout(5):
                headers = await reader.readuntil(b"\r\n\r\n")
                method, target, _ = headers.split(b"\r\n")[0].decode().split()
                status, body = "404 Not Found", ""
                if method == "GET" and target == path:
                    status, body = "200 OK", html
                if method == "POST" and target == path + "apply" and not accepted:
                    length = next(int(h.split(b":")[1]) for h in headers.lower().splitlines()
                                  if h.startswith(b"content-length:"))
                    if 0 < length <= 100:
                        payload = parse_qs((await reader.readexactly(length)).decode())
                        if set(payload) == {"amount", "term"}:
                            accepted = True
                            status, body = "201 Created", receipt if confirm else ""
                writer.write(f"HTTP/1.1 {status}\r\nContent-Type: text/html; charset=utf-8\r\nConnection: close\r\n\r\n{body}".encode())
                await writer.drain()
        except (TimeoutError, ValueError, OSError, asyncio.IncompleteReadError):
            pass
        finally:
            writer.close()

    async with await asyncio.start_server(provider, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        async with async_playwright() as engine:
            browser = await engine.chromium.launch()
            try:
                page = await browser.new_page(java_script_enabled=False, service_workers="block")
                page.set_default_timeout(5000)
                return await submit(page, f"http://127.0.0.1:{port}{path}",
                                    hashlib.sha256(FORM.encode()).digest(), authorize, receipt)
            finally:
                await browser.close()


async def execute(objective, authorize):
    if os.getenv("SARELA_ACTION_MODE") != "SIMULATION":
        return {"state": "FAILED"}
    async with asyncio.timeout(integer_env("SARELA_ACTION_SECONDS", 25, 5, 60)):
        return await simulate(objective["consent"], authorize)
