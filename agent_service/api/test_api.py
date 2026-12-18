"""Offline contract tests. No network, production data or credentials required."""
import unittest
from datetime import datetime, timezone
from unittest.mock import Mock, AsyncMock, patch
from uuid import uuid4

from fastapi.testclient import TestClient

from .accounts import AccountError, cookie_parts
from .config import Settings
from .history import card
from .main import create_app
from .jobs import Objective, encode_objective, job, parse_id, JobError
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
        self.db, self.accounts, self.history, self.jobs = Mock(), Mock(), Mock(), Mock()
        self.applications = Mock()
        self.privacy = Mock()
        self.applications.submit = AsyncMock(return_value={"state":"WAITING_EMAIL"})
        self.token = random_token()
        self.accounts.profile.side_effect = lambda token: PROFILE if token == self.token else None
        app = create_app(settings(), self.db, self.accounts, self.history, self.jobs, self.applications, privacy=self.privacy)
        self.client = TestClient(app, base_url="https://api.sarelaapp.com")
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def signed_in(self):
        self.client.cookies.set("__Host-sarela_session", self.token, domain="api.sarelaapp.com")

    def test_auth_required_and_owner_enforced(self):
        self.assertEqual(self.client.get("/api/v1/agents/tasks").status_code, 401)
        self.history.list.assert_not_called()
        self.signed_in()
        self.history.list.return_value = []
        response = self.client.get("/api/v1/agents/tasks?agent=credit&page=1&status=COMPLETED")
        self.assertEqual(response.status_code, 200)
        self.history.list.assert_called_once_with(7, "COMPLETED", 1)
        self.history.detail.return_value = None
        task_id = uuid4()
        self.assertEqual(self.client.get("/api/v1/agents/tasks/" + str(task_id)).status_code, 404)
        self.history.detail.assert_called_once_with(7, task_id)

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

    def test_application_plan_reopens_stored_result_without_tools(self):
        from .applications import ApplicationAttempts
        source = {"id":uuid4().hex,"state":"COMPLETED","objective":{"amount":3000,"term_months":12},
                  "result":{"results":[{"url":"https://example.org/prestamo","status":"ERROR",
                                       "navigation":{"pages_inspected":0,"stop_reason":"HTTP_FORBIDDEN"}}]}}
        self.jobs.get.return_value = source
        self.applications.plan.side_effect = ApplicationAttempts(self.db, registry={}).plan
        path = "/api/v1/agents/credit/jobs/" + source["id"] + "/application-plan"
        self.assertEqual(self.client.get(path).status_code, 401)
        self.signed_in()
        with patch("agent_service.agents.credit.discovery.inspect", side_effect=AssertionError("unexpected browser")) as scan, \
             patch("agent_service.tools.web_search.search", side_effect=AssertionError("unexpected search")) as search, \
             patch("agent_service.core.llm.ask", side_effect=AssertionError("unexpected model")) as model:
            first = self.client.get(path)
            second = self.client.get(path)
            self.assertEqual(first.status_code, 200)
            self.assertEqual(first.json(), second.json())
            self.assertEqual(first.json()["provider_calls"], 0)
            self.assertEqual(first.json()["attempted_count"], 1)
            self.assertEqual(first.json()["inspected_count"], 0)
            self.jobs.get.assert_called_with(7, source["id"])
            scan.assert_not_called()
            search.assert_not_called()
            model.assert_not_called()
        self.jobs.get.return_value = dict(source, state="INVESTIGATING")
        self.assertEqual(self.client.get(path).status_code, 409)

    def test_application_post_requires_session_origin_and_explicit_scope(self):
        path="/api/v1/agents/credit/jobs/"+uuid4().hex+"/application-execute"
        body={"provider":"Demo","scope_id":"a"*64,"authorize":True,"profile":{"email":"test@example.invalid"}}
        self.assertEqual(self.client.post(path,json=body,headers={"Origin":ORIGIN}).status_code,401)
        self.signed_in()
        self.assertEqual(self.client.post(path,json=body).status_code,403)
        invalid=dict(body,scope_id="bad",profile={"email":"sensitive@example.invalid"})
        response=self.client.post(path,json=invalid,headers={"Origin":ORIGIN})
        self.assertEqual(response.status_code,422)
        self.assertNotIn("sensitive",response.text)
        self.applications.submit.assert_not_called()
        response=self.client.post(path,json=body,headers={"Origin":ORIGIN})
        self.assertEqual(response.status_code,200)
        owner,_,approved=self.applications.submit.call_args.args
        self.assertEqual(owner,7)
        self.assertTrue(approved.authorize)

    def test_jobs_contract_and_csrf(self):
        self.signed_in()
        self.jobs.enqueue.return_value = {"id": "test"}
        data = {"amount": 1500.25, "term_months": 5, "research_only": True}
        path = "/api/v1/agents/credit/jobs"
        self.assertEqual(self.client.post(path, json=data).status_code, 403)
        self.jobs.enqueue.assert_not_called()
        response = self.client.post(path, json=data, headers={"Origin": ORIGIN, "Idempotency-Key": "abc"})
        self.assertEqual(response.status_code, 200)
        owner, objective, key = self.jobs.enqueue.call_args.args
        self.assertEqual((owner, key), (7, "abc"))
        self.assertIn('"amount":1500.25', encode_objective(objective.json_objective()))
        self.assertEqual(self.client.post(path, json={"amount": -1}, headers={"Origin": ORIGIN}).status_code, 422)
        self.jobs.cancel.return_value = {"state": "CANCELLED"}
        self.assertEqual(self.client.delete(path + "/test").status_code, 403)
        self.assertEqual(self.client.delete(path + "/test", headers={"Origin": ORIGIN}).json(), {"state": "CANCELLED"})
        self.jobs.cancel.assert_called_once_with(7, "test")

    def test_job_view(self):
        task_id = uuid4()
        self.assertEqual(parse_id(task_id.hex), task_id)
        with self.assertRaises(JobError):
            parse_id("bad")
        row = {"id": task_id, "agent_type": "credit", "status": "RUNNING", "objective": {},
               "activity": None, "result": None, "parent_task_id": None}
        self.assertEqual(job(row)["state"], "INVESTIGATING")
        self.assertEqual(job(row)["id"], task_id.hex)

    def test_history_card(self):
        now = datetime.now(timezone.utc)
        row = dict(id=uuid4(), agent_type="credit", status="COMPLETED", objective={"amount": 1500},
                   created_at=now, updated_at=now, progress=100, activity={}, result={"completion": "PARTIAL"},
                   available_at=now, memory_excluded=False)
        summary = card(row)
        self.assertIsNone(summary["result"])
        self.assertEqual(summary["quality"], "PARTIAL")
        self.assertFalse(summary["cancellable"])
        self.assertTrue(summary["resumable"])
        self.assertEqual(card(row, True)["result"], row["result"])


if __name__ == "__main__":
    unittest.main()
