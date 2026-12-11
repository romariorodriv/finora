"""Shared read-only Playwright capability for registered specialists."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from http.client import HTTPException
import logging
import re
from time import monotonic
from urllib.parse import urlsplit

from playwright.async_api import Error, async_playwright

from ..core.budget import integer_env
from ..core.engine import run_loop
from ..core.guardrails import allowed_link, fetch_public, public_addresses, public_request_allowed, target
from ..core.tools import Tool, ToolRegistry

logger = logging.getLogger(__name__)
_CHALLENGE = re.compile(r"\b(?:recaptcha|hcaptcha|turnstile|captcha|otp|one-time-code)\b|c[o\u00f3]digo de verificaci[o\u00f3]n", re.I)
_PRIVATE = re.compile(r"https?://\S+|[\w.+-]+@[\w.-]+\.[a-z]{2,}|(?<!\d)\d{8,}(?!\d)", re.I)
_OBSERVE = """() => {
  const visible = el => Boolean(el.getClientRects().length);
  const label = el => (Array.from(el.labels || []).map(l => l.innerText).join(' ')
    || el.getAttribute('aria-label') || el.placeholder || el.name || '').slice(0, 120);
  const fields = block => Array.from(block.querySelectorAll('input,select,textarea,[role=combobox]'))
    .filter(el => visible(el) && !['hidden','submit','button','reset'].includes(el.type))
    .slice(0, 24).map(el => ({type: el.type || el.getAttribute('role') || '',
       label: label(el), autocomplete: el.autocomplete || '',
       required: !!el.required || el.getAttribute('aria-required') === 'true'}));
  const buttons = block => Array.from(block.querySelectorAll('button,input[type=submit],[role=button]'))
    .filter(visible).slice(0, 12).map(el => (el.innerText || el.getAttribute('aria-label')
      || (el.type === 'submit' ? el.value : '') || '').trim().slice(0, 100));
  const blocks = Array.from(document.querySelectorAll('form,[role=form]')).filter(visible).slice(0, 12);
  const forms = blocks.map(block => ({fields:fields(block), buttons:buttons(block),
     method:block.method || '', action:block.action || ''}));
  if (!forms.length) {
    const standalone = fields(document.body || document);
    if (standalone.length) forms.push({fields:standalone, buttons:buttons(document),
       method:'', action:''});
  }
  return { title:document.title.slice(0,160), text:(document.body?.innerText || '').slice(0,16000),
    links:Array.from(document.querySelectorAll('a[href]')).filter(visible).slice(0,120)
      .map(a=>({url:a.href,label:(a.innerText || a.getAttribute('aria-label') || '').trim().slice(0,120)})),
    forms, buttons:buttons(document),
    challenge:Array.from(document.querySelectorAll('iframe[src],input[autocomplete],input[name],[data-sitekey]')).slice(0,100)
      .map(el=>[el.getAttribute('src'),el.autocomplete,el.name,el.hasAttribute('data-sitekey')?'captcha':''].join(' '))};
}"""


def redact(text):
    return _PRIVATE.sub("[redacted]", str(text))


@dataclass
class Exploration:
    pages: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    status: str = "NOT_STARTED"
    domains_visited: int = 0
    requests: int = 0
    bytes_received: int = 0
    elapsed_ms: int = 0
    wait_ms: int = 0


class BrowserEngine:
    """One Chromium per service process, an isolated context per inspection."""

    def __init__(self, *, concurrency=None, resolve=public_addresses, fetch=fetch_public, sandbox=True):
        if not sandbox and (resolve is public_addresses or fetch is fetch_public):
            raise ValueError("Live transport requires the Chromium sandbox")
        count = concurrency or integer_env("SARELA_BROWSER_CONCURRENCY", 2, 1, 4)
        self.slots = asyncio.Semaphore(count)
        self.launch_lock = asyncio.Lock()
        self.workers = ThreadPoolExecutor(max_workers=count * 3, thread_name_prefix="public-browser")
        self.resolve = resolve
        self.fetch = fetch
        self.sandbox = sandbox
        self.playwright = None
        self.browser = None

    async def _chromium(self):
        async with self.launch_lock:
            if self.browser and self.browser.is_connected():
                return self.browser
            if self.playwright is None:
                self.playwright = await async_playwright().start()
            # All useful HTTP is fulfilled by the pinned transport. Chromium has
            # neither a usable resolver nor a direct connection fallback.
            self.browser = await self.playwright.chromium.launch(headless=True, chromium_sandbox=self.sandbox, args=[
                "--disable-background-networking", "--disable-quic",
                "--host-resolver-rules=MAP * ~NOTFOUND",
                "--proxy-server=http://127.0.0.1:1", "--proxy-bypass-list=<-loopback>",
                "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
            ])
            return self.browser

    async def close(self):
        try:
            try:
                if self.browser:
                    await self.browser.close()
            finally:
                if self.playwright:
                    await self.playwright.stop()
        finally:
            self.workers.shutdown(wait=False, cancel_futures=True)

    async def explore(self, url, objective, *, instructions, model=None, ask=None, seconds=None):
        started = monotonic()
        result = Exploration()
        seconds = seconds or integer_env("SARELA_BROWSER_SECONDS", 32, 8, 60)
        max_steps = integer_env("SARELA_BROWSER_STEPS", 3, 1, 5)
        try:
            domain, path = target(url)
            url = f"https://{domain}{path}"
            async with asyncio.timeout(seconds):
                async with self.slots:
                    result.wait_ms = round((monotonic() - started) * 1000)
                    loop = asyncio.get_running_loop()
                    addresses = await asyncio.wait_for(
                        loop.run_in_executor(self.workers, self.resolve, domain), timeout=4
                    )
                    browser = await self._chromium()
                    context = await browser.new_context(service_workers="block", accept_downloads=False)
                    try:
                        await self._explore(context, url, objective, instructions, model, ask,
                                            max_steps, addresses[0], result, started + seconds)
                    finally:
                        await context.close()
        except TimeoutError:
            result.status = "TIME_LIMIT"
        except (ValueError, OSError, Error, IndexError):
            result.status = "UNAVAILABLE"
            result.errors.append("DESTINATION_OR_BROWSER_UNAVAILABLE")
        finally:
            result.elapsed_ms = round((monotonic() - started) * 1000)
            logger.info("public_browser status=%s pages=%d domains=%d requests=%d bytes=%d wait_ms=%d elapsed_ms=%d errors=%d",
                        result.status, len(result.pages), result.domains_visited, result.requests,
                        result.bytes_received, result.wait_ms, result.elapsed_ms, len(result.errors))
        return result

    async def _explore(self, context, origin, objective, instructions, model, ask, steps, ip, result, deadline):
        loop = asyncio.get_running_loop()
        page = await context.new_page()
        visited = set()
        candidates = {}
        main_destination = origin
        challenge = False
        request_limit = integer_env("SARELA_BROWSER_REQUESTS", 64, 8, 128)

        async def route_public(route):
            nonlocal challenge
            request = route.request
            if (_CHALLENGE.search(request.url) and request.is_navigation_request()):
                challenge = True
            if (not public_request_allowed(request.url, origin, request.method)
                    or request.resource_type not in {"document", "script", "stylesheet", "xhr", "fetch"}
                    or (request.is_navigation_request() and request.frame == page.main_frame
                        and request.url != main_destination)
                    or result.requests >= request_limit or result.bytes_received >= 12_000_000):
                await route.abort()
                return
            result.requests += 1
            try:
                status, headers, body = await loop.run_in_executor(
                    self.workers, self.fetch, request.url, origin, request.method, ip
                )
                result.bytes_received += len(body)
                if 300 <= status < 400:
                    raise ValueError("Redirect")
                await route.fulfill(status=status, headers=headers, body=body)
            except (OSError, HTTPException, ValueError, Error):
                if len(result.errors) < 20:
                    result.errors.append("RESOURCE_UNAVAILABLE")
                try:
                    await route.abort()
                except Error:
                    pass

        await context.route("**/*", route_public)
        await context.route_web_socket("**/*", lambda socket: socket.close())

        async def visit(url):
            nonlocal main_destination
            main_destination = url
            visited.add(url)
            try:
                response = await page.goto(url, wait_until="domcontentloaded", timeout=8000)
                if not response or response.status >= 400:
                    raise ValueError("Unavailable page")
            except (ValueError, Error):
                result.errors.append("PAGE_UNAVAILABLE")
                return {"navigation_error": "PAGE_UNAVAILABLE", "links": links_for_model()}

            result.domains_visited = 1
            # Allow client rendering without waiting for analytics or a fully idle network.
            try:
                await page.wait_for_load_state("networkidle", timeout=1200)
            except Error:
                pass
            observations = []
            for frame in page.frames[:8]:
                if not public_request_allowed(frame.url, origin, "GET"):
                    continue
                try:
                    observed = await asyncio.wait_for(frame.evaluate(_OBSERVE), timeout=1)
                except (TimeoutError, Error):
                    result.errors.append("FRAME_UNAVAILABLE")
                    continue
                observations.append((frame.url, observed))

            forms, texts, buttons = [], [], []
            for source, observed in observations:
                texts.append({"source": source, "text": redact(observed["text"])})
                buttons.extend(redact(button) for button in observed["buttons"])
                for form in observed["forms"]:
                    forms.append({
                        "source": source, "has_restricted_action": bool(
                            form["action"] and not public_request_allowed(form["action"], origin, "GET")
                        ),
                        "fields": [{**item, "label": redact(item["label"])} for item in form["fields"]],
                        "buttons": [redact(button) for button in form["buttons"]],
                    })
                for link in observed["links"]:
                    if (len(candidates) < 40 and link["label"]
                            and allowed_link(link["url"], origin)
                            and not any(known["url"] == link["url"] for known in candidates.values())):
                        candidates[len(candidates)] = {"url": link["url"], "label": redact(link["label"])}
            intervention = challenge or any(
                _CHALLENGE.search(" ".join(observed["challenge"]) + " " + observed["text"])
                for _, observed in observations
            )
            record = {"url": url, "documents": texts, "forms": forms[:20],
                      "requires_intervention": intervention}
            result.pages.append(record)
            return {
                "title": redact(observations[0][1]["title"]) if observations else "",
                "text": "\n".join(item["text"] for item in texts)[:2400],
                "forms": [{"fields": form["fields"][:12], "buttons": form["buttons"][:8]}
                          for form in forms[:6]],
                "buttons": buttons[:12], "links": links_for_model(),
                "requires_intervention": intervention,
            }

        def links_for_model():
            return [{"index": index, "label": link["label"],
                     "path": redact(urlsplit(link["url"]).path)}
                    for index, link in candidates.items() if link["url"] not in visited][:20]

        initial = await visit(origin)
        if initial.get("requires_intervention"):
            result.status = "USER_ACTION_REQUIRED"
            return
        if not result.pages or not links_for_model():
            result.status = "NO_LINKS" if result.pages else "UNAVAILABLE"
            return

        async def follow(index):
            return await visit(candidates[index]["url"])

        async def stop():
            return {"intervention_requested": True}

        no_arguments = {"type": "object", "properties": {}, "additionalProperties": False}
        tools = ToolRegistry([
            Tool("follow_public_link", "Open an observed read-only link by its index",
                 {"type": "object", "properties": {"index": {"type": "integer"}},
                  "required": ["index"], "additionalProperties": False}, follow,
                 lambda args: set(args) == {"index"} and type(args["index"]) is int
                 and any(link["index"] == args["index"] for link in links_for_model())),
            Tool("request_intervention", "Stop when safe public observation cannot continue",
                 no_arguments, stop, lambda args: not args),
        ])
        decision = await run_loop(
            instructions + " Use only observed same-origin links. Finish when evidence is sufficient. "
            "Never submit, enter data, click buttons, or attempt a challenge.",
            {"objective": objective, "page": initial}, tools, model=model, ask=ask,
            max_steps=steps, timeout=max(0.01, min(60, deadline - monotonic())),
            stop_when=lambda item: "USER_ACTION_REQUIRED" if
            item.get("requires_intervention") or item.get("intervention_requested") else None,
        )
        result.status = decision.status


_shared = None


def shared_browser():
    global _shared
    if _shared is None:
        _shared = BrowserEngine()
    return _shared


async def close_shared_browser():
    global _shared
    if _shared is not None:
        engine, _shared = _shared, None
        await engine.close()
