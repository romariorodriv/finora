import unittest
from .agent_loop import allowed_link
from .workflow import finish, lookup, jobs

class GuardrailTests(unittest.TestCase):
    def test_links(self):
        root="https://example.org/"
        self.assertTrue(allowed_link("https://example.org/prestamos",root))
        for url in ("http://example.org/prestamos","https://other.org/prestamos","https://example.org/login","https://example.org/prestamos?x=1","https://example.org/solicitud"):
            self.assertFalse(allowed_link(url,root))
    def test_no_false_offers(self):
        job={"state":"WAITING_DATA","result":{"results":[{"bank":"Example"}]}}
        result=finish(job,1000,True)
        self.assertEqual(result["state"],"COMPLETED")
        self.assertEqual(result["result"]["offers_verified"],0)
        self.assertEqual(result["result"]["results"][0]["offer_status"],"NOT_EVALUATED")
    def test_consent(self):
        with self.assertRaises(ValueError):
            finish({"state":"WAITING_DATA"},1000,False)
