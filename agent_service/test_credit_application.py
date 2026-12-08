import unittest
from .agents.credit.application import prepare
class ApplicationPlanTests(unittest.TestCase):
    def test_public_range_never_confirms_eligibility(self):
        result=prepare({"id":"test","result":{"results":[{"url":"https://www.viabcp.com/creditos","public_comparison":{"amount":"WITHIN_TEXT_RANGE"}}]}})
        self.assertEqual(result["ready_count"],0)
        self.assertEqual(result["confirmed_count"],0)
        self.assertEqual(result["entities"][0]["status"],"NOT_EVALUATED")
        self.assertTrue(result["entities"][0]["range_matches"])
        self.assertFalse(result["entities"][0]["submitted"])
    def test_deduplicates_and_does_not_collect_personal_data(self):
        result=prepare({"id":"test","result":{"results":[{"url":"https://www.viabcp.com/a"}],"market_leads":[{"url":"https://viabcp.com/b"},{"url":"http://bad.test"}]}})
        self.assertEqual(result["entities_total"],1)
        self.assertEqual(result["required_fields"],[])
        self.assertEqual(result["submitted_count"],0)
