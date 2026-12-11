import os
import unittest
from unittest.mock import AsyncMock, patch

from .agents.credit.autonomous_browser import describe
from .agents.credit.discovery import _discover
from .agents.credit.market import plan_candidates
from .core.engine import run_loop
from .core.guardrails import public_citation, redirect_target
from .core.tools import ToolRegistry


class CoverageTests(unittest.IsolatedAsyncioTestCase):
    def test_two_products_per_unknown_domain_and_optional_host(self):
        leads = [
            {"url": "https://new.example/credit/a?utm_source=browser#terms"},
            {"url": "https://new.example/credit/b", "host": "wrong.example"},
            {"url": "https://new.example/credit/a"},
            {"url": "https://reference.example/blog/credito"},
            {"url": "https://new.example/credit/c?session=private"},
        ]
        candidates, rejected = plan_candidates(leads, {})
        self.assertEqual(candidates, [("new.example", "https://new.example/credit/a"),
                                      ("new.example", "https://new.example/credit/b")])
        self.assertEqual(rejected, {"EDITORIAL": 1, "UNSUPPORTED_QUERY": 1})

    def test_redirect_policy(self):
        origin = "https://new.example/"
        self.assertEqual(redirect_target(origin, "https://www.new.example/credit", origin),
                         "https://www.new.example/credit")
        for bad in ("https://127.0.0.1/", "https://private.example/", "/auth", "/credit?token=x"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                redirect_target(origin, bad, origin)
        with self.assertRaises(ValueError):
            public_citation("https://name@new.example/a?utm_source=x")

    def test_contextual_forms_keep_observed_fields_and_no_collection_permission(self):
        origin = "https://provider.example/credit"
        shapes = [
            ("Buscar", "search", "Buscar", "SEARCH"),
            ("Suscríbete al boletín", "email", "Suscribirme", "NEWSLETTER"),
            ("Simula tu préstamo", "range", "Calcular", "CREDIT_SIMULATOR"),
            ("Precalifica tu crédito", "email", "Precalificar", "CREDIT_PREQUALIFICATION"),
            ("Solicitar préstamo", "tel", "Solicitar", "CREDIT_APPLICATION"),
            ("Contacto", "email", "Enviar mensaje", "CONTACT"),
            ("Cookies", "checkbox", "Guardar preferencias", "COOKIE_PREFERENCES"),
            ("Inicia sesión", "password", "Entrar", "LOGIN"),
            ("Ingresa el código OTP", "text", "Continuar", "IDENTITY_VERIFICATION"),
            ("Información", "email", "Aplicar", "UNKNOWN"),
        ]
        for heading, field_type, button, expected in shapes:
            with self.subTest(kind=expected):
                result, = describe([{"source": origin, "has_restricted_action": False, "heading": heading,
                    "context": heading if expected in {"NEWSLETTER", "COOKIE_PREFERENCES", "IDENTITY_VERIFICATION"} else "",
                    "buttons": [button],
                    "fields": [{"type": field_type, "label": "Correo" if field_type == "email" else "Campo",
                                "required": True}]}], origin)
                self.assertEqual(result["kind"], expected)
                self.assertEqual(result["authorized_fields"], [])
                self.assertTrue(result["evidence"]["fields"][0]["required"])

    async def test_model_failure_configuration_and_completion_are_distinct(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": ""}):
            absent = await run_loop("inspect", {}, ToolRegistry())
        self.assertEqual(absent.status, "MODEL_NOT_CONFIGURED")
        self.assertEqual(absent.telemetry["calls"], 0)

        async def fail(*args, **kwargs):
            raise OSError("provider test")

        failed = await run_loop("inspect", {}, ToolRegistry(), ask=fail)
        self.assertEqual(failed.status, "MODEL_API_ERROR")
        self.assertEqual(failed.telemetry["calls"], 1)
        self.assertEqual(failed.telemetry["responses"], 0)

        async def finish(*args, **kwargs):
            return {"content": "enough public evidence", "_usage": {"total_tokens": 14}}

        finished = await run_loop("inspect", {}, ToolRegistry(), ask=finish)
        self.assertEqual(finished.status, "FINISHED")
        self.assertEqual(finished.telemetry["tokens"], 14)

    async def test_directory_reason_and_partial_evidence_are_published(self):
        rejected = [{"url": f"https://provider{i}.example/credit?signature=x", "host": f"provider{i}.example"}
                    for i in range(7)]
        market = AsyncMock(side_effect=[
            {"leads": rejected, "search_requests": 1, "stop_reason": "FINISHED", "search_errors": {}},
            {"leads": [], "search_requests": 1, "stop_reason": "SATURATION"},
        ])

        async def scan(url, objective):
            has_evidence = "viabcp.com" in url
            return {"url": url, "bank": "fixture", "status": "CHANNEL_REVIEW_REQUIRED" if has_evidence else "ERROR",
                    "observed_forms": [], "public_evidence": [
                        {"kind": "amount", "text": "Desde S/ 500 hasta S/ 3,000", "source": url}
                    ] if has_evidence else [], "navigation": {"pages_inspected": int(has_evidence),
                    "domains_visited": int(has_evidence), "errors": [] if has_evidence else ["HTTP_FORBIDDEN"],
                    "stop_reason": "FINISHED" if has_evidence else "HTTP_FORBIDDEN"}}

        with patch("agent_service.agents.credit.discovery.research_market", market), \
             patch("agent_service.agents.credit.discovery.inspect", scan), \
             patch("agent_service.agents.credit.discovery.catalog.load", return_value=[]), \
             patch("agent_service.agents.credit.discovery.catalog.save"), \
             patch("agent_service.agents.credit.discovery.summarize", AsyncMock(return_value=[])):
            progress = []
            def report(name, status):
                pass
            report.publish = lambda result: progress.append(result["browser_metrics"]["pages_inspected"])
            result = await _discover(report, {"amount": 1000})
        self.assertEqual(result["research_plan"]["fallback_reason"], "NO_ELIGIBLE_REFERENCES")
        self.assertEqual(result["research_plan"]["candidate_rejections"], {"UNSUPPORTED_QUERY": 7})
        self.assertTrue(all(not row["url"] for row in result["market_leads"]))
        self.assertIn(1, progress)
        self.assertEqual(result["completion"], "PARTIAL")
