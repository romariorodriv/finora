import json
import unittest
from unittest.mock import AsyncMock, patch

from .agents.credit.discovery import _discover
from .agents.credit.market import research_market
from .core.engine import run_loop
from .core.research import ResearchPlan, UsageBudget, current_budget, provider_usage
from .core.tools import Tool, ToolRegistry
from .test_browser_engine import choice


class ResearchTests(unittest.IsolatedAsyncioTestCase):
    def test_budget_reserves_across_concurrent_stages_and_tracks_unknown_usage(self):
        budget = UsageBudget(tokens=15500, calls=5)
        with patch.dict("os.environ", {"SARELA_SEARCH_TOKEN_RESERVE": "11000", "SARELA_MODEL_TOKEN_RESERVE": "4000"}):
            search = budget.reserve("search")
            model = budget.reserve("model")
            self.assertIsNone(budget.reserve("model"))
            budget.finish(model, kind="model", model="fixture", total_tokens=2000)
            budget.finish(search, kind="search", model="fixture", status="CANCELLED")
        self.assertEqual(budget.snapshot()["unreported_calls"], 1)
        self.assertEqual(budget.snapshot()["reported_tokens"], 2000)
        self.assertEqual(budget.snapshot()["cost"]["status"], "UNAVAILABLE")

    def test_usage_and_cost_use_provider_dimensions(self):
        usage = provider_usage({"usage": {"prompt_tokens": 1000, "completion_tokens": 200,
            "total_tokens": 1200, "prompt_tokens_details": {"cached_tokens": 500},
            "completion_tokens_details": {"reasoning_tokens": 100}}})
        self.assertEqual(usage["reasoning_tokens"], 100)
        rates = {"model": {"fixture": {"input_per_million": 1, "cached_per_million": .5, "output_per_million": 2}}}
        budget = UsageBudget()
        ticket = budget.reserve("model")
        budget.finish(ticket, kind="model", model="fixture", **usage)
        with patch.dict("os.environ", {"SARELA_RESEARCH_RATES_JSON": json.dumps(rates)}):
            self.assertEqual(budget.snapshot()["cost"], {"status": "ESTIMATED", "usd": .00115})

    def test_shared_plan_replans_when_evidence_changes(self):
        plan = ResearchPlan({"goal": "Read public terms"}, frozenset({"discover", "read"}), {"sources": 2},
                            ("READ_ONLY",), ("discover", "read"))
        plan.enter("discover")
        plan.observe(sources=1)
        self.assertEqual(plan.gaps, ["sources"])
        plan.enter("read")
        plan.observe(sources=2)
        self.assertEqual(plan.gaps, [])
        with self.assertRaises(ValueError):
            plan.enter("write")

    async def test_model_probes_are_normalized_and_long_observation_is_not_replayed(self):
        terms = iter([" Monto ", "monto", "MONTO"])
        probe = AsyncMock(return_value={"matches": [{"text": "Desde S/ 100"}]})
        last = "first-observation-" * 120

        async def model(messages, **_kwargs):
            term = next(terms)
            if messages[-1]["role"] == "tool":
                self.assertNotIn(last, json.dumps(messages))
                self.assertLessEqual(len(messages), 4)
            return choice("find_on_page", {"term": term}, len(term))

        registry = ToolRegistry([Tool("find_on_page", "Find", {"type": "object"},
                                      probe, lambda args: set(args) == {"term"})])
        outcome = await run_loop("Inspect", {"objective": {}, "page": last}, registry, ask=model,
                                 working_state=lambda observation=False: {} if observation else "page_1")
        self.assertEqual(outcome.status, "NO_PROGRESS")
        self.assertEqual(outcome.telemetry["duplicates"], 2)
        probe.assert_awaited_once()

    async def test_search_refinement_uses_new_sources_and_records_per_query(self):
        lookup = AsyncMock(side_effect=[
            [{"url": "https://lender.example/credito?utm_source=x", "title": "Crédito personal"}],
            [{"url": "https://lender.example/credito", "title": "Crédito personal"}],
            [{"url": "https://other.example/prestamos", "title": "Préstamos personales"},
             {"url": "https://other.example/blog/credito", "title": "Crédito personal"}],
        ])
        initial = await research_market({}, lookup=lookup, max_requests=3, yield_candidates=True)
        refined = await research_market({}, lookup=lookup, max_requests=3, yield_candidates=True, refinement=True,
                                        prior_leads=initial["leads"], prior_queries=[initial["queries"][0]["id"]])
        self.assertEqual(initial["search_requests"], 1)
        earlier, later = refined["queries"]
        self.assertFalse(earlier["adds_information"])
        self.assertEqual(earlier["duplicate_references"], 1)
        self.assertEqual(later["new_candidates"], 1)
        self.assertEqual(later["rejected_candidates"], {"EDITORIAL": 1})
        self.assertIsNone(later["tokens"])

    async def test_navigation_starts_before_refinement_and_stops_on_evidence(self):
        events = []
        leads = [{"url": f"https://lender{i}.example/prestamos"} for i in range(4)]

        async def market(_objective, *, refinement=False, **_kwargs):
            events.append("refine" if refinement else "search")
            return {"leads": leads[1:] if refinement else leads[:1], "search_requests": 1,
                    "stop_reason": "READY_TO_NAVIGATE"}

        async def scan(url, _objective, *, previous_urls=()):
            events.append(url)
            return {"url": url, "status": "CHANNEL_REVIEW_REQUIRED", "observed_forms": [
                {"kind": "CREDIT_EVALUATION", "source": url, "fields": [], "required_fields": []}],
                "public_evidence": [{"kind": "amount", "text": "Desde S/ 500 hasta S/ 2000", "source": url}],
                "navigation": {"pages_inspected": 1, "domains_visited": 1, "errors": [], "stop_reason": "FINISHED"}}

        with patch("agent_service.agents.credit.discovery.research_market", market), \
             patch("agent_service.agents.credit.discovery.inspect", scan), \
             patch("agent_service.agents.credit.discovery.catalog.load", return_value=[]), \
             patch("agent_service.agents.credit.discovery.catalog.save"):
            result = await _discover(None, {"amount": 1000})
        self.assertEqual(events[:3], ["search", leads[0]["url"], "refine"])
        self.assertEqual(len(events), 5)
        self.assertEqual(result["browser_metrics"]["stop_reason"], "EVIDENCE_SUFFICIENT")
        self.assertEqual(result["research_plan"]["gaps"], [])
        self.assertIsNone(current_budget.get())


    async def test_failed_nested_url_not_revisited_as_seed(self):
        first = "https://example.org/prestamo"
        nested = "https://example.org/prestamo/condiciones"
        other = "https://example.net/prestamo"
        third = "https://example.org/prestamo/requisitos"
        leads = [{"url": u} for u in (first, nested, other, third)]
        market = AsyncMock(return_value={"leads":leads,"search_requests":1,"stop_reason":"FINISHED",
                                         "refinement_stop_reason":"SATURATION"})
        calls = []
        async def scan(url, _objective, *, previous_urls=()):
            calls.append(url)
            if url == third:
                self.assertIn(nested, previous_urls)
            return {"url":url,"status":"CHANNEL_REVIEW_REQUIRED","observed_forms":[],"public_evidence":[],
                    "navigation":{"pages_inspected":1,"domains_visited":1,"page_urls":[url],
                                  "attempted_urls":[url, nested] if url == first else [url],
                                  "errors":["HTTP_FORBIDDEN"] if url == first else [],"stop_reason":"FINISHED"}}
        with patch("agent_service.agents.credit.discovery.research_market", market), \
             patch("agent_service.agents.credit.discovery.inspect", scan), \
             patch("agent_service.agents.credit.discovery.catalog.load",return_value=[]), \
             patch("agent_service.agents.credit.discovery.catalog.save"):
            result = await _discover(None, {"amount":1000,"term_months":12})
        self.assertCountEqual(calls,[first, other, third])
        self.assertEqual(result["browser_metrics"]["unique_urls_attempted"],4)
        self.assertEqual(result["browser_metrics"]["duplicate_seed_urls_skipped"],1)
