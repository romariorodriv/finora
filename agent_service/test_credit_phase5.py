import unittest
from .agents.credit.profile import FinancialProfile
from .agents.credit.affordability import estimate
from .agents.credit.eligibility import annotate
from .agents.credit.ranking import order_by_evidence

class PilotTests(unittest.TestCase):
    def test_affordability(self):
        profile=FinancialProfile(income=5000,expenses=2500,debts=800,employment="DEPENDENT")
        result=estimate(profile,15000,24)
        self.assertGreater(result["monthly_payment"],625)
        self.assertLess(result["available_after"],1700)
        self.assertTrue(result["illustrative"])
    def test_invalid_profile(self):
        with self.assertRaises(ValueError):
            FinancialProfile(income=0,expenses=0,debts=0,employment="OTHER")
    def test_no_approval(self):
        result={"results":[{"bank":"A","public_comparison":{"amount":"WITHIN_TEXT_RANGE"}},{"bank":"B","status":"ERROR"}]}
        order_by_evidence(annotate(result))
        self.assertTrue(all(i["offer_status"]=="NOT_EVALUATED" for i in result["results"]))
