"""Shared read-only Playwright capability for registered specialists."""
import asyncio
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from hashlib import sha256
from http.client import HTTPException
import logging
from pathlib import Path
import ssl
import re
from time import monotonic
from urllib.parse import urlsplit
from uuid import uuid4

from playwright.async_api import Error, TimeoutError as PlaywrightTimeout, async_playwright

from ..core.budget import integer_env
from ..core.institution_domains import same_public_site
from ..core.engine import run_loop
from ..core.guardrails import (allowed_link, browser_request_target, fetch_public, public_addresses,
                               public_request_allowed, redirect_target, target, public_citation)
from ..core.tools import Tool, ToolRegistry

logger = logging.getLogger(__name__)
_CHALLENGE = re.compile(r"\b(?:recaptcha|hcaptcha|turnstile|captcha|otp|one-time-code)\b|c[o\u00f3]digo de verificaci[o\u00f3]n", re.I)
_PRIVATE = re.compile(r"https?://\S+|[\w.+-]+@[\w.-]+\.[a-z]{2,}|(?<!\d)\d{8,}(?!\d)", re.I)
_CONTROLS = """el => {
  if (!el.getClientRects().length || el.matches(':disabled,[aria-disabled=true]') ||
      el.closest('form,[role=form],a[href],[inert]') || el.getAttribute('form') !== null) return null;
  if (el.matches('details:not([open]) > summary:first-of-type') &&
      !el.querySelector('a,button,input,select,textarea,[role=button]')) return 'disclosure';
  if (!el.matches('button:not([type=submit]):not([type=reset]),[role=button]:not(a[href])')) return null;
  const root = el.getRootNode();
  const id = el.getAttribute('popovertarget') || el.getAttribute('aria-controls');
  const panel = id && root.getElementById(id);
  if (!panel || panel === el || panel.contains(el)) {
    const label = (el.getAttribute('aria-label') || el.innerText || '').trim();
    // A credit CTA may reveal a local form or attempt read-only navigation.
    // Never execute it with network access or inside a form.
    if (/(pre.?aprob|pre.?calif|consult|solicit|evalu|pide|obten|obté[n])/i.test(label) &&
        /(cr[eé]dit|pr[eé]stam|pre.?aprob|pre.?calif|si calific)/i.test(label) &&
        !/(contrat|desembols|firmar|aceptar|enviar)/i.test(label)) return 'credit_entry';
    return null;
  }
  if (panel.matches('[popover]:not(:popover-open)') &&
      (el.getAttribute('popovertargetaction') || 'toggle') !== 'hide') return 'popover';
  if (!panel.getClientRects().length &&
      (el.matches('[aria-expanded=false]') ||
       (el.matches('[role=tab][aria-selected=false]') && panel.matches('[role=tabpanel]'))))
    return 'local_panel';
  return null;
}"""

_OBSERVE = """({stamp, prefix}) => {
  const classify = CONTROL_POLICY;
  const visible = el => {
    const disclosure = el.closest('details:not([open])');
    const summary = el.closest('summary');
    return (!disclosure || summary?.parentElement === disclosure)
      && Boolean(el.getClientRects().length) && getComputedStyle(el).visibility === 'visible';
  };
  const label = el => (Array.from(el.labels || []).map(l => l.innerText).join(' ')
    || el.getAttribute('aria-label') || (el.getAttribute('aria-labelledby') || '').split(/\\s+/)
      .map(id => el.getRootNode().getElementById(id)?.innerText || '').join(' ').trim()
    || el.placeholder || el.name || '').slice(0, 120);
  const fields = block => Array.from(block.querySelectorAll('input,select,textarea,[role=combobox]'))
    .filter(el => visible(el) && !el.matches(':disabled,[aria-disabled=true]') && !['hidden','submit','button','reset'].includes(el.type))
    .slice(0, 24).map(el => ({type: el.type || el.getAttribute('role') || '',
       label: label(el), autocomplete: el.autocomplete || '',
       required: !!el.required || el.getAttribute('aria-required') === 'true'}));
  const buttons = block => Array.from(block.querySelectorAll('button,input[type=submit],[role=button]'))
    .filter(visible).slice(0, 12).map(el => (el.innerText || el.getAttribute('aria-label')
      || (el.type === 'submit' ? el.value : '') || '').trim().slice(0, 100));
  const roots = [document];
  for (let i = 0; i < roots.length && roots.length < 12; i++){
    for (const node of Array.from(roots[i].querySelectorAll('*')).slice(0,1600)){
      if (node.shadowRoot && roots.length < 12) roots.push(node.shadowRoot);
    }
  }
  const select = selector => roots.flatMap(root => Array.from(root.querySelectorAll(selector)));
  const heading = select('h1,h2').filter(visible).slice(0,3).map(el => el.innerText).join(' ');
  const blocks = select('form,[role=form]').filter(visible).slice(0, 12);
  const forms = blocks.map(block => ({fields:fields(block), buttons:buttons(block),
     method:block.method || '', action:block.action || '',
     context:(block.innerText || '').slice(0,420), explicit:true}));
  if (!forms.length) {
    const standalone = fields(document.body || document);
    if (standalone.length) forms.push({fields:standalone, buttons:buttons(document),
       method:'', action:'', context:'', explicit:false});
  }
  const controls = [];
  for (const el of select('summary,button:not([type=submit]):not([type=reset]),[role=button]:not(a[href])').filter(visible).slice(0,100)) {
    const kind = classify(el);
    const label = (el.getAttribute('aria-label') || el.innerText || '').trim().slice(0,100);
    if (!kind || !label || controls.length >= 10) continue;
    const id = prefix + controls.length;
    el.setAttribute(stamp, id);
    controls.push({id, kind, label});
  }
  let text = document.body?.innerText || '';
  if (text.length > 16000) text = text.slice(0, Math.max(0, text.lastIndexOf('\\n', 16000)));
  return { title:document.title.slice(0,160), heading:heading.slice(0,240), text,
    links:select('a[href]').filter(visible).slice(0,500)
      .map(a=>({url:a.href,label:(a.innerText || a.getAttribute('aria-label') || '').trim().slice(0,120)})),
    forms, controls,
    challenge:select('iframe[src],input[autocomplete],input[name],[data-sitekey]').slice(0,100)
      .map(el=>[el.getAttribute('src'),el.autocomplete,el.name,el.hasAttribute('data-sitekey')?'captcha':''].join(' '))};
}""".replace("CONTROL_POLICY", _CONTROLS)


def attributed_form_action(url, source):
    """Attribute only; never authorize requests to form actions."""
    try:
        action = urlsplit(url)
        return bool(same_public_site(action.hostname or "", urlsplit(source).hostname or "")
                    and action.scheme == "https" and action.username is None and action.password is None
                    and action.port in (None, 443) and not action.query and not action.fragment)
    except ValueError:
        return False


def redact(text):
    return _PRIVATE.sub("[redacted]", str(text))


def http_error(status):
    return {401: "HTTP_AUTH_REQUIRED", 403: "HTTP_FORBIDDEN", 404: "HTTP_NOT_FOUND",
            429: "HTTP_RATE_LIMITED"}.get(status, "HTTP_SERVER_ERROR" if status >= 500 else "HTTP_CLIENT_ERROR")


def challenge_code(value):
    match = _CHALLENGE.search(value)
    if match:
        return "OTP_DETECTED" if re.search("otp|one-time|verificaci", match[0], re.I) else "CAPTCHA_DETECTED"
    return None


def cgroup_memory():
    """Linux systemd service memory including Chromium children, when exposed."""
    try:
        group = next(line[3:].strip() for line in Path("/proc/self/cgroup").read_text().splitlines()
                     if line.startswith("0::"))
        if not group or group == "/":
            return None
        return int((Path("/sys/fs/cgroup") / group.lstrip("/") / "memory.current").read_text())
    except (OSError, ValueError, StopIteration):
        return None


@dataclass
class Exploration:
    pages: list = field(default_factory=list)
    attempted_urls: list = field(default_factory=list)
    route_outcomes: dict = field(default_factory=dict)
    errors: list = field(default_factory=list)
    status: str = "NOT_STARTED"
    domains_visited: int = 0
    requests: int = 0
    bytes_received: int = 0
    elapsed_ms: int = 0
    wait_ms: int = 0
    resource_blocks: int = 0
    blocked_resources: Counter = field(default_factory=Counter)
    loaded_resources: Counter = field(default_factory=Counter)
    diagnostics: list = field(default_factory=list)
    model: dict = field(default_factory=dict)
    active_contexts: int = 0
    memory_bytes: int | None = None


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
        self.active_contexts = 0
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

    async def explore(self, url, objective, *, instructions, model=None, ask=None, seconds=None, previous_urls=(), observation_complete=None, form_advisor=None):
        started = monotonic()
        result = Exploration()
        seconds = seconds or integer_env("SARELA_BROWSER_SECONDS", 32, 8, 60)
        max_steps = integer_env("SARELA_BROWSER_STEPS", 3, 1, 5)
        domain = None
        stage = "DESTINATION_REJECTED"
        try:
            domain, path = target(url)
            url = f"https://{domain}{path}"
            async with asyncio.timeout(seconds):
                async with self.slots:
                    result.wait_ms = round((monotonic() - started) * 1000)
                    loop = asyncio.get_running_loop()
                    stage = "DNS_FAILURE"
                    addresses = await asyncio.wait_for(
                        loop.run_in_executor(self.workers, self.resolve, domain), timeout=4
                    )
                    stage = "BROWSER_LAUNCH_FAILED"
                    browser = await self._chromium()
                    context = await browser.new_context(service_workers="block", accept_downloads=False)
                    self.active_contexts += 1
                    result.active_contexts = self.active_contexts
                    stage = "NAVIGATION_ERROR"
                    try:
                        await self._explore(context, url, objective, instructions, model, ask,
                                            max_steps, addresses[0], result, started + seconds, frozenset(previous_urls), observation_complete, form_advisor)
                    finally:
                        try:
                            result.memory_bytes = cgroup_memory()
                            await context.close()
                        finally:
                            self.active_contexts -= 1
        except TimeoutError:
            result.status = "DNS_FAILURE" if stage == "DNS_FAILURE" else "BUDGET_EXHAUSTED"
            result.errors.append(result.status)
        except (ValueError, OSError, Error, IndexError) as exc:
            result.status = ("BROWSER_SANDBOX_FAILED" if stage == "BROWSER_LAUNCH_FAILED"
                             and "sandbox" in str(exc).lower() else stage)
            result.errors.append(result.status)
        finally:
            result.elapsed_ms = round((monotonic() - started) * 1000)
            if result.resource_blocks:
                result.diagnostics.append({"stage": "resource", "code": "RESOURCE_BLOCKED",
                                           "count": result.resource_blocks})
            if not result.model:
                result.model = {"status": "NOT_REACHED", "calls": 0, "responses": 0,
                                "selected": [], "executed": [], "tokens": 0, "usage_reports": 0}
            logger.info("public_browser domain=%s status=%s pages=%d requests=%d blocked=%d blocked_types=%s loaded_types=%s bytes=%d wait_ms=%d elapsed_ms=%d contexts=%d service_memory_bytes=%s errors=%s model=%s",
                        domain or "-", result.status, len(result.pages), result.requests, result.resource_blocks,
                        dict(result.blocked_resources), dict(result.loaded_resources), result.bytes_received, result.wait_ms, result.elapsed_ms,
                        result.active_contexts, result.memory_bytes,
                        result.diagnostics or result.errors, result.model)
        return result

    async def _explore(self, context, origin, objective, instructions, model, ask, steps, ip, result, deadline, previous_urls, observation_complete, form_advisor):
        loop = asyncio.get_running_loop()
        page = await context.new_page()
        visited = set()
        candidates = {}
        next_link = 0
        main_destination = origin
        current_origin = origin
        pins = {target(origin)[0]: ip}
        failed_dns = set()
        dns_lock = asyncio.Lock()
        visited_hosts = set()
        challenge = None
        failure = None
        pending_redirect = None
        observation = {}
        current_forms = []
        records = set()
        controls = {}
        revision = 0
        evidence_revision = 0
        sealed = False
        attempted_entry = []
        stamp = "data-sarela-" + uuid4().hex
        request_limit = integer_env("SARELA_BROWSER_REQUESTS", 128, 8, 128)
        page_request_limit = min(request_limit, integer_env("SARELA_BROWSER_PAGE_REQUESTS", 48, 8, 64))
        page_requests = 0
        entry_from = None
        navigation_ms = 1000 * integer_env("SARELA_BROWSER_NAV_SECONDS", 8, 3, 12)

        def fail(code, status=None, *, main=True):
            nonlocal failure
            if main:
                failure = code
            if len(result.errors) < 30:
                result.errors.append(code)
                result.diagnostics.append({"stage": "document" if main else "resource",
                                           "code": code, "http_status": status})

        def blocked(resource_type, reason):
            result.resource_blocks += 1
            result.blocked_resources[f"{resource_type}:{reason}"] += 1

        async def pin_host(host):
            # Deduplicate lookups across concurrent assets. Each approved host
            # gets its own public address; never reuse the document's pin.
            async with dns_lock:
                if host not in pins:
                    if host in failed_dns:
                        raise ValueError("DNS_FAILURE")
                    try:
                        addresses = await asyncio.wait_for(
                            loop.run_in_executor(self.workers, self.resolve, host), timeout=4
                        )
                        pins[host] = addresses[0]
                    except (TimeoutError, OSError, ValueError, IndexError) as exc:
                        failed_dns.add(host)
                        raise ValueError("DNS_FAILURE") from exc
                return pins[host]

        async def route_public(route):
            nonlocal challenge, pending_redirect, page_requests
            request = route.request
            category = request.resource_type
            if sealed:
                if (request.method == "GET" and request.is_navigation_request()
                        and category == "document" and allowed_link(request.url, current_origin)
                        and request.url not in visited):
                    try:
                        if request.frame == page.main_frame and request.url not in attempted_entry and len(attempted_entry) < 3:
                            attempted_entry.append(request.url)
                    except Error:
                        pass
                blocked(category, "INTERACTION_OFFLINE")
                await route.abort()
                return
            navigation = request.is_navigation_request()
            try:
                own_page = request.frame.page == page
            except Error:
                own_page = False
            if not own_page:
                blocked(category, "POPUP")
                await route.abort()
                return
            main = navigation and request.frame == page.main_frame
            if navigation and _CHALLENGE.search(request.url):
                challenge = challenge_code(request.url)
            document_origin = current_origin
            document_page = page
            try:
                host, _ = browser_request_target(request.url, document_origin, request.method, category)
                reason = "DOCUMENT_NOT_SELECTED" if main and request.url != main_destination else None
            except ValueError as exc:
                reason = str(exc)
            if reason:
                blocked(category, reason)
                if main:
                    fail("DESTINATION_REJECTED")
                await route.abort()
                return
            if (result.requests >= request_limit or result.bytes_received >= 12_000_000
                    or (not main and (page_requests >= page_request_limit or result.requests >= max(1, request_limit - 4)))):
                blocked(category, "BUDGET")
                if main:
                    fail("BUDGET_EXHAUSTED")
                await route.abort()
                return
            result.requests += 1
            page_requests += 1
            try:
                address = await pin_host(host)
                # A DNS lookup can finish after navigation or an offline click.
                if sealed or page is not document_page or current_origin != document_origin:
                    blocked(category, "INTERACTION_OFFLINE" if sealed else "DOCUMENT_CHANGED")
                    await route.abort()
                    return
                url, method = request.url, request.method
                status, headers, body = await loop.run_in_executor(
                    self.workers, lambda: self.fetch(url, document_origin, method, address,
                                                    resource_type=category)
                )
                result.bytes_received += len(body)
                if sealed or page is not document_page or current_origin != document_origin:
                    blocked(category, "INTERACTION_OFFLINE" if sealed else "DOCUMENT_CHANGED")
                    await route.abort()
                    return
                if 300 <= status < 400:
                    if main:
                        try:
                            pending_redirect = redirect_target(request.url, headers.get("location"), origin)
                        except ValueError:
                            fail("REDIRECT_BLOCKED", status)
                    else:
                        fail("REDIRECT_BLOCKED", status, main=False)
                    await route.abort()
                    return
                if status >= 400:
                    if not main:
                        blocked(category, http_error(status))
                    fail(http_error(status), status, main=main)
                elif navigation and headers.get("content-type", "").split(";")[0].lower() not in {
                    "text/html", "application/xhtml+xml",
                }:
                    blocked(category, "NON_HTML_DOCUMENT")
                    fail("NON_HTML_DOCUMENT", main=main)
                    await route.abort()
                    return
                # Respect the browser's MIME checks and do not execute HTML
                # error pages returned from JS/CSS endpoints.
                media_type = headers.get("content-type", "").split(";")[0].strip().lower()
                if status < 400 and category in {"fetch", "xhr"} and media_type != "application/json":
                    blocked(category, "INVALID_ASSET_MIME")
                    fail("INVALID_ASSET_MIME", main=False)
                    await route.abort()
                    return
                if status < 400 and category in {"script", "stylesheet"}:
                    permitted = ({"text/css"} if category == "stylesheet" else {
                        "text/javascript", "application/javascript", "application/x-javascript",
                        "text/ecmascript", "application/ecmascript", "text/jscript",
                    })
                    if media_type not in permitted:
                        blocked(category, "INVALID_ASSET_MIME")
                        fail("INVALID_ASSET_MIME", main=False)
                        await route.abort()
                        return
                await route.fulfill(status=status, headers=headers, body=body)
                if 200 <= status < 300:
                    result.loaded_resources[category] += 1
            except (ssl.SSLError, OSError, HTTPException, ValueError, Error) as exc:
                code = ("TLS_FAILURE" if isinstance(exc, ssl.SSLError) else
                        "NAVIGATION_TIMEOUT" if isinstance(exc, TimeoutError) else
                        str(exc) if str(exc) in {"UNSUPPORTED_ENCODING", "RESOURCE_TOO_LARGE", "DNS_FAILURE"} else
                        "RESOURCE_UNAVAILABLE")
                blocked(category, code)
                fail(code, main=main)
                try:
                    await route.abort()
                except Error:
                    pass

        await context.route("**/*", route_public)
        await context.route_web_socket("**/*", lambda socket: socket.close())
        page.on("popup", lambda popup: popup.close())

        async def navigate(url):
            nonlocal main_destination, current_origin, failure, pending_redirect, page, sealed, page_requests, challenge
            if sealed:
                # Retire the interacted document before reopening the transport.
                await page.close(run_before_unload=False)
                page = await context.new_page()
                page.on("popup", lambda popup: popup.close())
                sealed = False
            for _ in range(4):
                if url in previous_urls:
                    fail("URL_ALREADY_ATTEMPTED")
                    return None
                if url in visited:
                    fail("REDIRECT_LOOP")
                    return None
                host, _ = target(url)
                visited.add(url)
                result.attempted_urls.append(url)
                try:
                    await pin_host(host)
                except ValueError:
                    fail("DNS_FAILURE")
                    result.route_outcomes[url] = "DNS_FAILURE"
                    return None
                main_destination = current_origin = url
                failure = pending_redirect = None
                page_requests = 0
                challenge = None
                try:
                    response = await page.goto(url, wait_until="domcontentloaded", timeout=navigation_ms)
                except PlaywrightTimeout:
                    if not failure:
                        fail("NAVIGATION_TIMEOUT")
                    result.route_outcomes[url] = failure or "NAVIGATION_TIMEOUT"
                    return None
                except Error:
                    if pending_redirect:
                        url = pending_redirect
                        # A failed main-frame load can leave Chromium committing its
                        # error document. Follow the validated hop from a fresh page.
                        await page.close()
                        page = await context.new_page()
                        continue
                    if not failure:
                        fail("NAVIGATION_ERROR")
                    result.route_outcomes[url] = failure or "NAVIGATION_ERROR"
                    return None
                if response and response.status < 400:
                    result.route_outcomes[url] = "FINISHED"
                    return url, response.status
                result.route_outcomes[url] = failure or (http_error(response.status) if response else "NAVIGATION_ERROR")
                return None
            fail("REDIRECT_LIMIT")
            return None

        async def visit(url, source=None):
            nonlocal observation, current_forms, entry_from
            entry_from = source
            response = await navigate(url)
            if not response:
                controls.clear()
                current_forms = []
                observation = {"navigation_error": failure or "NAVIGATION_ERROR", "links": links_for_model(),
                               "requires_intervention": bool(challenge)}
                return observation
            url, http_status = response
            visited_hosts.add(target(url)[0])
            result.domains_visited = len(visited_hosts)
            # Allow client rendering without waiting for analytics or a fully idle network.
            try:
                await page.wait_for_load_state("networkidle", timeout=1200)
            except Error:
                pass
            return await collect(url, http_status)

        async def collect(url, http_status):
            nonlocal observation, revision, evidence_revision, next_link, current_forms
            revision += 1
            controls.clear()
            candidates.clear()
            observations = []
            for frame in page.frames[:8]:
                if not public_request_allowed(frame.url, current_origin, "GET"):
                    continue
                try:
                    observed = await asyncio.wait_for(frame.evaluate(_OBSERVE, {
                        "stamp": stamp, "prefix": f"control_{revision}_{len(observations)}_",
                    }), timeout=1)
                except (TimeoutError, Error):
                    result.errors.append("FRAME_UNAVAILABLE")
                    continue
                observations.append((frame.url, observed))
                for control in observed["controls"]:
                    controls[control["id"]] = (frame, control)

            forms, texts = [], []
            for source, observed in observations:
                texts.append({"source": source, "text": redact(observed["text"]),
                              "title": redact(observed["title"]), "heading": redact(observed["heading"])})
                for form in observed["forms"]:
                    attributed_action = attributed_form_action(form["action"], source)
                    forms.append({
                        "action_attributed": attributed_action,
                        "source": source, "has_restricted_action": bool(
                            form["action"] and not public_request_allowed(form["action"], current_origin, "GET")
                        ),
                        "context": redact(form["context"]), "explicit": form["explicit"],
                        "title": redact(observed["title"]), "heading": redact(observed["heading"]),
                        "fields": [{**item, "label": redact(item["label"])} for item in form["fields"]],
                        "buttons": [redact(button) for button in form["buttons"]],
                    })
                def relevance(link):
                    text = link["label"] + " " + urlsplit(link["url"]).path
                    return bool(re.search(r"pre.?aproba|pre.?califi|solicit|prestam|préstam|cr[eé]dit|eval[uú]a|consult", text, re.I))
                for link in sorted(observed["links"], key=relevance, reverse=True):
                    if (len(candidates) < 40 and link["label"]
                            and link["url"]):
                        try:
                            destination = public_citation(link["url"])
                        except ValueError:
                            continue
                        if (destination in visited or destination in previous_urls
                                or not allowed_link(destination, current_origin)
                                or any(known["url"] == destination for known in candidates.values())):
                            continue
                        candidates[next_link] = {"url": destination, "label": redact(link["label"]), "source": source}
                        next_link += 1
            signal = challenge or next((code for _, observed in observations
                if (code := challenge_code(" ".join(observed["challenge"]) + " " + observed["text"]))), None)
            intervention = bool(signal)
            if signal:
                fail(signal)
                result.route_outcomes[url] = "USER_ACTION_REQUIRED"
            record = {"url": url, "http_status": http_status, "documents": texts, "forms": forms[:20],
                      "requires_intervention": intervention, "entry_from": entry_from}
            fingerprint = sha256(repr(record).encode()).digest()
            if fingerprint not in records:
                records.add(fingerprint)
                evidence_revision += 1
                # Keep the most recent state per document and retain evidence exposed in earlier states.
                for old in result.pages:
                    if old["url"] == url:
                        for key in ("documents", "forms"):
                            for value in record[key]:
                                if value not in old[key]:
                                    old[key].append(value)
                        break
                else:
                    result.pages.append(record)
            current_forms = forms[:6]
            observation = {
                "title": redact(observations[0][1]["title"]) if observations else "",
                "text": "\n".join(item["text"] for item in texts)[:1800],
                "forms": [{"index": index, "fields": form["fields"][:12], "buttons": form["buttons"][:8],
                           "context": form["context"], "heading": form["heading"]}
                          for index, form in enumerate(forms[:6])],
                "controls": [{**control, "label": redact(control["label"])}
                             for _, control in list(controls.values())[:12]], "links": links_for_model(),
                "requires_intervention": intervention,
            }
            return observation

        def links_for_model():
            return [{"index": index, "label": link["label"],
                     "path": redact(urlsplit(link["url"]).path), "host": urlsplit(link["url"]).hostname}
                    for index, link in candidates.items() if link["url"] not in visited and link["url"] not in previous_urls
                    and allowed_link(link["url"], current_origin)][:20]

        def model_state(observation_only=False):
            if observation_only:
                return {key: value for key, value in observation.items() if key != "text"}
            return f"evidence_{evidence_revision}_document_{len(visited)}"

        initial = await visit(origin)
        if initial.get("requires_intervention"):
            result.status = "USER_ACTION_REQUIRED"
            return
        if not result.pages:
            result.status = initial["navigation_error"]
            return

        # A directly observed product and its form may need no model decision.
        # Specialists supply the predicate; generic navigation keeps its behavior.
        if observation_complete and observation_complete(result.pages):
            result.status = "FINISHED"
            result.model = {"status": "NOT_NEEDED", "calls": 0, "responses": 0,
                            "selected": [], "executed": [], "tokens": 0, "usage_reports": 0}
            return

        async def follow(index):
            link = candidates[index]
            return await visit(link["url"], link.get("source"))

        async def find_on_page(term):
            documents = next((item["documents"] for item in result.pages if item["url"] == page.url), [])
            needle = " ".join(term.casefold().split())
            return {"matches": [{"source": doc["source"], "text": line[:360]}
                                for doc in documents for line in doc["text"].splitlines()
                                if needle in " ".join(line.casefold().split())][:4]}

        async def expand(element_id):
            nonlocal sealed, next_link, evidence_revision, current_forms
            attempted_entry.clear()
            frame, control = controls[element_id]
            locator = frame.locator(f'[{stamp}="{element_id}"]')
            if await locator.count() != 1:
                return {"action_status": "STALE_ELEMENT"}
            handle = None
            try:
                handle = await locator.element_handle(timeout=350)
                if not handle or await handle.evaluate(_CONTROLS) != control["kind"]:
                    return {"action_status": "STALE_ELEMENT"}
                sealed = True
                await handle.click(timeout=750, no_wait_after=True)
            except Error:
                return {"action_status": "INTERACTION_BLOCKED"}
            finally:
                if handle:
                    await handle.dispose()
            # Give locally rendered panels a bounded opportunity to appear.
            await asyncio.sleep(.20)
            if control["kind"] == "credit_entry" and len(attempted_entry) == 1:
                candidates.clear()
                candidates[next_link] = {"url": attempted_entry[0], "label": redact(control["label"]), "source": current_origin}
                next_link += 1
                controls.clear()
                evidence_revision += 1
                current_forms = []
                observation.update(links=links_for_model(), controls=[], forms=[], text="")
                return {"action_status": "PUBLIC_ENTRY_OBSERVED", "links": links_for_model()}
            if page.url != current_origin:
                return {"action_status": "UNEXPECTED_DOCUMENT", "requires_intervention": True}
            return await collect(current_origin, result.pages[-1]["http_status"])

        async def refresh():
            if page.url != current_origin or not result.pages:
                return {"action_status": "DOCUMENT_UNAVAILABLE"}
            await asyncio.sleep(.35)
            return await collect(current_origin, result.pages[-1]["http_status"])

        async def stop():
            return {"intervention_requested": True}

        no_arguments = {"type": "object", "properties": {}, "additionalProperties": False}
        observations = [
            Tool("wait_for_dom_change", "Refresh once if a public panel is still rendering", no_arguments,
                 refresh, lambda args: not args),
            Tool("find_on_page", "Find text within the current observation", {
                "type": "object", "properties": {"term": {"type": "string"}},
                "required": ["term"], "additionalProperties": False,
            }, find_on_page, lambda args: set(args) == {"term"} and isinstance(args["term"], str)
                and 2 <= len(args["term"].strip()) <= 60),
            Tool("request_intervention", "Stop when safe public observation cannot continue",
                 no_arguments, stop, lambda args: not args),
        ]
        navigation = [
            Tool("expand_public_section", "Open an observed public section or credit entry offline; any navigation must be selected separately",
                 {"type": "object", "properties": {"element_id": {"type": "string"}},
                  "required": ["element_id"], "additionalProperties": False},
                 expand, lambda args: set(args) == {"element_id"} and isinstance(args["element_id"], str)
                 and any(item["id"] == args["element_id"] for item in observation.get("controls", []))),
            Tool("follow_public_link", "Open an observed read-only link by its index",
                 {"type": "object", "properties": {"index": {"type": "integer"}},
                  "required": ["index"], "additionalProperties": False}, follow,
                 lambda args: set(args) == {"index"} and type(args["index"]) is int
                 and any(link["index"] == args["index"] for link in links_for_model())),
        ]
        tools = ToolRegistry(observations + navigation)
        def stop_on_evidence(item):
            if item.get("requires_intervention") or item.get("intervention_requested"):
                return "USER_ACTION_REQUIRED"
            if (observation_complete and item.get("action_status") != "PUBLIC_ENTRY_OBSERVED"
                    and not item.get("navigation_error") and observation_complete(result.pages)):
                return "FINISHED"
            return None

        def review(content):
            if form_advisor and form_advisor(content, current_forms):
                for form in current_forms:
                    if "model_suggestion" not in form:
                        continue
                    identity = {k: v for k, v in form.items() if k != "model_suggestion"}
                    for record in result.pages:
                        for old in record["forms"]:
                            if {k: v for k, v in old.items() if k != "model_suggestion"} == identity:
                                old["model_suggestion"] = form["model_suggestion"]

        decision = await run_loop(
            instructions + " Follow observed public links or open an offered offline control by ID. "
            "Finish when evidence is sufficient. Prioritize observed links to credit consultations or prequalification, including institution subdomains, and open the form before finishing if possible. Prefer new relevant links or controls over re-reading visible forms. Do not repeat probes, submit, enter data, or attempt challenges."
            + (" For ambiguous current forms, optionally include JSON content {\"forms\":[{\"index\":0,\"kind\":\"CREDIT_EVALUATION\",\"field_index\":0,\"button_index\":0}]} with zero-based indexes into observed fields and buttons. Kinds: CREDIT_EVALUATION, CREDIT_PREQUALIFICATION, CREDIT_APPLICATION, CREDIT_SIMULATOR, COMPARISON, CONTACT. Never infer fields or permissions. This is advisory only." if form_advisor else ""),
            {"objective": objective, "page": initial}, tools, model=model, ask=ask,
            max_steps=steps, adaptive_steps=True, timeout=max(0.01, min(60, deadline - monotonic())),
            working_state=lambda observation=False: model_state(observation),
            stop_when=stop_on_evidence, review_decision=review if form_advisor else None,
        )
        result.status = decision.status
        result.model = {"status": decision.status, **decision.telemetry}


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
