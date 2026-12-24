"""Manual public-page probe, separate from search and the authenticated API."""
import argparse
import ipaddress
import json
import socket
from collections import Counter
from time import monotonic
from urllib.parse import urlsplit, urlunsplit

from playwright.sync_api import Error, TimeoutError, sync_playwright


def public_host(url):
    """Basic destination screening; not a network-isolation boundary."""
    try:
        parts = urlsplit(url)
        if (parts.scheme != "https" or not parts.hostname
                or parts.username is not None or parts.password is not None
                or parts.port not in (None, 443)
                or any(c.isspace() or ord(c) < 32 or c == "\\" for c in url)):
            raise ValueError
    except ValueError:
        raise ValueError("INVALID_PUBLIC_HTTPS_URL") from None
    hostname = parts.hostname
    try:
        literal = ipaddress.ip_address(hostname)
    except ValueError:
        if hostname.rstrip(".").lower().endswith(".localhost") or "." not in hostname:
            raise ValueError("NON_PUBLIC_DESTINATION") from None
    else:
        if not literal.is_global or literal.is_multicast:
            raise ValueError("NON_PUBLIC_DESTINATION")
    return hostname


def display_url(url):
    """Do not send or print query strings or challenge tokens in this flow."""
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


def resolve_public(host):
    """Resolve once and return only a fully public address set."""
    try:
        addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError:
        raise ValueError("DNS_FAILURE") from None
    if not addresses:
        raise ValueError("DNS_FAILURE")
    resolved = []
    for address in addresses:
        ip = ipaddress.ip_address(address[4][0])
        if not ip.is_global or ip.is_multicast:
            raise ValueError("NON_PUBLIC_DESTINATION")
        resolved.append(str(ip))
    return tuple(dict.fromkeys(resolved))


def check_host(host):
    """Reject DNS failures and non-public addresses before allowing a request."""
    try:
        resolve_public(host)
    except ValueError as error:
        return str(error)
    return None


# Shared scan: read-only observation and the offline filler use the same order
# and descriptors. Element handles are never sent to the model.
GROUP_JS = """
        const nodes = [...document.querySelectorAll('*')];
        const controlSelector = 'input:not([type=hidden]):not([type=submit]), select, textarea';
        const buttonSelector = 'button, input[type=submit], [role=button]';
        const group = el => {
            if (el.form) return 'form:' + forms.indexOf(el.form);
            const explicit = el.closest('form, [role=form]');
            if (explicit) return explicit.tagName === 'FORM' ?
                'form:' + forms.indexOf(explicit) : 'dom:' + nodes.indexOf(explicit);
            // A JS form must have a bounded common container. Never group
            // separate native forms or the whole page as a single form.
            for (let parent = el.parentElement, depth = 0;
                 parent && parent !== document.body && depth < 7;
                 parent = parent.parentElement, depth++) {
                if (parent.querySelector('form, [role=form]')) return null;
                if ([...parent.querySelectorAll(controlSelector)].some(visible) &&
                    [...parent.querySelectorAll(buttonSelector)].some(visible))
                    return 'dom:' + nodes.indexOf(parent);
            }
            return null;
        };
"""

FIELD_SCAN_JS = """() => {
        const clean = (s, n = 160) => String(s || '').trim().replace(/\\s+/g, ' ').slice(0, n);
        const visible = el => el.getClientRects().length > 0 &&
            getComputedStyle(el).visibility === 'visible' &&
            getComputedStyle(el).display !== 'none';
        const forms = [...document.forms];
        """ + GROUP_JS + """
        return [...document.querySelectorAll('input, select, textarea')]
            .filter(el => visible(el) && !['hidden','submit','reset','button','image'].includes(el.type))
            .slice(0, 40).map(el => ({element: el, field: {
                type: el.type || el.tagName.toLowerCase(),
                label: clean([...el.labels || []].map(x => x.innerText).join(' ') ||
                    el.getAttribute('aria-label') || el.getAttribute('placeholder') || el.name),
                required: el.required || el.getAttribute('aria-required') === 'true',
                disabled: el.disabled,
                form_index: el.form ? forms.indexOf(el.form) : null,
                group_id: group(el),
                ...(el.tagName === 'SELECT' ? {
                    options: [...el.options].slice(0, 12).map(option => clean(option.text, 80))
                } : {})
            }}));
    }"""


def observe(page):
    """Read one rendered document; never inspect values entered in fields."""
    return page.evaluate("""() => {
        const clean = (s, n = 160) => String(s || '').trim().replace(/\\s+/g, ' ').slice(0, n);
        const visible = el => el.getClientRects().length > 0 &&
            getComputedStyle(el).visibility === 'visible' &&
            getComputedStyle(el).display !== 'none';
        const forms = [...document.forms];
        """ + GROUP_JS + """
        const fields = (""" + FIELD_SCAN_JS + """)().map(item => item.field);
        const links = [...document.querySelectorAll('a[href]')]
            .filter(el => visible(el) && el.protocol === 'https:' && clean(el.innerText))
            .slice(0, 40).map(el => ({text: clean(el.innerText), url: el.href}));
        const button_groups = [...document.querySelectorAll(buttonSelector)]
            .filter(visible).slice(0, 30).map(el => ({label: clean(el.innerText ||
                el.getAttribute('aria-label') || (el.type === 'submit' ? el.value : '')),
                group_id: group(el)})).filter(item => item.label);
        const buttons = button_groups.map(item => item.label);
        return {
            title: clean(document.title),
            text_excerpt: (document.body?.innerText || '').trim().slice(0, 6000),
            html_forms: forms.length,
            fields, links, buttons, button_groups,
            iframes: document.querySelectorAll('iframe').length
        };
    }""")


class ReadSession:
    """One disposable read-only browser context/page for a reviewed research run."""

    def __init__(self, browser):
        self.browser = browser
        self.context = None
        self.page = None
        self.frozen = False

    def __enter__(self):
        return self

    def __exit__(self, *_):
        if self.context is not None:
            self.context.close()
            self.context = None
            self.page = None

    def _route(self, route):
        request = route.request
        self.requests["attempts"] += 1
        reason = None
        if self.frozen:
            reason = "FILL_NETWORK_BLOCKED"
        elif self.requests["attempts"] > 120:
            reason = "REQUEST_LIMIT"
        elif request.method not in ("GET", "HEAD"):
            reason = "NON_READ_METHOD"
        else:
            try:
                destination = public_host(request.url)
                if destination not in self.checked:
                    self.checked[destination] = check_host(destination)
                reason = self.checked[destination]
            except ValueError as error:
                reason = str(error)
        if reason:
            self.blocked[reason] += 1
            if request.is_navigation_request() and request.resource_type == "document":
                self.document_block = reason
            route.abort()
        else:
            self.requests["allowed"] += 1
            route.continue_()

    def _block_socket(self, ws):
        self.blocked["WEBSOCKET"] += 1
        ws.close()

    def _response(self, response):
        if response.request.is_navigation_request() and response.request.resource_type == "document":
            try:
                if response.frame == self.page.main_frame:
                    self.document_response.update(status=response.status,
                                                  content_type=response.headers.get("content-type", ""))
            except Error:
                pass

    def freeze(self, expected_url):
        """Irreversibly block routed requests and set this context offline.

        The context is discarded after the synthetic fill test. This is not
        an OS network isolation boundary and must not be used for real PII.
        """
        if self.frozen or self.context is None or self.page is None:
            return False
        if self.page.url != expected_url:
            return False
        self.frozen = True
        try:
            self.context.set_offline(True)
            return self.page.url == expected_url
        except Error:
            return False

    def read(self, url):
        """Read a page without filling fields; reset the existing per-read limits."""
        if self.frozen:
            raise ValueError("Frozen session cannot navigate")
        started = monotonic()
        result = {"url": url, "status": "NOT_OPENED", "http_status": None,
                  "final_url": None, "document": None, "api_requests": 0}
        try:
            host = public_host(url)
        except ValueError as error:
            return {**result, "status": str(error), "elapsed_ms": 0}
        failure = check_host(host)
        if failure:
            return {**result, "status": failure,
                    "elapsed_ms": round((monotonic() - started) * 1000)}

        self.checked = {host: None}
        self.requests = Counter()
        self.blocked = Counter()
        self.document_block = None
        self.document_response = {}
        if self.context is None:
            self.context = self.browser.new_context(service_workers="block", accept_downloads=False)
            self.context.route("**/*", self._route)
            self.context.route_web_socket("**/*", self._block_socket)
            self.page = self.context.new_page()
            self.page.on("response", self._response)
        page = self.page
        try:
            response = page.goto(url, wait_until="domcontentloaded", timeout=20_000)
            if response is not None:
                self.document_response.update(status=response.status,
                                         content_type=response.headers.get("content-type", ""))
            result["final_url"] = page.url
            if self.document_response.get("status", 0) >= 400:
                result["status"] = "HTTP_FORBIDDEN" if self.document_response["status"] == 403 else "HTTP_ERROR"
            elif "application/pdf" in self.document_response.get("content_type", "").lower():
                result["status"] = "NON_HTML_DOCUMENT"
            elif self.document_response.get("content_type") and "html" not in self.document_response["content_type"].lower():
                result["status"] = "NON_HTML_DOCUMENT"
            elif not self.document_response.get("status"):
                result["status"] = "NO_DOCUMENT_RESPONSE"
            else:
                # Bounded settling time for client-rendered fields, not network-idle.
                page.wait_for_timeout(1200)
                result["final_url"] = page.url
                if self.document_response.get("status", 0) >= 400:
                    result["status"] = "HTTP_ERROR"
                elif "pdf" in self.document_response.get("content_type", "").lower():
                    result["status"] = "NON_HTML_DOCUMENT"
                else:
                    result["document"] = observe(page)
                    result["status"] = "PAGE_READ"
        except TimeoutError:
            result["status"] = "NAVIGATION_TIMEOUT"
        except Error as error:
            if "application/pdf" in self.document_response.get("content_type", "").lower():
                result["status"] = "NON_HTML_DOCUMENT"
            elif self.document_block:
                result["status"] = self.document_block
            elif "ERR_NAME_NOT_RESOLVED" in str(error):
                result["status"] = "DNS_FAILURE"
            else:
                result["status"] = "NAVIGATION_ERROR"
        result["http_status"] = self.document_response.get("status")
        if result["http_status"] == 403:
            result["status"] = "HTTP_FORBIDDEN"
        result["final_url"] = result["final_url"] or page.url
        result["requests"] = dict(self.requests)
        result["blocked"] = dict(self.blocked)
        result["elapsed_ms"] = round((monotonic() - started) * 1000)
        return result


def inspect(browser, url):
    """Stand-alone probe, preserving the one-page disposable context contract."""
    with ReadSession(browser) as session:
        return session.read(url)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("urls", nargs="+", help="URLs públicas HTTPS comprobadas por el operador")
    args = parser.parse_args()
    if len(args.urls) > 6:
        parser.error("Máximo seis URLs por prueba")
    for url in args.urls:
        try:
            public_host(url)
        except ValueError:
            parser.error("Se requieren URLs HTTPS públicas sin credenciales")
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(headless=True, chromium_sandbox=True)
        except Error:
            parser.exit(1, "ERROR: Chromium no inició. Instala Chromium de Playwright y verifica el sandbox; no se desactiva automáticamente.\n")
        try:
            for url in args.urls:
                print(json.dumps(inspect(browser, url), ensure_ascii=False, indent=2), flush=True)
        finally:
            browser.close()


if __name__ == "__main__":
    main()

