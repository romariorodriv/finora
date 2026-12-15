"""Opt-in evaluation of the existing Brain. Only synthetic prompts, no database or queue."""
import argparse
import asyncio
from decimal import Decimal
import json
import os
import re
import time
from unittest.mock import patch

from .core import llm
from .core.brain import Intake, Suggestion, interpret
from pydantic import ValidationError
from .runtime import orchestrator


class Budget:
    def __init__(self, diagnostic=False):
        self.diagnostic = diagnostic
        self.calls = self.tokens = 0
        self.usd = Decimal(0)
        self.limit = int(os.getenv("EVAL_MAX_CALLS", "3"))
        self.token_limit = int(os.getenv("EVAL_MAX_TOKENS", "18000"))
        self.cost_limit = Decimal(os.getenv("EVAL_MAX_USD", "0.03"))
        self.input = Decimal(os.environ["EVAL_INPUT_USD_M"])
        self.output = Decimal(os.environ["EVAL_OUTPUT_USD_M"])
        if not all(v.is_finite() and v > 0 for v in (self.input, self.output, self.cost_limit)):
            raise ValueError("Invalid budget")
        self.transport = llm.ask
        self.report = None

    async def ask(self, messages, **options):
        # UTF-8 byte upper estimate with a framing allowance for these plain text messages.
        prompt = len(json.dumps(messages, ensure_ascii=False).encode()) + 512
        completion = options["max_tokens"]
        upper = prompt + completion
        maximum = (prompt * self.input + completion * self.output) / 1_000_000
        if (self.calls >= self.limit or self.tokens + upper > self.token_limit
                or self.usd + maximum > self.cost_limit):
            raise RuntimeError("Budget exhausted")
        self.calls += 1
        self.tokens += upper
        self.usd += maximum
        response = await self.transport(messages, **options)
        if self.diagnostic:
            content = response.get("content")
            details = {"provider_content": content, "finish_reason": response.get("_finish_reason"),
                       "refused": bool(response.get("refusal"))}
            try:
                details["parsed"] = Suggestion.model_validate_json(content).model_dump()
            except ValidationError as exc:
                details["validation_errors"] = exc.errors(include_input=False, include_context=False, include_url=False)
            except (TypeError, ValueError) as exc:
                details["validation_error_type"] = type(exc).__name__
            print(json.dumps(details, ensure_ascii=False))
        usage = response.get("_usage", {})
        self.report = {k: usage.get(k) for k in ("input_tokens", "output_tokens", "total_tokens")}
        if all(type(n) is int for n in self.report.values()):
            actual = (usage["input_tokens"] * self.input + usage["output_tokens"] * self.output) / 1_000_000
            self.tokens += usage["total_tokens"] - upper
            self.usd += actual - maximum
            if actual > maximum or usage["total_tokens"] > upper:
                raise RuntimeError("Reservation exceeded")
        return response


async def run(real, diagnostic=False):
    if real and not llm.configured():
        raise RuntimeError("Missing key")
    budget = Budget(diagnostic) if real else None
    history = []
    failures = 0
    source = "https://demo.example/producto"
    evidence = [dict(kind=k, text=v, source=source) for k, v in [
        ("amount", "Desde S/ 100 hasta S/ 8000"), ("term", "De 6 a 24 meses"),
        ("rate", "TCEA 14%"), ("requirement", "Independientes con recibos por honorarios")]]
    facts = dict(status="COMPLETED", amount=3800, term=12, currency="PEN", purpose="personal",
                 results=[dict(bank="Demo", url=source, public_evidence=evidence)])
    cases = [
        ("concept", "¿Cómo puedo ahorrar si cobro por proyectos y no todos los meses?", "ahorr|reserva|fondo", None),
        ("context", "¿Y si en febrero no me pagan nada, cómo cubriría mis gastos?", "reserva|colchón|fondo|ahorro|gastos", None),
        ("reformulate", "¿Podrías expresarlo como un consejo de una oración?", "reserva|ahorr|fondo|ingreso|gasto", None),
        ("source", "¿De dónde salió la información?", "demo[.]example/producto", facts),
        ("profile", "¿Quién tiene requisitos para independientes?", "honorarios", facts),
        ("estimate", "¿Cuánto terminaría pagando?", "14%", facts)]
    print(json.dumps({"mode": "real" if real else "offline-fixture",
                      "model": os.getenv("SARELA_AGENT_MODEL", "gpt-4.1-mini") if real else None}))
    with patch.object(llm, "ask", budget.ask if real else None), patch.object(llm, "configured", return_value=real):
        for name, question, expected, context in cases:
            if not real and not context:
                print(json.dumps({"case": name, "status": "blocked-no-provider"}))
                continue
            start = time.monotonic()
            if budget:
                budget.report = None
            calls = budget.calls if budget else 0
            plan = await interpret(Intake(message=question, history=history, context=context), orchestrator)
            reply = plan.reply or ""
            used = (budget.calls if budget else 0) - calls
            ok = (plan.operation == ("EVIDENCE" if context else "GENERAL") and used == int(not context)
                  and bool(re.search(expected, reply, re.I)))
            failures += int(not ok)
            if diagnostic:
                print(json.dumps({"diagnostic_case": name, "question": question,
                    "operation": plan.operation, "reply": reply, "provider_error": plan.provider_error,
                    "expected_pattern": expected, "pattern_match": bool(re.search(expected, reply, re.I))},
                    ensure_ascii=False))
            if not plan.provider_error:
                history.append({"message": question, "reply": reply})
            print(json.dumps({"case": name, "passed": ok, "calls": used,
                              "latency_ms": round(1000 * (time.monotonic() - start)),
                              "usage": budget.report if budget else None,
                              "reserved_or_used_usd": str(budget.usd) if budget else "0",
                              "reserved_or_used_tokens": budget.tokens if budget else 0}))
    return int(failures > 0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--real", action="store_true")
    parser.add_argument("--diagnostic", action="store_true", help="Show responses for synthetic evaluation only")
    args = parser.parse_args()
    try:
        raise SystemExit(asyncio.run(run(args.real, args.diagnostic)))
    except Exception as error:
        print(json.dumps({"status": "stopped", "type": type(error).__name__,
                          "http": getattr(error, "status_code", None)}))
        raise SystemExit(2) from None
