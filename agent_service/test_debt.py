import unittest
from agent_service.agents.debt.specialist import analyze
from agent_service.runtime import orchestrator

class DebtTests(unittest.TestCase):
    def test_registered(self):
        self.assertIn("debt",orchestrator.names())
        self.assertIn("credit",orchestrator.names())

    def test_shortfall(self):
        r=analyze([{"balance":5000,"payment":800}],2000,1500)
        self.assertEqual(r["available"],500)
        self.assertEqual(r["payments"],800)
        self.assertIn("superan",r["reply"])

    def test_unknown_not_zero(self):
        r=analyze([{"balance":1000}],None,None)
        self.assertIsNone(r["payments"])
        self.assertIsNone(r["available"])
        self.assertIn("cuotas",r["missing"])
