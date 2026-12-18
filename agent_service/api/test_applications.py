"""Offline application policy and one-shot orchestration tests.

The connector below is synthetic; no actual institution is contacted.
"""
from datetime import datetime, timezone, timedelta
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import Mock
from uuid import uuid4
from ..agents.credit.application_executor import Connector, Receipt
from ..agents.credit.reviewed_flow import ReviewedChannel, enrich, eligible, consent_scope
from .applications import ApplicationAttempts, Approval, validate_profile
from .jobs import JobError

SOURCE = "https://www.viabcp.com/creditos/credito-efectivo/prestamo-personal-bcp"


def source(status="COMPATIBLE_OBJECTIVE", observed=None):
    return {"id":uuid4().hex,"state":"COMPLETED","objective":{"amount":1500,"term_months":5,"purpose":"personal"},
            "result":{"requested_amount":1500,"requested_term_months":5,"results":[{"url":SOURCE,"status":"OK","observed_at":observed or datetime.now(timezone.utc).isoformat(),
                                  "public_screening":{"status":status,"product_source":SOURCE}}]}}


def registry(run):
    return {"BCP":ReviewedChannel(Connector("BCP","CONSULT",frozenset({"email"}),run),
                                   SOURCE,"synthetic-v1","https://www.viabcp.com/privacy-test")}


class PolicyTests(TestCase):
    def test_empty_registry_never_ready(self):
        plan=enrich(source(),{"entities":[{"provider":"viabcp.com","status":"FORM_FOUND"}]})
        self.assertEqual(plan["ready_count"],0)
        self.assertEqual(plan["entities"][0]["execution_status"],"MANUAL_ONLY")
        self.assertFalse(plan["execution_enabled"])

    def test_compatible_fresh_reviewed_required(self):
        reg=registry(Mock())
        self.assertEqual(set(eligible(source(),reg)),{"BCP"})
        self.assertEqual(eligible(source("PENDING"),reg),{})
        self.assertEqual(eligible(source("INCOMPATIBLE_OBJECTIVE"),reg),{})
        self.assertEqual(eligible(source(observed=(datetime.now(timezone.utc)-timedelta(days=2)).isoformat()),reg),{})
        job=source()
        job["objective"]["purpose"]="housing"
        self.assertEqual(eligible(job,reg),{})

    def test_cached_public_product_never_enables_execution(self):
        job = source()
        job["result"]["results"][0].update(cached=True,memory_reused=True)
        self.assertEqual(eligible(job, registry(Mock())), {})

    def test_scope_binds_amount_and_recipient(self):
        reg=registry(Mock())
        job=source()
        scope,_=consent_scope(job,"BCP",reg)
        self.assertEqual(scope["fields"],["email"])
        job["objective"]["amount"]=1600
        self.assertEqual(eligible(job,reg),{})
        job["result"]["requested_amount"]=1600
        changed,_=consent_scope(job,"BCP",reg)
        self.assertNotEqual(scope["scope_id"],changed["scope_id"])

    def test_intervention_and_no_unknown_submission(self):
        job=source("PENDING")
        plan=enrich(job,{"entities":[{"provider":"viabcp.com","status":"USER_ACTION_REQUIRED"}]})
        self.assertEqual(plan["entities"][0]["execution_status"],"USER_ACTION_REQUIRED")
        self.assertFalse(plan["scopes"])

    def test_data_minimization(self):
        validate_profile({"email":"test@example.invalid"},{"email"})
        for profile in ({},{"email":"test@example.invalid","dni":"12345678"},{"email":"bad"}):
            with self.assertRaises(JobError):
                validate_profile(profile,{"email"})


class ExecutionTests(IsolatedAsyncioTestCase):
    async def test_connector_once_and_minimal_fields(self):
        calls=[]
        async def run(profile,objective,key):
            calls.append((profile,objective,key))
            return Receipt("WAITING_EMAIL","synthetic-1")
        reg=registry(run)
        job=source()
        scope,channel=consent_scope(job,"BCP",reg)
        service=ApplicationAttempts(Mock(),reg)
        row=dict(id=uuid4(),provider="BCP",state="SENDING",reference=None,
                 authorized_at=datetime.now(timezone.utc),completed_at=None)
        # DB reservation and completion isolated; SQL concurrency needs integration testing.
        service.reserve=Mock(side_effect=[(row,channel,scope),(row,None,scope)])
        service.finish=Mock(return_value={"state":"WAITING_EMAIL"})
        approval=Approval(provider="BCP",scope_id=scope["scope_id"],authorize=True,profile={"email":"test@example.invalid"})
        self.assertEqual((await service.submit(7,job["id"],approval))["state"],"WAITING_EMAIL")
        await service.submit(7,job["id"],approval)
        self.assertEqual(len(calls),1)
        self.assertEqual(calls[0][0],{"email":"test@example.invalid"})
        self.assertEqual(calls[0][1]["amount"],"1500.00")

    async def test_uncertain_result_never_claims_success(self):
        async def run(*args):
            raise TimeoutError()
        reg=registry(run)
        job=source()
        scope,channel=consent_scope(job,"BCP",reg)
        service=ApplicationAttempts(Mock(),reg)
        row={"id":uuid4()}
        service.reserve=Mock(return_value=(row,channel,scope))
        service.finish=Mock(return_value={"state":"SUBMISSION_UNCONFIRMED"})
        approval=Approval(provider="BCP",scope_id=scope["scope_id"],authorize=True,profile={"email":"test@example.invalid"})
        await service.submit(7,job["id"],approval)
        service.finish.assert_called_once_with(7,row["id"],"SUBMISSION_UNCONFIRMED",None)

class PartnerTransportTests(IsolatedAsyncioTestCase):
    async def test_partner_exact_destination_no_retry_or_redirect(self):
        import httpx
        from ..agents.credit.partner_api import build_partner_channel
        from json import loads
        requests=[]
        def handler(request):
            requests.append(request)
            return httpx.Response(302, headers={"location":"https://unapproved.example.invalid"})
        channel=build_partner_channel(provider="BCP",product_source=SOURCE,
            privacy_url="https://www.viabcp.com/privacy-test",revision="fixture-v1",
            action="CONSULT",fields={"email"},endpoint="https://www.viabcp.com/synthetic-api",
            api_token="not-a-real-token",encode=lambda p,o:{**p,**o},
            decode=lambda _:Receipt("WAITING_EMAIL","synthetic"),transport=httpx.MockTransport(handler))
        with self.assertRaises(ValueError):
            await channel.connector.execute({"email":"test@example.invalid"},{"amount":"1500.00"},"test-key")
        self.assertEqual(len(requests),1)
        self.assertEqual(str(requests[0].url),"https://www.viabcp.com/synthetic-api")
        self.assertEqual(loads(requests[0].content),{"email":"test@example.invalid","amount":"1500.00"})
        self.assertEqual(requests[0].headers["Idempotency-Key"],"test-key")
