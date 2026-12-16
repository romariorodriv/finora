"""Offline integration: changing HTML and distinct institutions, no live applicants."""
import unittest
from datetime import datetime, timezone
from unittest.mock import Mock

from .agents.credit.autonomous_browser import describe, discover_forms
from .agents.credit.directory import ENTITIES
from .agents.credit.web_consultation import WebPolicy, reviewed_channel, form_payload, PreflightBlocked
from .agents.credit.reviewed_flow import consent_scope, eligible
from .api.applications import ApplicationAttempts, validate_profile
from .api.jobs import JobError
from .core.guardrails import allowed_link, public_request_allowed, redirect_target


PRODUCT = ENTITIES["cajaarequipa.pe"][1]
PAGE = "https://productos.cajaarequipa.pe/precalifica"
ENDPOINT = "https://productos.cajaarequipa.pe/consulta"
FIELDS = {"document_type", "dni", "phone", "email"}
PROFILE = {"document_type": "DNI", "dni": "12345678", "phone": "900000000", "email": "fixture@example.invalid"}
HTML = """<h1>Crédito preaprobado</h1><form action="/consulta" method="POST">
  <label>Tipo de documento<select name="docKind" required><option value="">Elegir</option>
  <option value="1">DNI</option><option value="9">CE</option></select></label>
  <label for="d">Número de documento</label><input id="d" name="docNumber" required maxlength="8">
  <label>Celular<input name="mobile" type="tel" required></label>
  <label>Correo<input type="email" name="contact" required></label><button>Consultar</button>
</form>"""
OBS = describe([{"source": PAGE, "explicit": True, "heading": "Crédito preaprobado",
                 "buttons": ["Consultar"], "has_restricted_action": True, "action_attributed": True,
                 "fields": [{"label": label, "type": kind, "required": True} for label, kind in
                            [("Tipo de documento", "select-one"), ("Número de documento", "text"),
                             ("Celular", "tel"), ("Correo", "email")]]}], PRODUCT)[0]


def policy():
    return WebPolicy("Caja Arequipa", PRODUCT, "https://www.cajaarequipa.pe/privacidad", PAGE, ENDPOINT,
                     "synthetic-v1", frozenset(FIELDS), {"WAITING_EMAIL": "Te responderemos por correo electrónico"})


def job():
    return {"id": "00000000-0000-0000-0000-000000000001", "state": "COMPLETED",
            "objective": {"amount": 1000, "term_months": 12, "purpose": "personal"},
            "result": {"requested_amount": 1000, "requested_term_months": 12,
                       "results": [{"url": PRODUCT, "status": "OK",
                                    "observed_at": datetime.now(timezone.utc).isoformat(),
                                    "public_screening": {"status": "PENDING", "product_source": PRODUCT},
                                    "observed_forms": [OBS], "navigation": {"pages_inspected": 2}}]}}


class ConsultationTests(unittest.IsolatedAsyncioTestCase):
    async def test_public_subdomain_link_does_not_grant_cross_origin_transport(self):
        self.assertTrue(allowed_link(PAGE, PRODUCT))
        self.assertFalse(public_request_allowed(PAGE, PRODUCT, "GET"))
        self.assertFalse(allowed_link("https://cajaarequipa.pe.evil.example/precalifica", PRODUCT))
        self.assertFalse(allowed_link("https://productos.cajaarequipa.pe/login", PRODUCT))
        self.assertEqual(redirect_target(PRODUCT, PAGE, PRODUCT), PAGE)
        self.assertEqual(set(OBS["required_fields"]), FIELDS)
        self.assertEqual(OBS["verification_status"], "PUBLIC_PURPOSE_VERIFIED")
        self.assertFalse(OBS["execution_authorized"])
        plan = await discover_forms(job(), Mock())
        row, = plan["entities"]
        self.assertEqual(row["provider"], "Caja Arequipa")
        self.assertEqual(row["consultation_sources"], [PAGE])
        self.assertEqual({x["field"] for x in row["requirements"]}, FIELDS)
        self.assertEqual(row["execution_status"], "FORM_DISCOVERED")
        self.assertEqual(plan["ready_count"], 0)

    async def test_reviewed_policy_binds_scope_to_dynamic_fields_and_endpoint(self):
        svc = ApplicationAttempts(Mock(), registry={}, web_policies=[policy()])
        source = job()
        reg = svc.registry_for(source)
        scope, _ = consent_scope(source, "Caja Arequipa", reg)
        self.assertEqual(set(scope["fields"]), FIELDS)
        self.assertEqual(scope["web_endpoint"], ENDPOINT)
        self.assertEqual(scope["action"], "CONSULT")
        source["result"]["results"][0]["public_screening"]["status"] = "INCOMPATIBLE_OBJECTIVE"
        self.assertFalse(eligible(source, reg))
        source["result"]["results"][0]["observed_forms"] = []
        self.assertFalse(svc.registry_for(source))

    async def test_generic_execution_and_changed_names_without_site_selectors(self):
        get = Mock(return_value=HTML.replace("docNumber", "identification_v2"))
        post = Mock(return_value="<p>Te responderemos por correo electrónico</p>")
        channel = reviewed_channel(policy(), FIELDS, get=get, post=post)
        receipt = await channel.connector.execute(PROFILE, {}, "fixture-attempt")
        self.assertEqual(receipt.status, "WAITING_EMAIL")
        self.assertEqual(post.call_count, 1)
        self.assertEqual(post.call_args.args[1], {"docKind":"1", "identification_v2":"12345678",
                                                  "mobile":"900000000", "contact":"fixture@example.invalid"})

    async def test_changed_fields_destination_contract_and_challenge_never_send(self):
        for html in (
            HTML.replace("/consulta", "https://other.example/consulta"),
            HTML.replace("Consultar", "Contratar préstamo"),
            HTML.replace("<button>", '<input name="extra" required><button>'),
            HTML.replace("<button>", '<input type="hidden" name="token" value="abc"><button>'),
            HTML.replace("<button>", '<input name="password" type="password"><button>'),
            HTML.replace("<button>", '<button formaction="/other">'),
            HTML + "<p>Ingresa el código de verificación</p>",
            HTML + HTML,
        ):
            with self.subTest(html=html):
                post = Mock()
                channel = reviewed_channel(policy(), FIELDS, get=Mock(return_value=html), post=post)
                with self.assertRaises(PreflightBlocked):
                    await channel.connector.execute(PROFILE, {}, "fixture")
                post.assert_not_called()

    async def test_unknown_response_never_retries_nor_claims_approval(self):
        post = Mock(return_value="<p>Gracias</p>")
        channel = reviewed_channel(policy(), FIELDS, get=Mock(return_value=HTML), post=post)
        with self.assertRaises(ValueError):
            await channel.connector.execute(PROFILE, {}, "fixture")
        post.assert_called_once()

    def test_data_minimization_and_document_type(self):
        validate_profile(PROFILE, FIELDS)
        with self.assertRaises(JobError):
            validate_profile({**PROFILE, "document_type": "CE"}, FIELDS)
        with self.assertRaises(PreflightBlocked):
            form_payload(HTML, policy(), {**PROFILE, "income": "100"})
