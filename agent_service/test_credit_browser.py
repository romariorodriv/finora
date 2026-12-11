import unittest
from .agents.credit.autonomous_browser import describe,discover_forms,exercise_fixture
from playwright.async_api import async_playwright
class BrowserTests(unittest.IsolatedAsyncioTestCase):
    def test_fields_and_contract(self):
        forms=[{"action":"https://www.viabcp.com/test","buttons":["Precalificar crédito"],"fields":[{"label":"DNI","type":"text"},{"label":"Correo","type":"email"}]}]
        rows=describe(forms,"https://www.viabcp.com/test")
        self.assertEqual(rows[0]["fields"],["dni","email"])
        self.assertEqual(rows[0]["kind"],"CREDIT_PREQUALIFICATION")
        forms[0]["buttons"]=["Contratar"]
        self.assertEqual(describe(forms,"https://www.viabcp.com/test")[0]["kind"],"CONTRACT_RISK")
    async def test_no_claim_of_approval(self):
        async def inspect(url, objective):
            return {"status":"CHANNEL_REVIEW_REQUIRED", "observed_forms":[
                {"kind":"CREDIT_PREQUALIFICATION","fields":["dni"],"requires_intervention":False}
            ]}
        job={"id":"test","result":{"results":[{"url":"https://www.viabcp.com/creditos"}]}}
        result=await discover_forms(job,inspect)
        self.assertEqual(result["forms_found"],1)
        self.assertEqual(result["submitted_count"],0)
        self.assertEqual(result["confirmed_count"],0)
        self.assertEqual(result["candidate_fields"],["dni"])
        self.assertEqual(result["required_fields"],[])
        self.assertEqual(result["authorized_fields"],[])
    async def test_isolated_form(self):
        async with async_playwright() as p:
            browser=await p.chromium.launch(headless=True)
            try:
                page=await browser.new_page()
                result=await exercise_fixture(page,{"email":"synthetic@example.invalid","amount":1000})
                self.assertIn("responderemos por correo",result)
            finally: await browser.close()
