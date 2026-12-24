"""Offline tests of the field checklist; no real user data."""
import unittest

from ..requirements import build_requirements


def plan(kinds, *, available=(), action="PREQUALIFICATION_FOUND", overrides=None):
    classifications = [{"id": i, "kind": kind} for i, kind in enumerate(kinds, 1)]
    fields = [{"id": item["id"], "label": "", "type": "text", "html_required": False,
               "disabled": False, **(overrides or {}).get(item["id"], {})}
              for item in classifications]
    return build_requirements(fields, classifications, action, available)


class RequirementsTests(unittest.TestCase):
    def test_available_and_missing_without_values(self):
        result = plan(["email", "document_type", "document_number", "phone"],
                      available=["email"], overrides={2: {"options": ["DNI", "CE"], "type": "select-one"}})
        self.assertEqual([f["kind"] for f in result["missing_data"]],
                         ["document_type", "document_number", "phone"])
        self.assertEqual(result["missing_data"][0]["label"], "Tipo de documento")
        self.assertEqual(result["missing_data"][0]["options"], ["DNI", "CE"])
        self.assertEqual(result["available_data"], [
            {"field_id": 1, "kind": "email", "label": "Correo electrónico",
             "requiredness": "UNCONFIRMED", "source": "SIMULATED_PROFILE"}
        ])
        self.assertFalse(result["execution_enabled"])

    def test_requiredness_never_inferred_from_absence(self):
        result = plan(["email", "phone"], overrides={1: {"html_required": True}})
        self.assertEqual([f["requiredness"] for f in result["missing_data"]],
                         ["HTML_REQUIRED", "UNCONFIRMED"])

    def test_consent_and_marketing_not_profile_fields(self):
        result = plan(["consent", "marketing", "marketing"],
                      overrides={1: {"type": "checkbox"}, 2: {"type": "checkbox"},
                                 3: {"type": "checkbox", "html_required": True}})
        self.assertEqual(result["missing_data"], [])
        self.assertEqual(result["consents_to_review"][0]["field_id"], 1)
        self.assertEqual(result["ignored_marketing"][0]["field_id"], 2)
        self.assertEqual(result["manual_review"][0]["field_id"], 3)
        with self.assertRaises(ValueError):
            plan(["consent"], available=["consent"])

    def test_unknown_sensitive_disabled_and_file_never_requested(self):
        result = plan(["other", "authentication", "phone", "document_number", "email"],
                      available=["email", "phone"], overrides={
                          3: {"disabled": True}, 4: {"type": "file"}, 5: {"type": "password"},
                      })
        self.assertEqual(result["missing_data"], [])
        self.assertEqual(result["available_data"], [])
        self.assertEqual(len(result["manual_review"]), 5)

    def test_simulator_does_not_request_profile_even_if_available(self):
        result = plan(["amount", "term", "email", "income"], available=["email"],
                      action="SIMULATOR_FOUND")
        self.assertEqual(result["missing_data"], [])
        self.assertEqual([f["kind"] for f in result["manual_review"]], ["email", "income"])
        self.assertEqual([f["source"] for f in result["available_data"]], ["OBJECTIVE", "OBJECTIVE"])

    def test_no_real_profile_value_as_flag(self):
        with self.assertRaises(ValueError):
            plan(["email"], available=["not-a-field@example.test"])
