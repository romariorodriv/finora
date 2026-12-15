import os
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from fastapi import HTTPException

from .agents.credit.application import prepare
from .agents.credit.comparison import compare, range_evidence
from .agents.credit.evidence import extract_evidence
from .core.brain import Intake, interpret
from .main import _chat_limits, reserve_slot
from .runtime import orchestrator


def row(bank, rate, term="De 6 a 24 meses"):
    url = f"https://{bank.lower()}.example/credito"
    return dict(bank=bank, url=url, public_evidence=[
        dict(kind=kind, text=text, source=url) for kind, text in [
            ("amount", "Desde S/ 500 hasta S/ 9000"), ("term", term), ("rate", rate)]])


async def ask(message, **context):
    return await interpret(Intake(message=message, context=context), orchestrator)


class Stability(unittest.IsolatedAsyncioTestCase):
    async def test_term_first_and_currency(self):
        first = await ask("Quisiera financiar una moto a 18 meses")
        self.assertIsNone(first.amount)
        self.assertEqual((first.term, first.purpose), (18, "vehicle"))
        next_turn = await ask("Mi presupuesto sería 7400 soles", draft=first.model_dump())
        self.assertEqual((next_turn.operation, next_turn.amount, next_turn.term, next_turn.purpose),
                         ("CREATE", 7400, 18, "vehicle"))
        foreign = await ask("Necesito 3500 dólares para mi empresa")
        still_foreign = await ask("A 2 años", draft=foreign.model_dump())
        self.assertEqual((still_foreign.operation, still_foreign.currency, still_foreign.amount, still_foreign.term),
                         ("CLARIFY", "USD", 3500, 24))
        converted = await ask("Mejor en soles", draft=still_foreign.model_dump())
        self.assertIsNone(converted.amount)
        self.assertEqual(converted.purpose, "business")

    async def test_draft_not_assistant_wording(self):
        request = Intake(message="Me servirían 16 meses", context=dict(draft=dict(
            currency="PEN", amount=2500, purpose="vehicle")),
            history=[dict(message="Otros temas", reply="¿En cuántos meses te gustaría devolver los S/ 9000?")])
        plan = await interpret(request, orchestrator)
        self.assertEqual((plan.operation, plan.amount, plan.term), ("CREATE", 2500, 16))

    async def test_grounded_read_only(self):
        rows = [row("Alfa", "TCEA 21%"), row("Beta", "TCEA 12%"), row("Gama", "TEA 1%"),
                row("Delta", "Ejemplo referencial TCEA 2%"), row("Epsilon", "TCEA 4%", "Hasta 180 días")]
        rows[1]["public_evidence"] += extract_evidence("Independientes con recibos por honorarios", rows[1]["url"])
        facts = dict(status="COMPLETED", amount=2400, term=12, currency="PEN", results=rows)
        with patch("agent_service.core.llm.ask") as provider:
            for question, expected in [
                ("¿Qué alternativa es más barata?", "Beta 12%"),
                ("¿Quién pide documentos a independientes?", "recibos por honorarios"),
                ("¿Puedo ver las fuentes?", "https://alfa.example/credito"),
                ("¿Qué falta verificar?", "cargos"),
                ("¿Cuánto pagaría?", "Estimaciones")]:
                plan = await ask(question, **facts)
                self.assertEqual(plan.operation, "EVIDENCE", question)
                self.assertIn(expected, plan.reply)
                self.assertLessEqual(len(plan.reply), 2400)
            total = (await ask("¿Cuánto terminaría pagando?", **facts)).reply
            self.assertNotIn("Gama", total)
            self.assertNotIn("Delta", total)
            self.assertNotIn("Epsilon", total)
            self.assertIn("Beta", total)
            provider.assert_not_called()

    async def test_missing_and_wrong_source(self):
        item = row("Uno", "TCEA 4%")
        item["public_evidence"][-1]["source"] = "https://foreign.example/p"
        plan = await ask("¿Cuánto pagaría?", status="COMPLETED", amount=600, term=12, results=[item])
        self.assertIn("Falta una TCEA", plan.reply)
        self.assertNotIn("4%", plan.reply)

    def test_term_exclusion_in_application_and_summary(self):
        item = row("Corto", "TCEA 10%", "Plazo máximo de 180 días")
        result = compare({"results": [item]}, 1700, 12)
        self.assertEqual(item["public_comparison"]["term"], "OUTSIDE_TEXT_RANGE")
        self.assertIsNone(range_evidence(item, 1700))
        self.assertFalse(prepare({"id": "test", "result": result})["entities"][0]["range_matches"])

    @patch.dict(os.environ, {"SARELA_BRAIN_RPM": "2", "SARELA_CREDIT_CHAT_RPM": "1"})
    def test_limits_separate_per_owner_and_channel(self):
        with patch.dict(_chat_limits, {}, clear=True):
            reserve_slot("one")
            reserve_slot("one")
            with self.assertRaises(HTTPException) as caught:
                reserve_slot("one")
            self.assertEqual(caught.exception.status_code, 429)
            self.assertGreater(int(caught.exception.headers["Retry-After"]), 0)
            reserve_slot("one", "credit")
            reserve_slot("two")

    @patch("agent_service.core.llm.configured", return_value=True)
    async def test_provider_failure_classes(self, _):
        for error, status in [(TimeoutError(), 504), (HTTPError("", 429, "", {}, None), 429),
                              (HTTPError("", 500, "", {}, None), 502)]:
            with patch("agent_service.core.llm.ask", side_effect=error):
                with self.assertRaises(HTTPException) as caught:
                    await ask("¿Cómo empiezo a ahorrar?")
                self.assertEqual(caught.exception.status_code, status)

    async def test_compact_rate_and_example(self):
        for label in ["TEA 2%", "TCEA 12%"]:
            self.assertEqual(extract_evidence(label, "https://example.org")[0]["text"], label)
        self.assertEqual(extract_evidence("TCEA", "https://example.org"), [])
        example = await interpret(Intake(message="Ilustra lo anterior", history=[
            dict(message="¿Qué es la inflación?", reply="Una explicación distinta")]), orchestrator)
        self.assertIn("105", example.reply)

    @patch.dict(os.environ, {"EVAL_INPUT_USD_M": "0.40", "EVAL_OUTPUT_USD_M": "1.60",
                             "EVAL_MAX_TOKENS": "4000", "EVAL_MAX_CALLS": "1", "EVAL_MAX_USD": "0.01"})
    async def test_evaluation_budget_blocks_before_transport(self):
        from .evaluate_brain import Budget
        with patch("agent_service.core.llm.ask", return_value={"_usage": {
                "input_tokens": 12, "output_tokens": 3, "total_tokens": 15}}) as transport:
            budget = Budget()
            await budget.ask([], max_tokens=10)
            self.assertEqual(budget.tokens, 15)
            with self.assertRaises(RuntimeError):
                await budget.ask([], max_tokens=10)
            with self.assertRaises(RuntimeError):
                await Budget().ask([], max_tokens=4000)
            with patch.dict(os.environ, {"EVAL_MAX_USD": "0.000001"}):
                with self.assertRaises(RuntimeError):
                    await Budget().ask([], max_tokens=10)
            transport.assert_awaited_once()

    @patch("agent_service.core.llm.configured", return_value=True)
    async def test_invalid_model_output_does_not_become_a_turn(self, _):
        from .main import brain
        with patch.dict(os.environ, {"SARELA_AGENT_INTERNAL_KEY": "local-test"}), patch(
                "agent_service.core.llm.ask", return_value={"content": "invalid"}):
            with self.assertRaises(HTTPException) as caught:
                await brain(Intake(message="¿Cómo armo un presupuesto?"), "local-test", "qa-invalid")
            self.assertEqual(caught.exception.status_code, 502)
