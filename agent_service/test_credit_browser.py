import unittest
from .agents.credit.autonomous_browser import describe,build_application_plan,exercise_fixture
from playwright.async_api import async_playwright
class BrowserTests(unittest.IsolatedAsyncioTestCase):
    def test_fields_and_contract(self):
        forms=[{"action":"https://www.viabcp.com/test","buttons":["Precalificar crédito"],"fields":[{"label":"DNI","type":"text"},{"label":"Correo","type":"email"}]}]
        rows=describe(forms,"https://www.viabcp.com/test")
        self.assertEqual(rows[0]["fields"],["dni","email"])
        self.assertEqual(rows[0]["kind"],"CREDIT_PREQUALIFICATION")
        forms[0]["buttons"]=["Contratar"]
        self.assertEqual(describe(forms,"https://www.viabcp.com/test")[0]["kind"],"CONTRACT_RISK")
    def test_stored_observations_no_claim_of_approval_or_reinspection(self):
        url = "https://lender.example.com/creditos"
        form = {"kind":"CREDIT_PREQUALIFICATION","source":url,"fields":["dni"],
                "required_fields":["dni"],"requires_intervention":False,
                "verification_status":"PUBLIC_PURPOSE_VERIFIED"}
        job = {"id":"test","state":"COMPLETED","result":{"results":[
            {"url":url,"status":"CHANNEL_REVIEW_REQUIRED","observed_forms":[form, dict(form)],
             "navigation":{"pages_inspected":1,"stop_reason":"FINISHED"}},
            {"url":"https://blocked.example.org/prestamo","status":"ERROR",
             "navigation":{"pages_inspected":0,"stop_reason":"HTTP_FORBIDDEN"}},
            {"url":"https://another.example.net/prestamo","status":"CHANNEL_REVIEW_REQUIRED",
             "navigation":{"pages_inspected":1,"stop_reason":"STEP_LIMIT"}},
        ],"market_leads":[{"url":"https://untouched.example.edu/prestamo"}]}}
        from copy import deepcopy
        original = deepcopy(job)
        result = build_application_plan(job)
        self.assertEqual(build_application_plan(job), result)
        self.assertEqual(job, original)
        self.assertEqual(result["evidence_source"], "STORED_RESEARCH")
        self.assertEqual(result["provider_calls"], 0)
        self.assertEqual(result["attempted_count"], 3)
        self.assertEqual(result["inspected_count"], 2)
        self.assertEqual(result["forms_found"],1)
        rows = {row["provider"]:row for row in result["entities"]}
        self.assertEqual(rows["example.org"]["stop_reason"],"HTTP_FORBIDDEN")
        self.assertEqual(rows["example.org"]["status"],"CHANNEL_UNAVAILABLE")
        self.assertEqual(rows["example.net"]["status"],"FORM_NOT_FOUND")
        self.assertEqual(rows["example.edu"]["status"],"CHANNEL_NOT_INSPECTED")
        self.assertEqual(rows["example.edu"]["execution_status"],"CHANNEL_NOT_INSPECTED")
        self.assertEqual(result["submitted_count"],0)
        self.assertEqual(result["confirmed_count"],0)
        self.assertEqual(result["candidate_fields"],["dni"])
        self.assertEqual(result["required_fields"],["dni"])
        self.assertEqual(result["authorized_fields"],[])
    async def test_isolated_form(self):
        async with async_playwright() as p:
            browser=await p.chromium.launch(headless=True)
            try:
                page=await browser.new_page()
                result=await exercise_fixture(page,{"email":"synthetic@example.invalid","amount":1000})
                self.assertIn("responderemos por correo",result)
            finally: await browser.close()
