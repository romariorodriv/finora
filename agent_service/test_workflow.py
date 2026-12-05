import unittest
from .core.guardrails import allowed_link
from .runtime import tasks

class GuardrailTests(unittest.TestCase):
    def test_links(self):
        root="https://example.org/"
        self.assertTrue(allowed_link("https://example.org/prestamos",root))
        for url in ("http://example.org/prestamos","https://other.org/prestamos","https://example.org/login","https://example.org/prestamos?x=1","https://example.org/solicitud"):
            self.assertFalse(allowed_link(url,root))
    def test_no_false_offers(self):
        job={"state":"WAITING_DATA","result":{"results":[{"bank":"Example"}]}}
        result=tasks.finish(job,1000,True)
        self.assertEqual(result["state"],"COMPLETED")
        self.assertEqual(result["result"]["offers_verified"],0)
        self.assertEqual(result["result"]["results"][0]["offer_status"],"NOT_EVALUATED")
    def test_consent(self):
        with self.assertRaises(ValueError):
            tasks.finish({"state":"WAITING_DATA"},1000,False)

    def test_public_evidence(self):
        from .agents.credit.evidence import extract_evidence
        source="https://example.org/prestamos"
        evidence=extract_evidence("Préstamo desde S/ 500 hasta S/ 3000\nPlazo de 12 meses\nTCEA 45% referencial\nTasa variable",source)
        self.assertEqual({e["kind"] for e in evidence},{"amount","term","rate"})
        self.assertTrue(all(e["source"]==source for e in evidence))
        self.assertEqual(extract_evidence("TCEA sin especificar\nPlazo flexible",source),[])
