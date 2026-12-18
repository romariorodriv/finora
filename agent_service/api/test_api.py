"""Offline contract tests. No network, production data or credentials required."""
import unittest
from unittest.mock import Mock

from fastapi.testclient import TestClient

from .accounts import AccountError, cookie_parts
from .config import Settings
from .main import create_app
from .security import Google, digest, random_token, validate_identity


PROFILE = {"userId": 7, "name": "Test", "email": "test@example.org", "role": "USER"}
ORIGIN = "https://sarelaapp.com"


def settings():
    return Settings("postgresql://localhost/test", "test", "test", ORIGIN,
                    "test-client", "test-secret", "https://api.sarelaapp.com/api/v1/auth/google/callback",
                    "test-encryption")


class SecurityTest(unittest.TestCase):
    def test_crypto_and_browser_binding(self):
        google = Google(settings())
        verifier = random_token()
        encrypted = google.encrypt(verifier)
        self.assertNotEqual(encrypted, verifier)
        self.assertEqual(google.decrypt(encrypted), verifier)
        self.assertNotEqual(google.encrypt(verifier), encrypted)
        state, browser = random_token(), random_token()
        self.assertEqual(cookie_parts(state + "." + browser), (state, browser))
        with self.assertRaises(AccountError):
            cookie_parts(state + ".invalid")

    def test_identity_checks(self):
        nonce = random_token()
        claims = {"iss": "https://accounts.google.com", "aud": "test-client", "sub": "123",
                  "email": "A@EXAMPLE.ORG", "email_verified": True, "nonce": nonce}
        self.assertEqual(validate_identity(claims, "test-client", digest(nonce)), ("123", "a@example.org", "Tu cuenta"))
        for field, value in [("nonce", "other"), ("email_verified", False), ("aud", "other"),
                             ("iss", "https://example.org"), ("azp", "other"), ("sub", "")]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate_identity(dict(claims, **{field: value}), "test-client", digest(nonce))

    def test_no_http_production(self):
        with self.assertRaises(ValueError):
            Settings("postgresql://localhost/test", "u", "p", "http://sarelaapp.com",
                     "g", "s", "https://example.org/callback", "key")


class ApiTest(unittest.TestCase):
    def setUp(self):
        self.db, self.accounts, self.privacy = Mock(), Mock(), Mock()
        self.token = random_token()
        self.accounts.profile.side_effect = lambda token: PROFILE if token == self.token else None
        app = create_app(settings(), self.db, self.accounts, privacy=self.privacy)
        self.client = TestClient(app, base_url="https://api.sarelaapp.com")
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def signed_in(self):
        self.client.cookies.set("__Host-sarela_session", self.token, domain="api.sarelaapp.com")

    def test_account_requires_session(self):
        self.assertEqual(self.client.get("/api/v1/account").status_code, 401)
        self.signed_in()
        self.assertEqual(self.client.get("/api/v1/account").json(), PROFILE)

    def test_old_agent_endpoints_are_not_registered(self):
        self.signed_in()
        for method, path in (("GET", "/api/v1/agents/tasks"),
                             ("POST", "/api/v1/agents/credit/jobs"),
                             ("GET", "/api/v1/agents/credit/pilot/history"),
                             ("POST", "/api/v1/agents/credit/jobs/test/application-execute"),
                             ("POST", "/internal/v1/credit/analyze")):
            with self.subTest(path=path):
                response=self.client.request(method,path,headers={"Origin":ORIGIN})
                self.assertEqual(response.status_code,404)
        self.db.tx.assert_not_called()

    def test_account_deletion_requires_owner_origin_and_confirmation(self):
        path = "/api/v1/account/deletion-request"
        body = {"confirmed": True, "confirmationText": "ELIMINAR"}
        headers = {"Origin": ORIGIN}
        self.assertEqual(self.client.post(path, json=body, headers=headers).status_code, 401)
        self.signed_in()
        self.assertEqual(self.client.post(path, json=body).status_code, 403)
        self.assertEqual(self.client.post(path, json=dict(body, confirmed=False), headers=headers).status_code, 422)
        self.privacy.delete.assert_not_called()
        self.privacy.delete.return_value = False
        response = self.client.post(path, json=body, headers=headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "DELETED")
        self.assertIn("No se pudo confirmar", response.json()["message"])
        self.assertIn("Max-Age=0", response.headers["set-cookie"])
        self.privacy.delete.assert_called_once_with(7)

    def test_gmail_disconnect_remains_available(self):
        self.signed_in()
        self.assertEqual(self.client.get("/api/v1/integrations/gmail/status").json()["status"], "DISABLED")
        path = "/api/v1/integrations/gmail"
        self.assertEqual(self.client.delete(path).status_code, 403)
        self.privacy.disconnect.assert_not_called()
        self.privacy.disconnect.return_value = False
        response = self.client.delete(path, headers={"Origin": ORIGIN})
        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.json()["code"], "GMAIL_LOCAL_DISCONNECTED_EXTERNAL_REVOCATION_UNCONFIRMED")
        self.privacy.disconnect.assert_called_once_with(7)

    def test_account_compatible(self):
        self.signed_in()
        response = self.client.get("/api/v1/account")
        self.assertEqual(response.json(), PROFILE)
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    def test_csrf_and_logout(self):
        self.signed_in()
        self.assertEqual(self.client.post("/api/v1/auth/google/logout").status_code, 403)
        self.accounts.revoke.assert_not_called()
        response = self.client.post("/api/v1/auth/google/logout", headers={"Origin": ORIGIN})
        self.assertEqual(response.status_code, 204)
        self.accounts.revoke.assert_called_once_with(self.token)
        self.assertIn("Max-Age=0", response.headers["set-cookie"])

    def test_login_flow_cookie_and_redirect(self):
        self.accounts.start.return_value = ("https://accounts.google.com/example", "state.browser")
        response = self.client.post("/api/v1/auth/google/start", headers={"Origin": ORIGIN})
        self.assertEqual(response.json()["authorizationUrl"], "https://accounts.google.com/example")
        for flag in ("__Host-sarela_google_flow", "HttpOnly", "Secure", "SameSite=lax"):
            self.assertIn(flag, response.headers["set-cookie"])
        self.accounts.callback.return_value = self.token
        response = self.client.get("/api/v1/auth/google/callback?state=s&code=c", follow_redirects=False)
        self.assertEqual(response.headers["location"], ORIGIN + "/?auth=connected")
        self.assertIn("__Host-sarela_session", response.headers["set-cookie"])
        self.accounts.callback.side_effect = AccountError("GOOGLE_FLOW_INVALID")
        response = self.client.get("/api/v1/auth/google/callback?state=s&code=c", follow_redirects=False)
        self.assertEqual(response.headers["location"], ORIGIN + "/?auth=failed#acceso")


if __name__=="__main__":
    unittest.main()
