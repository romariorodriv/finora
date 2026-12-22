"""Offline checks using a synthetic page rendered by Chromium."""
import os
import socket
import unittest
from unittest.mock import MagicMock, patch

from playwright.sync_api import TimeoutError, sync_playwright

from ..browser import ReadSession, check_host, inspect, observe, public_host


class BrowserPolicyTests(unittest.TestCase):
    def test_url_requires_https_and_no_credentials(self):
        self.assertEqual(public_host("https://example.com/product?ref=1"), "example.com")
        for url in ("http://example.com", "https://user@example.com", "https://@example.com",
                    "https://example.com:444/", "file:///etc/passwd", "https://example.com\\@other.com"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                public_host(url)

    @patch("agent_service.credit.browser.socket.getaddrinfo")
    def test_dns_only_public_addresses(self, dns):
        dns.return_value = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443))]
        self.assertIsNone(check_host("example.com"))
        dns.return_value += [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254", 443))]
        self.assertEqual(check_host("example.com"), "NON_PUBLIC_DESTINATION")
        dns.side_effect = socket.gaierror()
        self.assertEqual(check_host("example.com"), "DNS_FAILURE")

    @patch("agent_service.credit.browser.check_host", return_value="DNS_FAILURE")
    def test_failed_dns_never_opens_browser_context(self, dns):
        browser = MagicMock()
        result = inspect(browser, "https://example.com")
        self.assertEqual(result["status"], "DNS_FAILURE")
        browser.new_context.assert_not_called()

    @patch("agent_service.credit.browser.check_host", return_value=None)
    def test_http_403_is_not_a_read_page(self, dns):
        browser = MagicMock()
        context = browser.new_context.return_value
        page = context.new_page.return_value
        page.url = "https://example.com/"
        page.goto.return_value.status = 403
        page.goto.return_value.headers = {"content-type": "text/html"}
        result = inspect(browser, page.url)
        self.assertEqual(result["status"], "HTTP_FORBIDDEN")
        self.assertEqual(result["http_status"], 403)
        self.assertIsNone(result["document"])
        page.evaluate.assert_not_called()
        context.close.assert_called_once()

    @patch("agent_service.credit.browser.check_host", return_value=None)
    def test_timeout_distinct_from_forbidden(self, dns):
        browser = MagicMock()
        context = browser.new_context.return_value
        page = context.new_page.return_value
        page.url = "about:blank"
        page.goto.side_effect = TimeoutError("test timeout")
        result = inspect(browser, "https://example.com")
        self.assertEqual(result["status"], "NAVIGATION_TIMEOUT")
        self.assertIsNone(result["http_status"])
        self.assertIsNone(result["document"])
        context.close.assert_called_once()

    @patch("agent_service.credit.browser.check_host", return_value=None)
    def test_non_html_does_not_interpret_document(self, dns):
        browser = MagicMock()
        context = browser.new_context.return_value
        page = context.new_page.return_value
        page.url = "https://example.com/terms.pdf"
        page.goto.return_value.status = 200
        page.goto.return_value.headers = {"content-type": "application/pdf"}
        result = inspect(browser, page.url)
        self.assertEqual(result["status"], "NON_HTML_DOCUMENT")
        self.assertIsNone(result["document"])
        page.evaluate.assert_not_called()

    @patch("agent_service.credit.browser.check_host", return_value=None)
    def test_route_blocks_non_read_method(self, dns):
        browser = MagicMock()
        context = browser.new_context.return_value
        page = context.new_page.return_value
        page.url = "https://example.com/"
        page.goto.return_value.status = 403
        page.goto.return_value.headers = {"content-type": "text/html"}
        route = MagicMock()
        route.request.method = "POST"
        route.request.is_navigation_request.return_value = False

        def install(pattern, handler):
            handler(route)

        context.route.side_effect = install
        result = inspect(browser, page.url)
        self.assertEqual(result["blocked"], {"NON_READ_METHOD": 1})
        route.abort.assert_called_once()
        route.continue_.assert_not_called()


    @patch("agent_service.credit.browser.check_host", return_value=None)
    @patch("agent_service.credit.browser.observe", return_value={"fields": []})
    def test_session_reuses_context_and_page_then_closes(self, observed, dns):
        browser = MagicMock()
        context = browser.new_context.return_value
        page = context.new_page.return_value
        page.goto.return_value.status = 200
        page.goto.return_value.headers = {"content-type": "text/html"}
        with ReadSession(browser) as session:
            page.url = "https://example.com/"
            first = session.read(page.url)
            page.url = "https://example.com/consult"
            second = session.read(page.url)
            self.assertEqual(first["status"], "PAGE_READ")
            self.assertEqual(second["status"], "PAGE_READ")
            context.close.assert_not_called()
        browser.new_context.assert_called_once()
        context.new_page.assert_called_once()
        context.route.assert_called_once()
        page.on.assert_called_once()
        context.close.assert_called_once()
        self.assertEqual(page.goto.call_count, 2)


    @patch("agent_service.credit.browser.check_host", return_value=None)
    @patch("agent_service.credit.browser.observe", return_value={"fields": []})
    def test_frozen_session_blocks_all_methods_and_cannot_read_again(self, observed, dns):
        browser = MagicMock()
        context = browser.new_context.return_value
        page = context.new_page.return_value
        page.url = "https://example.com/consult"
        page.goto.return_value.status = 200
        page.goto.return_value.headers = {"content-type": "text/html"}
        with ReadSession(browser) as session:
            self.assertEqual(session.read(page.url)["status"], "PAGE_READ")
            self.assertFalse(session.freeze("https://other.example/"))
            context.set_offline.assert_not_called()
            self.assertTrue(session.freeze(page.url))
            context.set_offline.assert_called_once_with(True)
            for method in ("GET", "HEAD", "POST"):
                route = MagicMock()
                route.request.method = method
                route.request.is_navigation_request.return_value = False
                session._route(route)
                route.abort.assert_called_once()
                route.continue_.assert_not_called()
            self.assertEqual(session.blocked["FILL_NETWORK_BLOCKED"], 3)
            with self.assertRaises(ValueError):
                session.read(page.url)
            self.assertFalse(session.freeze(page.url))
        context.close.assert_called_once()


class RenderedDocumentTests(unittest.TestCase):
    def test_dynamic_visible_fields_without_values(self):
        # Synthetic offline fixture only; no internet access or user data.
        options = {}
        if os.getenv("SARELA_TEST_CHROMIUM"):
            options["executable_path"] = os.environ["SARELA_TEST_CHROMIUM"]
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, **options)
            try:
                context = browser.new_context(service_workers="block")
                context.route("**/*", lambda route: route.abort())
                page = context.new_page()
                page.set_content("""
                    <title>Crédito demo</title>
                    <style>.hidden { display: none; }</style>
                    <form id="credit">
                      <label for="doc">Tipo de documento</label>
                      <select id="doc" required><option value="PRIVATE_VALUE">DNI</option><option value="other">CE</option></select>
                      <label for="amount">Monto</label>
                      <input id="amount" name="amount" required value="DO_NOT_EXTRACT">
                      <input type="hidden" name="csrf-token" value="HIDDEN_TOKEN">
                      <input class="hidden" name="hidden_css">
                      <button type="submit">Consultar</button>
                    </form>
                    <a href="https://example.com/credit">Ver producto</a>
                    <a href="javascript:void(0)">Ignorar</a>
                    <script>
                      document.body.insertAdjacentHTML('beforeend',
                        '<label for="email">Correo</label><input type="email" id="email" required>');
                    </script>
                """)
                result = observe(page)
                self.assertEqual(result["title"], "Crédito demo")
                self.assertEqual(result["html_forms"], 1)
                self.assertEqual([f["label"] for f in result["fields"]], ["Tipo de documento", "Monto", "Correo"])
                self.assertEqual([f["form_index"] for f in result["fields"]], [0, 0, None])
                self.assertTrue(all(f["required"] for f in result["fields"]))
                self.assertEqual(result["buttons"], ["Consultar"])
                self.assertEqual([f["group_id"] for f in result["fields"]], ["form:0", "form:0", None])
                self.assertEqual(result["button_groups"], [{"label": "Consultar", "group_id": "form:0"}])
                self.assertEqual(result["links"], [{"text": "Ver producto", "url": "https://example.com/credit"}])
                self.assertEqual(result["fields"][0]["options"], ["DNI", "CE"])
                self.assertNotIn("PRIVATE_VALUE", str(result))
                self.assertNotIn("DO_NOT_EXTRACT", str(result))
                self.assertNotIn("HIDDEN_TOKEN", str(result))
                self.assertNotIn("hidden_css", str(result))
            finally:
                browser.close()

