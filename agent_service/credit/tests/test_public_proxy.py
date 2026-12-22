"""Offline tests of the public network boundary and form-group evidence."""
import socket
import unittest
from unittest.mock import Mock, patch
from urllib.parse import urlsplit

from ..decision import compact_observation, decision_rejection
from ..public_proxy import PublicProxy


class PublicTransportTests(unittest.TestCase):
    @patch("agent_service.api.credit.sync_playwright")
    @patch("agent_service.api.credit.PublicProxy")
    def test_browser_can_resolve_only_its_proxy_endpoint(self, proxy, playwright):
        from agent_service.api.credit import with_browser
        proxy.return_value.__enter__.return_value = "http://127.0.0.1:43210"
        launch = playwright.return_value.__enter__.return_value.chromium.launch
        operation = Mock(return_value="ok")
        self.assertEqual(with_browser(operation, public=True), "ok")
        options = launch.call_args.kwargs
        self.assertTrue(options["chromium_sandbox"])
        self.assertEqual(options["proxy"], {"server": "http://127.0.0.1:43210",
                                            "bypass": "<-loopback>"})
        self.assertIn("--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
                      options["args"])
        self.assertNotIn("--no-sandbox", options["args"])
        operation.assert_called_once_with(launch.return_value)
        launch.return_value.close.assert_called_once()

    def request(self, target):
        with PublicProxy() as url:
            with socket.socket() as client:
                client.settimeout(3)
                client.connect(("127.0.0.1", urlsplit(url).port))
                client.sendall(f"CONNECT {target} HTTP/1.1\r\nHost: {target}\r\n\r\n".encode())
                return client.recv(1024)

    @patch("agent_service.credit.public_proxy.socket.create_connection")
    def test_private_and_non_https_port_never_connect(self, connect):
        for target in ("127.0.0.1:443", "169.254.169.254:443", "example.com:80"):
            self.assertIn(b"403", self.request(target))
        connect.assert_not_called()

    @patch("agent_service.credit.public_proxy.socket.create_connection")
    @patch("agent_service.credit.public_proxy.resolve_public", side_effect=ValueError("NON_PUBLIC_DESTINATION"))
    def test_private_dns_never_connects(self, resolve, connect):
        self.assertIn(b"403", self.request("example.com:443"))
        connect.assert_not_called()

    @patch("agent_service.credit.public_proxy.socket.create_connection", side_effect=OSError)
    @patch("agent_service.credit.public_proxy.resolve_public", return_value=("8.8.8.8",))
    def test_connect_uses_validated_literal(self, resolve, connect):
        self.request("example.com:443")
        connect.assert_called_once_with(("8.8.8.8", 443), timeout=5)


class FormEvidenceTests(unittest.TestCase):
    def observation(self, field_group, button_group):
        return compact_observation({
            "fields": [{"type": "text", "label": "Documento", "required": False,
                        "disabled": False, "group_id": field_group}],
            "buttons": ["Consultar"], "button_groups": [{"label": "Consultar", "group_id": button_group}],
        }, [], 3000, 12)

    def test_unrelated_button_rejected(self):
        decision = {"action": "PREQUALIFICATION_FOUND", "link_id": None, "reason": "Consulta",
                    "fields": [{"id": 1, "kind": "document_number"}]}
        self.assertEqual(decision_rejection(decision, self.observation("form:0", "form:1"))["evidence_error"],
                         "FORM_GROUP_UNVERIFIED")
        self.assertIsNone(decision_rejection(decision, self.observation("form:0", "form:0")))
