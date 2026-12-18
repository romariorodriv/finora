import unittest
from .agents.credit.eligibility import annotate
from .agents.credit.sources import observed_product
PRODUCT = "https://www.nueva-financiera.pe/credito-personal"
SECOND_PRODUCT = "https://www.otro-prestamista.pe/prestamo-personal"

class ScreeningTests(unittest.TestCase):
    def row(self, url, term="De 6 a 24 meses", amount="Desde S/ 500 hasta S/ 3000"):
        return {"url": url, "status": "CHANNEL_REVIEW_REQUIRED",
                "navigation": {"pages_inspected": 1},
                "observed_products": [url],
                "public_evidence": [{"kind": "amount", "source": url, "text": amount},
                                    {"kind": "term", "source": url, "text": term}],
                "observed_forms": [{"kind": "CREDIT_APPLICATION", "source": url,
                                    "required_fields": ["employment", "income", "dni"]}]}

    def test_no_personal_approval_and_public_forms_reused(self):
        url = PRODUCT
        row = self.row(url)
        result = annotate({"results": [row]}, 1000, 12)
        self.assertEqual(row["public_screening"]["status"], "COMPATIBLE_OBJECTIVE")
        self.assertEqual(row["public_screening"]["required_fields"], ["employment", "income"])
        self.assertEqual(row["public_screening"]["form_status"], "OBSERVED")
        self.assertEqual(row["offer_status"], "NOT_EVALUATED")
        self.assertEqual(result["offers_verified"], 0)

    def test_unknown_and_aggregated_sources_are_references(self):
        row = self.row("https://unknown.example/blog/credito")
        annotate({"results": [row]}, 1000, 12)
        self.assertEqual(row["public_screening"]["status"], "REFERENCE")
        row = self.row("https://new-lender.pe/credito")
        row["observed_products"] = []
        row["observed_forms"] = []
        annotate({"results": [row]}, 1000, 12)
        self.assertEqual(row["public_screening"]["status"], "REFERENCE")

    def test_missing_term_and_wrong_product_are_pending(self):
        url = PRODUCT
        row = self.row(url)
        annotate({"results": [row]}, 1000, None)
        self.assertEqual(row["public_screening"]["status"], "PENDING")
        row = self.row("https://www.nueva-financiera.pe/another-product")
        row["observed_products"] = []
        annotate({"results": [row]}, 1000, 12)
        self.assertEqual(row["public_screening"]["status"], "PENDING")

    def test_outside_term_and_mixed_bank_evidence(self):
        url = PRODUCT
        row = self.row(url, "Plazo de 7 a 180 días")
        annotate({"results": [row]}, 1000, 12)
        self.assertEqual(row["public_screening"]["status"], "INCOMPATIBLE_OBJECTIVE")
        row = self.row(url, amount="Distintos bancos Desde S/ 500 hasta S/ 3000")
        annotate({"results": [row]}, 1000, 12)
        self.assertEqual(row["public_screening"]["status"], "PENDING")

    def test_promotions_and_informational_sites(self):
        from .agents.credit.market import plan_candidates
        from .agents.credit.evidence import extract_evidence
        from .agents.credit.comparison import compare
        url = SECOND_PRODUCT
        leads = [{"url": "https://www.gob.pe/credito", "title": "Crédito personal"},
                 {"url": url, "title": "Préstamo personal"}]
        candidates, rejected = plan_candidates(leads, {"purpose": "personal", "amount": 7500, "term_months": 18})
        self.assertEqual(len(candidates), 1)
        self.assertEqual(rejected["PUBLIC_INFORMATION"], 1)
        self.assertFalse(extract_evidence("Sorteo de S/ 5,000 durante la campaña", url))
        row = {"status": "CHANNEL_REVIEW_REQUIRED", "public_evidence": [
            {"kind": "amount", "source": url, "text": "Monto de S/100 a S/5,000"}]}
        compare({"results": [row]}, 7500, 18)
        self.assertEqual(row["public_comparison"]["amount"], "OUTSIDE_TEXT_RANGE")

    def test_product_evidence_excludes_unrelated_pages_and_marketing(self):
        url = SECOND_PRODUCT
        row = self.row(url)
        row["public_evidence"].extend([
            {"kind": "amount", "source": url, "text": "Sorteo desde S/ 500 hasta S/ 3000"},
            {"kind": "amount", "source": "https://www.scotiabank.com.pe/hipotecario", "text": "Desde S/ 350000 hasta S/ 500000"}])
        annotate({"results": [row]}, 1000, 12)
        self.assertEqual(len(row["public_screening"]["product_evidence"]), 2)

    def test_public_day_range_and_calendar_boundary(self):
        from .agents.credit.comparison import compare
        url = PRODUCT
        row = self.row(url, "Plazo de 7 a 180 días", "Monto de S/100 a S/5,000")
        annotate({"results": [row]}, 2000, 4)
        self.assertEqual(row["public_screening"]["status"], "COMPATIBLE_OBJECTIVE")
        self.assertEqual(row["offer_status"], "NOT_EVALUATED")
        row = self.row(url, "Plazo de 7 a 120 días")
        compare({"results": [row]}, 1000, 4)
        self.assertEqual(row["public_comparison"]["term"], "UNKNOWN")
        row = self.row(url, "Plazo de 2 a 3 años")
        compare({"results": [row]}, 1000, 24)
        self.assertEqual(row["public_comparison"]["term"], "WITHIN_TEXT_RANGE")

    def test_promotion_checkbox_does_not_turn_calculator_into_application(self):
        from .agents.credit.classification import form_kind
        self.assertEqual(form_kind({
            "heading": "Préstamo en línea",
            "buttons": ["Solicitar préstamo"],
            "fields": [{"type": "range", "label": ""},
                       {"type": "checkbox", "label": "Tasa promocional"}],
        }), "CREDIT_SIMULATOR")

    def test_dynamic_product_context_and_unverified_identity(self):
        url = "https://prestamista-nuevo.pe/credito-personal"
        doc = {"source": url, "title": "Crédito personal", "heading": "Préstamo personal",
               "text": "Solicita tu crédito. Desde S/ 500 hasta S/ 3000. De 6 a 24 meses."}
        self.assertTrue(observed_product(doc, []))
        for title in ("Comparador de créditos", "Ranking de préstamos"):
            self.assertFalse(observed_product({**doc, "title": title}, []))
        row = self.row(url)
        result = annotate({"results": [row]}, 1000, 12)
        self.assertEqual(row["public_screening"]["status"], "COMPATIBLE_OBJECTIVE")
        self.assertEqual(row["public_screening"]["identity_status"], "UNVERIFIED")
        self.assertEqual(result["offers_verified"], 0)
