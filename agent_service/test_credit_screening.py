import unittest
from .agents.credit.eligibility import annotate
from .agents.credit.directory import ENTITIES

class ScreeningTests(unittest.TestCase):
    def row(self, url, term="De 6 a 24 meses", amount="Desde S/ 500 hasta S/ 3000"):
        return {"url": url, "status": "CHANNEL_REVIEW_REQUIRED",
                "navigation": {"pages_inspected": 1},
                "public_evidence": [{"kind": "amount", "source": url, "text": amount},
                                    {"kind": "term", "source": url, "text": term}],
                "observed_forms": [{"kind": "CREDIT_APPLICATION", "source": url,
                                    "required_fields": ["employment", "income", "dni"]}]}

    def test_no_personal_approval_and_public_forms_reused(self):
        url = ENTITIES["viabcp.com"][1]
        row = self.row(url)
        result = annotate({"results": [row]}, 1000, 12)
        self.assertEqual(row["public_screening"]["status"], "COMPATIBLE_OBJECTIVE")
        self.assertEqual(row["public_screening"]["required_fields"], ["employment", "income"])
        self.assertEqual(row["public_screening"]["form_status"], "OBSERVED")
        self.assertEqual(row["offer_status"], "NOT_EVALUATED")
        self.assertEqual(result["offers_verified"], 0)

    def test_unknown_and_aggregated_sources_are_references(self):
        row = self.row("https://unknown.example/credit")
        annotate({"results": [row]}, 1000, 12)
        self.assertEqual(row["public_screening"]["status"], "REFERENCE")

    def test_missing_term_and_wrong_product_are_pending(self):
        url = ENTITIES["viabcp.com"][1]
        row = self.row(url)
        annotate({"results": [row]}, 1000, None)
        self.assertEqual(row["public_screening"]["status"], "PENDING")
        row = self.row("https://www.viabcp.com/another-product")
        annotate({"results": [row]}, 1000, 12)
        self.assertEqual(row["public_screening"]["status"], "PENDING")

    def test_outside_term_and_mixed_bank_evidence(self):
        url = ENTITIES["viabcp.com"][1]
        row = self.row(url, "Plazo de 7 a 180 días")
        annotate({"results": [row]}, 1000, 12)
        self.assertEqual(row["public_screening"]["status"], "INCOMPATIBLE_OBJECTIVE")
        row = self.row(url, amount="BCP y BBVA Desde S/ 500 hasta S/ 3000")
        annotate({"results": [row]}, 1000, 12)
        self.assertEqual(row["public_screening"]["status"], "PENDING")
