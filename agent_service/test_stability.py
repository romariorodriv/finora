import unittest
from .agents.credit.application import prepare
from .agents.credit.comparison import compare, range_evidence
from .agents.credit.evidence import extract_evidence

def row(bank, rate, term="De 6 a 24 meses"):
    url = f"https://{bank.lower()}.example/credito"
    return dict(bank=bank, url=url, public_evidence=[
        dict(kind=kind, text=text, source=url) for kind, text in [
            ("amount", "Desde S/ 500 hasta S/ 9000"), ("term", term), ("rate", rate)]])


class Stability(unittest.TestCase):
    def test_term_exclusion_in_application_and_summary(self):
        item = row("Corto", "TCEA 10%", "Plazo máximo de 180 días")
        result = compare({"results": [item]}, 1700, 12)
        self.assertEqual(item["public_comparison"]["term"], "OUTSIDE_TEXT_RANGE")
        self.assertIsNone(range_evidence(item, 1700))
        self.assertFalse(prepare({"id": "test", "result": result})["entities"][0]["range_matches"])

    def test_compact_rate(self):
        for label in ["TEA 2%", "TCEA 12%"]:
            self.assertEqual(extract_evidence(label, "https://example.org")[0]["text"], label)
        self.assertEqual(extract_evidence("TCEA", "https://example.org"), [])
