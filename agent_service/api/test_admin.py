"""Offline access-control and reporting contract tests."""
import os
import unittest
from contextlib import contextmanager
from datetime import date
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
from .main import create_app
from .pilot import _report_filters
from .test_api import settings


class AdminTests(unittest.TestCase):
    def setUp(self):
        self.db, self.accounts = Mock(), Mock()
        self.db.tx.side_effect = self.transaction
        self.conn = Mock()
        self.accounts.profile.return_value = None
        self.client = TestClient(create_app(settings(), self.db, self.accounts, privacy=Mock()),
                                 base_url="https://api.sarelaapp.com")
        self.addCleanup(self.client.close)
        env = patch.dict(os.environ, SARELA_CREDIT_METRICS="1")
        env.start()
        self.addCleanup(env.stop)

    @contextmanager
    def transaction(self):
        yield self.conn

    def test_requires_admin(self):
        for path in ("pilot", "users", "credit-feedback"):
            for role, status in ((None,401),("USER",403)):
                self.accounts.profile.return_value = {"role":role} if role else None
                response = self.client.get("/api/v1/admin/"+path)
                self.assertEqual(response.status_code,status)
                self.assertEqual(response.headers["cache-control"],"no-store")
        self.db.tx.assert_not_called()

    def test_filters_require_valid_dates_and_tags(self):
        self.accounts.profile.return_value = {"role":"ADMIN"}
        for query in ("start=2026-02-01&end=2026-01-01","start=2000-01-01&end=2026-01-01",
                      "campaign=a%40b.com","offset=-1","offset=100001","product=invalid"):
            self.assertEqual(self.client.get("/api/v1/admin/pilot?"+query).status_code,422,query)
        self.db.tx.assert_not_called()

    def test_report_parameters_and_pagination(self):
        self.accounts.profile.return_value = {"role":"ADMIN"}
        events = [{"product":"fx","event":"product_view","hits":7}]
        comments = [{"comment":"fixture"}]*51
        options = [{"utm_source":"instagram","utm_campaign":"fx_piloto_01"}]
        self.conn.execute.side_effect = [Mock(**{"fetchall.return_value":r}) for r in (events,comments,options)]
        result = self.client.get("/api/v1/admin/pilot?product=fx&campaign=fx_piloto_01&source=instagram"
                                 "&start=2026-12-01&end=2026-12-31&offset=50")
        self.assertEqual(result.status_code,200,result.text)
        data = result.json()
        self.assertEqual(data["events"],events)
        self.assertEqual(len(data["feedback"]),50)
        self.assertTrue(data["has_more_feedback"])
        sql, params = self.conn.execute.call_args_list[0].args
        self.assertIn("NOT (utm_campaign",sql)
        self.assertNotIn("fx_piloto_01",sql)
        self.assertEqual(params,(date(2026,12,1),date(2026,12,31),"fx","fx_piloto_01","instagram"))
        self.assertEqual(self.conn.execute.call_args_list[1].args[1][-1],50)
        self.assertNotIn("utm_campaign=%s",self.conn.execute.call_args_list[2].args[0])

    def test_traffic_mode_and_untagged_filter(self):
        for traffic in ("external","qa","all"):
            sql,args = _report_filters(None,"","",traffic,date(2026,12,1),date(2026,12,31))
            self.assertEqual(args[-2:],("",""))
            self.assertEqual("utm_campaign ~" in sql,traffic!="all")
            self.assertEqual("NOT " in sql,traffic=="external")

    def test_users_only_selects_required_fields(self):
        self.accounts.profile.return_value = {"role":"ADMIN"}
        self.conn.execute.side_effect = [
            Mock(**{"fetchone.return_value":{"total":51}}),
            Mock(**{"fetchall.return_value":[{"email":"test@example.org","role":"USER","created_at":"2026-12-01"}]*51})
        ]
        data = self.client.get("/api/v1/admin/users").json()
        self.assertEqual(data["total"],51)
        self.assertEqual(len(data["users"]),50)
        self.assertTrue(data["has_more"])
        query = self.conn.execute.call_args.args[0]
        self.assertIn("SELECT email,role,created_at",query)
        self.assertNotIn("password",query)

    def test_disabled_pilot(self):
        self.accounts.profile.return_value = {"role":"ADMIN"}
        with patch.dict(os.environ,SARELA_CREDIT_METRICS="0"):
            self.assertEqual(self.client.get("/api/v1/admin/pilot").status_code,503)
        self.db.tx.assert_not_called()

    def test_registered_credit_feedback(self):
        self.accounts.profile.return_value = {"role":"ADMIN"}
        self.conn.execute.return_value.fetchall.return_value = [{"comment":"fixture","helpful":True}]
        r = self.client.get("/api/v1/admin/credit-feedback?start=2026-12-01&end=2026-12-31")
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()["feedback"][0]["comment"],"fixture")
        self.assertIn("rated_at IS NOT NULL",self.conn.execute.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
