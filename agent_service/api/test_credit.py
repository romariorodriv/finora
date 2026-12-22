"""Credit API contract tests. No lender requests, browser or real data."""
import os
import tempfile
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from .config import Settings
from .main import create_app
from .security import random_token

ORIGIN = "http://localhost:4200"
PROFILE = {"userId": 7, "name": "Test", "email": "test@example.invalid", "role": "USER"}
OBJECTIVE = {"amount": 3000, "term_months": 12}
FOUND = {"status": "CANDIDATES_FOUND", "api_requests": 1, "total_tokens": 2000,
         "candidates": [{"domain": "example.invalid", "title": "Préstamo", "url": "https://example.invalid/"}]}


class CreditApiTests(unittest.TestCase):
    def client(self, *, local=True, public=False, metrics=False, database=None):
        origin = ORIGIN if local else "https://sarelaapp.com"
        redirect = "http://localhost:8080" if local else "https://api.sarelaapp.com"
        settings = Settings("postgresql://localhost/test", "test", "test", origin,
                            "client", "secret", redirect + "/api/v1/auth/google/callback",
                            "test-key", secure_cookies=not local)
        token = random_token()
        accounts = Mock()
        accounts.profile.side_effect = lambda cookie: PROFILE if cookie == token else None
        db = database or Mock()
        with patch.dict(os.environ, {"SARELA_CREDIT_METRICS": "1" if metrics else "0",
                                    "SARELA_CREDIT_SEARCH": "1", "SARELA_CREDIT_LOCAL_RESEARCH": "1",
                                    "SARELA_CREDIT_PUBLIC_RESEARCH": "1" if public else "0"}):
            app = create_app(settings, db, accounts, privacy=Mock())
        client = TestClient(app, base_url=redirect)
        client.__enter__()
        self.addCleanup(client.__exit__, None, None, None)
        self.assertEqual(client.post("/api/v1/credit/search", json=OBJECTIVE,
                                     headers={"Origin": origin}).status_code, 401)
        client.cookies.set(settings.cookie("session"), token)
        client.headers["Origin"] = origin
        return client, db

    @patch("agent_service.api.credit.search", return_value=FOUND)
    @patch("agent_service.api.credit.with_browser")
    def test_search_and_inspect_once_without_user_data(self, browser, search):
        client, db = self.client()
        bad = client.post("/api/v1/credit/search", json={**OBJECTIVE, "dni": "secret"})
        self.assertEqual(bad.status_code, 422)
        self.assertNotIn("secret", bad.text)
        self.assertEqual(client.post("/api/v1/credit/search", json=OBJECTIVE,
                                     headers={"Origin": "https://elsewhere.invalid"}).status_code, 403)
        result = client.post("/api/v1/credit/search", json=OBJECTIVE).json()
        search.assert_called_once_with(3000, 12)
        browser.assert_not_called()

        ticket = result["search_id"]
        path = "/api/v1/credit/inspect"
        self.assertEqual(client.post(path, json={"search_id": ticket, "confirmed": False}).status_code, 422)
        self.assertEqual(client.post(path, json={"search_id": ticket, "confirmed": True,
                                                "url": "https://other.invalid/"}).status_code, 422)
        browser.return_value = {"status": "PREQUALIFICATION_FOUND", "research": {
            "source": "https://example.invalid/", "requirements": {"missing_data": []}},
            "attempts": [], "pages_attempted": 1, "api_requests": 2, "total_tokens": 3000}
        body = {"search_id": ticket, "confirmed": True}
        self.assertEqual(client.post(path, json=body).json()["status"], "PREQUALIFICATION_FOUND")
        self.assertEqual(client.post(path, json=body).status_code, 409)
        self.assertEqual(client.post("/api/v1/credit/search", json=OBJECTIVE).status_code, 429)
        browser.assert_called_once()
        db.tx.assert_not_called()

    @patch("agent_service.api.credit.search", return_value=FOUND)
    @patch("agent_service.api.credit.with_browser")
    def test_production_review_enabled_read_only_and_one_use(self, browser, search):
        client, db = self.client(local=False, public=True)
        result = client.post("/api/v1/credit/search", json=OBJECTIVE).json()
        ticket = result["search_id"]
        self.assertIsNotNone(ticket)
        path = "/api/v1/credit/inspect"
        body = {"search_id": ticket, "confirmed": True}
        self.assertEqual(client.post(path, json={**body, "confirmed": False}).status_code, 422)
        self.assertEqual(client.post(path, json={**body, "fill_test": True}).status_code, 403)
        self.assertEqual(client.post(path, json={**body, "document_number": "secret"}).status_code, 422)
        self.assertEqual(client.post("/api/v1/credit/demo", json={
            **OBJECTIVE, "confirmed": True}).status_code, 403)
        browser.assert_not_called()
        browser.return_value = {"status": "APPLICATION_FOUND", "research": {
            "source": "https://example.invalid/form", "requirements": {"missing_data": []}},
            "attempts": [], "pages_attempted": 1, "api_requests": 2, "total_tokens": 3000}
        response = client.post(path, json=body)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "APPLICATION_FOUND")
        self.assertFalse(response.json()["submitted"])
        self.assertFalse(response.json()["execution_enabled"])
        self.assertIsNone(response.json()["fill_test"])
        self.assertTrue(browser.call_args.kwargs["public"])
        self.assertEqual(client.post(path, json=body).status_code, 409)
        search.assert_called_once_with(3000, 12)
        db.tx.assert_not_called()

    @patch("agent_service.api.credit.search", return_value=FOUND)
    @patch("agent_service.api.credit.with_browser")
    def test_production_cannot_start_browser_even_with_local_flag(self, browser, search):
        client, _ = self.client(local=False)
        self.assertIsNone(client.post("/api/v1/credit/search", json=OBJECTIVE).json()["search_id"])
        self.assertEqual(client.post("/api/v1/credit/inspect", json={
            "search_id": "a" * 32, "confirmed": True}).status_code, 403)
        self.assertEqual(client.post("/api/v1/credit/demo", json={
            **OBJECTIVE, "confirmed": True}).status_code, 403)
        browser.assert_not_called()

    @patch("agent_service.api.credit.monotonic", return_value=100)
    @patch("agent_service.api.credit.search", return_value=FOUND)
    @patch("agent_service.api.credit.with_browser")
    def test_production_learns_after_inspection_and_reuses_across_objectives(self, browser, search, clock):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
                "SARELA_CREDIT_MEMORY_PATH": str(Path(directory) / "memory.json")}):
            client, _ = self.client(local=False, public=True)
            first = client.post("/api/v1/credit/search", json=OBJECTIVE).json()
            self.assertEqual(first["discovery_source"], "WEB_SEARCH")
            browser.assert_not_called()
            path = "/api/v1/credit/inspect"
            body = {"search_id": first["search_id"], "confirmed": True}
            browser.return_value = {"status": "PREQUALIFICATION_FOUND", "research": {
                "source": "https://example.invalid/form", "requirements": {"missing_data": []}},
                "attempts": [{"url": FOUND["candidates"][0]["url"], "status": "PREQUALIFICATION_FOUND",
                              "source": "https://example.invalid/form"}],
                "pages_attempted": 1, "api_requests": 2, "total_tokens": 3000}
            self.assertEqual(client.post(path, json=body).status_code, 200)
            clock.return_value = 111
            second = client.post("/api/v1/credit/search", json={"amount": 900, "term_months": 6}).json()
            self.assertEqual(second["discovery_source"], "MEMORY")
            self.assertEqual(second["api_requests"], 0)
            self.assertEqual(second["candidates"][0]["url"], "https://example.invalid/form")
            self.assertIsNotNone(second["search_id"])
            search.assert_called_once_with(3000, 12)
            browser.assert_called_once()
            self.assertEqual(client.post(path, json={"search_id": second["search_id"],
                                                  "confirmed": False}).status_code, 422)
            browser.assert_called_once()

            # Explicit fresh search remains available and preserves authorization.
            clock.return_value = 122
            result = client.post("/api/v1/credit/search", json={**OBJECTIVE, "fresh": True}).json()
            self.assertEqual(result["discovery_source"], "WEB_SEARCH")
            search.assert_called_with(3000, 12, avoid_urls=["https://example.invalid/form"])
            self.assertEqual(client.post(path, json={"search_id": second["search_id"],
                                                  "confirmed": True}).status_code, 409)

    @patch("agent_service.api.credit.with_browser")
    def test_demo_only_after_confirm(self, browser):
        client, _ = self.client()
        path = "/api/v1/credit/demo"
        self.assertEqual(client.post(path, json={**OBJECTIVE, "confirmed": False}).status_code, 422)
        self.assertEqual(client.post(path, json={**OBJECTIVE, "confirmed": True, "phone":"private"}).status_code, 422)
        browser.assert_not_called()
        browser.return_value = {"status": "DEMO_RECEIVED", "fixture_submitted": True,
                                "research": {"continuation": {"filled_fields": []}},
                                "api_requests": 0, "total_tokens": 0}
        response = client.post(path, json={**OBJECTIVE, "confirmed": True})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["fixture_submitted"])
        self.assertFalse(response.json()["submitted"])
        self.assertTrue(response.json()["synthetic_data"])
        browser.assert_called_once()

    def test_private_metrics_and_event_contract(self):
        client, db = self.client(metrics=True)
        path = "/api/v1/credit/"
        self.assertEqual(client.get(path+"metrics").status_code, 403)
        for event in ({"event": "unknown"}, {"event": "landing_view", "amount": 100}):
            self.assertEqual(client.post(path+"events", json=event).status_code, 422)
        for extra in ({"helpful": 1}, {"reason": "free"}, {"comment": "x"*501}, {"user_id": 1}):
            body = {"research_id": "a"*32, "helpful": True, **extra}
            self.assertEqual(client.post(path+"feedback", json=body).status_code, 422)
        client.cookies.clear()
        self.assertEqual(client.get(path+"metrics").status_code, 401)
        self.assertEqual(client.post(path+"feedback", json={"research_id":"a"*32,"helpful":False}).status_code, 401)
        db.tx.assert_not_called()
