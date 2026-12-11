import unittest
from .core.guardrails import allowed_link
from .core.tasks import finish_summary
from .runtime import orchestrator

class GuardrailTests(unittest.TestCase):
    def test_links(self):
        root="https://example.org/"
        self.assertTrue(allowed_link("https://example.org/prestamos",root))
        for url in ("http://example.org/prestamos","https://other.org/prestamos","https://example.org/login","https://example.org/prestamos?x=1","https://example.org/solicitud"):
            self.assertFalse(allowed_link(url,root))
    def test_no_false_offers(self):
        job={"state":"WAITING_DATA","result":{"results":[{"bank":"Example"}]}}
        result=finish_summary(orchestrator.get("credit"),job,1000,True)
        self.assertEqual(result["offers_verified"],0)
        self.assertEqual(result["results"][0]["offer_status"],"NOT_EVALUATED")
    def test_consent(self):
        with self.assertRaises(ValueError):
            finish_summary(orchestrator.get("credit"),{"state":"WAITING_DATA"},1000,False)

    def test_public_evidence(self):
        from .agents.credit.evidence import extract_evidence
        source="https://example.org/prestamos"
        evidence=extract_evidence("Préstamo desde S/ 500 hasta S/ 3000\nPlazo de 12 meses\nTCEA 45% referencial\nTasa variable",source)
        self.assertEqual({e["kind"] for e in evidence},{"amount","term","rate"})
        self.assertTrue(all(e["source"]==source for e in evidence))
        self.assertEqual(extract_evidence("TCEA sin especificar\nPlazo flexible",source),[])

    def test_comparison_is_not_an_offer(self):
        from .agents.credit.comparison import compare
        result={"results":[{"status":"CHANNEL_REVIEW_REQUIRED","public_evidence":[
            {"kind":"amount","text":"Préstamos desde S/ 500 hasta S/ 3,000"},
            {"kind":"term","text":"Plazos de 6 a 12 meses"}]}]}
        compare(result,1000,18)
        self.assertEqual(result["results"][0]["public_comparison"],{"amount":"WITHIN_TEXT_RANGE","term":"OUTSIDE_TEXT_RANGE"})
        compare(result,1000,None)
        self.assertEqual(result["results"][0]["public_comparison"]["term"],"UNKNOWN")
    def test_missing_range_is_unknown(self):
        from .agents.credit.comparison import compare
        result={"results":[{"status":"CHANNEL_REVIEW_REQUIRED","public_evidence":[{"kind":"amount","text":"Préstamo hasta S/ 3000"}]}]}
        compare(result,1000,12)
        self.assertEqual(result["results"][0]["public_comparison"],{"amount":"UNKNOWN","term":"UNKNOWN"})

    def test_public_network_policy(self):
        from .core.guardrails import public_request_allowed
        root="https://example.org/prestamos"
        self.assertTrue(public_request_allowed(root,root,"GET"))
        for url,method in [(root,"POST"),("http://example.org/","GET"),("https://other.org/","GET"),("http://127.0.0.1/","GET"),("https://example.org:8443/","GET"),("https://name@example.org/","GET")]:
            self.assertFalse(public_request_allowed(url,root,method))

    def test_conflicting_ranges_are_unknown(self):
        from .agents.credit.comparison import compare
        result={"results":[{"status":"CHANNEL_REVIEW_REQUIRED","public_evidence":[
            {"kind":"amount","text":"Préstamos desde S/ 500 hasta S/ 3,000"},
            {"kind":"amount","text":"Préstamos desde S/ 8,000 hasta S/ 10,000"}]}]}
        compare(result,1000,12)
        self.assertEqual(result["results"][0]["public_comparison"]["amount"],"UNKNOWN")

    def test_public_policy_refuses_unsafe_destinations_and_allows_unfamiliar_paths(self):
        from .core.guardrails import public_request_allowed
        root = "https://example.org/credito"
        self.assertTrue(allowed_link("https://example.org/options/details", root))
        for url in ("https://example.org/a?code=123", "https://example.org/%256cogin",
                    "https://example.org/a%2fsubmit", "https://127.0.0.1/"):
            self.assertFalse(public_request_allowed(url, root, "GET"))
