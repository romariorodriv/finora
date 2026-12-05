import unittest
from agent_service.agents.growth.analysis import evaluate
from agent_service.agents.growth.specialist import run
from agent_service.agents.growth.search_console import SearchConsole

def row(i, c, p, key=None):
    r = {"impressions": i, "clicks": c, "position": p}
    if key is not None:
        r["keys"] = [key]
    return r

class FakeClient:
    def __init__(self):
        self.calls = []
    def query(self, start, end, dimensions):
        self.calls.append((start, end, dimensions))
        rows = [row(100, 1, 10)] if not dimensions else [row(100, 1, 10, "https://sarelaapp.com/calculadora-presupuesto.html" if dimensions == ("page",) else "presupuesto")]
        return {"rows": rows, "row_cap_reached": False}

class GrowthTests(unittest.TestCase):
    def test_low_ctr_and_small_sample(self):
        r = evaluate(row(100, 1, 10), row(120, 2, 10), [row(100, 1, 10, "https://sarelaapp.com/p")], [row(4, 0, 5, "small")])
        self.assertEqual(len(r["actions"]), 1)
        self.assertEqual(r["actions"][0]["kind"], "low_ctr")
        self.assertEqual(r["current"]["ctr"], .01)
    def test_variant_not_duplicate_claim(self):
        r = evaluate({}, {}, [row(1, 0, 5, "http://www.sarelaapp.com/?lang=es")], [])
        self.assertEqual(r["actions"][0]["kind"], "url_variant")
        self.assertIsNone(r["current"]["ctr"])
    def test_drop(self):
        self.assertTrue(any(a["kind"] == "traffic_drop" for a in evaluate(row(30, 1, 9), row(100, 2, 9), [], [])["actions"]))
    def test_periods_and_no_ai_by_default(self):
        c = FakeClient()
        r = run(28, "2026-01-28", client=c)
        self.assertEqual(c.calls[:2], [("2026-01-01", "2026-01-28", ()), ("2025-12-04", "2025-12-31", ())])
        self.assertEqual(r["ai_status"], "disabled")
        self.assertEqual(r["source"], "search_console_api")
    def test_adapter_pagination(self):
        class Response:
            def raise_for_status(self): pass
            def json(self): return {"rows": [row(5, 0, 3)]}
        class Session:
            def post(self, url, json, timeout):
                assert "sc-domain%3Asarelaapp.com" in url
                assert json["dataState"] == "final"
                return Response()
        self.assertFalse(SearchConsole(Session()).query("2026-01-01", "2026-01-02")["row_cap_reached"])
    def test_invalid_metrics(self):
        with self.assertRaises(ValueError):
            evaluate(row(1, 2, 3), {}, [], [])

if __name__ == "__main__":
    unittest.main()
