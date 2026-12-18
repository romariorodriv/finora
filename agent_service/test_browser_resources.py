"""Transport policy regressions independent of a live website or API key."""
import unittest
from unittest.mock import patch

from .core.guardrails import browser_request_target, fetch_public, public_addresses, public_request_allowed, target


class BrowserResourcePolicyTests(unittest.TestCase):
    origin = "https://www.cajaarequipa.pe/creditos"

    def test_versioned_static_files_and_related_hosts(self):
        for url, kind, expected in [
            ("https://www.cajaarequipa.pe/js/form.js?ver=2.1", "script",
             ("www.cajaarequipa.pe", "/js/form.js?ver=2.1")),
            ("https://assets.cajaarequipa.pe/theme.css?v=abc123", "stylesheet",
             ("assets.cajaarequipa.pe", "/theme.css?v=abc123")),
            ("https://cdn.jsdelivr.net/npm/example@1.0/dist/form.mjs", "script",
             ("cdn.jsdelivr.net", "/npm/example@1.0/dist/form.mjs")),
            ("https://www.cajaarequipa.pe/resource", "script",
             ("www.cajaarequipa.pe", "/resource")),
        ]:
            with self.subTest(url=url):
                self.assertEqual(browser_request_target(url, self.origin, "GET", kind), expected)
        self.assertEqual(browser_request_target("https://example.org/form.css?ver=1",
                                                "https://www.example.org/", "GET", "stylesheet"),
                         ("example.org", "/form.css?ver=1"))

    def test_documents_and_non_browser_clients_do_not_inherit_asset_permissions(self):
        url = "https://www.cajaarequipa.pe/form.js?ver=1"
        self.assertFalse(public_request_allowed(url, self.origin, "GET"))
        with self.assertRaises(ValueError):
            browser_request_target(url, self.origin, "GET", "document")
        with self.assertRaises(ValueError):
            browser_request_target("https://assets.cajaarequipa.pe/creditos", self.origin, "GET", "document")
        with patch("agent_service.core.guardrails.PinnedHTTPS") as connection:
            with self.assertRaises(ValueError):
                fetch_public(url, self.origin, "GET", "93.184.216.34")
            connection.assert_not_called()

    def test_rejects_private_unknown_or_ambiguous_destinations(self):
        urls = (
            "https://127.0.0.1/form.js",
            "https://169.254.169.254/form.js",
            "https://www.cajaarequipa.pe.evil.example/form.js",
            "https://cdn.jsdelivr.net.evil.example/form.js",
            "https://unknown.example/form.js",
            "https://cdn.jsdelivr.net:8443/form.js",
            "https://user@cdn.jsdelivr.net/form.js",
            "http://cdn.jsdelivr.net/form.js",
            "https://cdn.jsdelivr.net/api",
            "https://cdn.jsdelivr.net/form.css",
            "https://www.cajaarequipa.pe/submit/form.js",
            "https://www.cajaarequipa.pe/form.js?dni=12345678",
            "https://www.cajaarequipa.pe/form.js?ver=1&token=secret",
            "https://www.cajaarequipa.pe/form.js?v=1&v=2",
            "https://www.cajaarequipa.pe/form.js?v=1%26token%3Dx",
            "https://www.cajaarequipa.pe/form.js?v=1+2",
            "https://www.cajaarequipa.pe/form.js?v=",
            "https://www.cajaarequipa.pe/form.js?v=1#part",
            "https://www.cajaarequipa.pe/api?v=1",
            "https://cdn.jsdelivr.net/a%2f..%2fexample.js",
        )
        for url in urls:
            with self.subTest(url=url), self.assertRaises(ValueError):
                browser_request_target(url, self.origin, "GET", "script")
        for kind, method in [("script", "POST"), ("fetch", "GET"), ("xhr", "GET"), ("image", "GET")]:
            with self.subTest(kind=kind, method=method), self.assertRaises(ValueError):
                browser_request_target("https://www.cajaarequipa.pe/form.js", self.origin, method, kind)

    def test_transport_keeps_version_and_never_passes_credentials_or_bodies(self):
        with patch("agent_service.core.guardrails.PinnedHTTPS") as constructor:
            connection = constructor.return_value
            response = connection.getresponse.return_value
            response.status = 200
            response.getheader.return_value = "identity"
            response.getheaders.return_value = [
                ("Content-Type", "text/javascript"),
                ("Access-Control-Allow-Origin", "*"), ("Set-Cookie", "session=secret"),
                ("Authorization", "secret"),
            ]
            response.read1.side_effect = [b"public script", b""]
            status, headers, body = fetch_public("https://cdn.jsdelivr.net/form.js?ver=2.1",
                                                self.origin, "GET", "93.184.216.34", resource_type="script")
            constructor.assert_called_once_with("cdn.jsdelivr.net", "93.184.216.34")
            self.assertEqual(connection.request.call_args.args, ("GET", "/form.js?ver=2.1"))
            self.assertEqual(set(connection.request.call_args.kwargs), {"headers"})
            self.assertEqual(set(connection.request.call_args.kwargs["headers"]),
                             {"User-Agent", "Accept-Encoding", "Connection", "Accept"})
            self.assertEqual(status, 200)
            self.assertEqual(headers, {"content-type": "text/javascript", "access-control-allow-origin": "*"})
            self.assertEqual(body, b"public script")
            connection.close.assert_called_once()

    def test_dns_rejects_host_with_any_non_public_answer(self):
        with patch("socket.getaddrinfo", return_value=[
            (2, 1, 6, "", ("93.184.216.34", 443)),
            (2, 1, 6, "", ("169.254.169.254", 443)),
        ]):
            with self.assertRaises(ValueError):
                public_addresses("cdn.jsdelivr.net")

    def test_public_static_form_config_only(self):
        self.assertEqual(browser_request_target("https://www.cajaarequipa.pe/assets/form-config.json", self.origin, "GET", "fetch"),
                         ("www.cajaarequipa.pe", "/assets/form-config.json"))
        for url in ("https://www.cajaarequipa.pe/api/form-config.json",
                    "https://www.cajaarequipa.pe/private/form-config.json",
                    "https://www.cajaarequipa.pe/assets/form-config.json?dni=12345678",
                    "https://other.example/assets/form-config.json",
                    "https://www.cajaarequipa.pe/assets/customer.json"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                browser_request_target(url, self.origin, "GET", "fetch")
        with self.assertRaises(ValueError):
            browser_request_target("https://www.cajaarequipa.pe/assets/form-config.json", self.origin, "POST", "xhr")

    def test_public_landing_not_application_execution(self):
        self.assertEqual(target("https://www.cajaarequipa.pe/solicitud-de-prestamo-personal"),
                         ("www.cajaarequipa.pe","/solicitud-de-prestamo-personal"))
        for path in ("/solicitud", "/solicitud-de-prestamo/enviar", "/solicitud-de-credito/submit",
                     "/solicitud-de-prestamo/login", "/solicitud-de-prestamo/aceptar"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                target("https://www.cajaarequipa.pe"+path)
