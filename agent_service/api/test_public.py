"""No external calls, account credentials, or database required."""
import os
import time
import unittest
from unittest.mock import MagicMock, Mock, patch

from fastapi.testclient import TestClient
from .main import create_app
from .test_api import settings, ORIGIN
from .accounts import AccountSession
from .public import PreviewBudget


class PublicTest(unittest.TestCase):
    def setUp(self):
        self.db, self.accounts = MagicMock(), Mock()
        self.accounts.profile.return_value = None
        self.env = patch.dict(os.environ, {
            "SARELA_PUBLIC_CREDIT": "1", "SARELA_PUBLIC_FX": "1",
            "SARELA_CREDIT_SEARCH": "1", "SARELA_MONEY_ENABLED": "1",
            "SARELA_CREDIT_METRICS": "1",
        })
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client = TestClient(create_app(settings(), self.db, self.accounts, privacy=Mock()),
                                 base_url="https://api.sarelaapp.com")
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        self.headers = {"Origin": ORIGIN}
        self.credit = {"amount": 3000, "term_months": 12}
        self.fx = {"currency": "USD", "counter": "PEN", "side": "SELL", "amount": 100}

    def post(self, path, body):
        return self.client.post("/api/v1/public/" + path, json=body, headers=self.headers)

    def test_credit_memory_only_and_limit(self):
        memory = Mock()
        memory.records.return_value = [
            {"url": f"https://{name}.example.org/credit", "status": status, "checked_at": time.time()}
            for name, status in [("one", "APPLICATION_FOUND"), ("two", "PREQUALIFICATION_FOUND"),
                                 ("three", "APPLICATION_FOUND"), ("four", "APPLICATION_FOUND"),
                                 ("bad", "STOP")]]
        with patch("agent_service.api.public.RouteMemory.configured", return_value=memory), \
             patch("agent_service.api.credit.search") as model, patch("agent_service.api.credit.with_browser") as browser:
            r = self.post("credit/preview", self.credit)
            self.assertEqual(r.status_code, 200)
            self.assertEqual(len(r.json()["candidates"]), 3)
            self.assertEqual(r.json()["total_tokens"], 0)
            self.assertIsNone(r.json()["search_id"])
            self.assertIn("HttpOnly", r.headers["set-cookie"])
            self.assertEqual(self.post("credit/preview", self.credit).status_code, 429)
            model.assert_not_called()
            browser.assert_not_called()
            self.accounts.profile.assert_not_called()

    def test_credit_empty_no_fallback(self):
        with patch("agent_service.api.public.RouteMemory.configured", return_value=None), \
             patch("agent_service.api.credit.search") as model:
            r = self.post("credit/preview", self.credit)
            self.assertEqual(r.json()["candidates"], [])
            model.assert_not_called()

    def test_fx_zero_tokens_and_pair_restricted(self):
        from decimal import Decimal
        data = {"quotes": [{"company":"Test", "url":"https://example.org/", "buy":Decimal("3.50"),
                            "sell":Decimal("3.55"), "observed_at":"2026-12-26T00:00:00+00:00"}],
                "sources_checked":1, "unavailable":[]}
        with patch("agent_service.api.public.quotes.snapshot", return_value=data) as snapshot, \
             patch("agent_service.api.money.discovery.discover") as model:
            r = self.post("fx/compare", self.fx)
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.json()["quotes"][0]["counter_amount"], "350.00")
            self.assertEqual(r.json()["total_tokens"], 0)
            self.assertEqual(self.post("fx/compare", dict(self.fx,currency="EUR")).status_code,422)
            snapshot.assert_called_once_with("USD","PEN")
            model.assert_not_called()

    def test_origin_flags_and_advanced_are_private(self):
        self.assertEqual(self.client.post("/api/v1/public/credit/preview",json=self.credit).status_code,403)
        with patch.dict(os.environ,{"SARELA_PUBLIC_CREDIT":"0"}):
            self.assertEqual(self.post("credit/preview",self.credit).status_code,503)
        with patch.dict(os.environ,{"SARELA_MONEY_ENABLED":"0"}):
            self.assertEqual(self.post("fx/compare",self.fx).status_code,503)
        self.assertEqual(self.client.post("/api/v1/credit/search",json=self.credit,headers=self.headers).status_code,401)
        self.assertEqual(self.client.post("/api/v1/money/discover",json={"currency":"USD"},headers=self.headers).status_code,401)

    def test_events_deduplicate_and_reject_private_data(self):
        from uuid import uuid4
        event={"product":"fx","event":"preview_completed","visit":str(uuid4())}
        self.assertEqual(self.post("events",event).status_code,204)
        self.assertEqual(self.post("events",event).status_code,204)
        self.db.tx.assert_called_once()
        self.assertEqual(self.post("events",dict(event,amount=3000)).status_code,422)

    def test_actual_new_account_callback(self):
        self.accounts.callback.return_value=AccountSession("opaque",True)
        r=self.client.get("/api/v1/auth/google/callback?state=test",follow_redirects=False)
        self.assertEqual(r.headers["location"],ORIGIN+"/?auth=connected&new=1")
        self.accounts.callback.return_value=AccountSession("opaque",False)
        r=self.client.get("/api/v1/auth/google/callback?state=test",follow_redirects=False)
        self.assertEqual(r.headers["location"],ORIGIN+"/?auth=connected")

    def test_ip_limit_even_if_cookie_changes(self):
        b=PreviewBudget()
        for i in range(8):
            b.reserve("credit",str(i),"192.0.2.1")
        from fastapi import HTTPException
        with self.assertRaises(HTTPException):
            b.reserve("credit","new","192.0.2.1")
