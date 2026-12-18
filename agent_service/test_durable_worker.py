import asyncio
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from time import monotonic
import unittest
from unittest.mock import AsyncMock, patch

from .agents.credit.discovery import discover
from .core.agent import Agent, Orchestrator
from .core.checkpoints import DurableResearch
from .core.research import current_budget
from .core.tasks import investigate
from .core.worker import LeaseLost, QueueClient, QueueUnavailable, execute_lease


class WorkerTests(unittest.IsolatedAsyncioTestCase):
    def registry(self, investigate):
        registry = Orchestrator()
        registry.register(Agent("fixture", "Synthetic specialist", None, None, investigate_objective=investigate))
        return registry

    def lease(self, seconds=6):
        return {"taskId": "task", "runId": "run", "agent": "fixture",
                "objective": {"research_only": True, "amount": 1000}, "leaseSeconds": seconds}

    async def test_worker_replays_same_completion_on_transport_failure(self):
        async def specialist(report, objective):
            self.assertEqual(objective["amount"], 1000)
            report("Published product", "REVIEWED")
            return {"mode": "discovery", "value": 42}

        client = AsyncMock()
        client.post.side_effect = [None, QueueUnavailable(), None]
        await execute_lease(client, self.registry(specialist), "worker", self.lease())
        calls = client.post.await_args_list
        self.assertEqual(calls[1], calls[2])
        self.assertEqual(calls[2].args[1], {"worker": "worker", "activity": {"Published product": "REVIEWED"},
                                           "outcome": "SUCCEEDED", "result": {"mode": "discovery", "value": 42}})

    async def test_worker_stops_work_on_lease_loss_without_writing_result(self):
        cancelled = asyncio.Event()

        async def specialist(_report, _objective):
            try:
                await asyncio.Future()
            finally:
                cancelled.set()

        client = AsyncMock()
        client.post.side_effect = [None, LeaseLost()]
        await execute_lease(client, self.registry(specialist), "worker", self.lease(.12))
        self.assertTrue(cancelled.is_set())
        self.assertTrue(all(call.args[0].endswith("/heartbeat") for call in client.post.await_args_list))

    async def test_worker_does_not_start_tools_on_stale_claim(self):
        specialist = AsyncMock()
        client = AsyncMock()
        client.post.side_effect = LeaseLost()
        await execute_lease(client, self.registry(specialist), "worker", self.lease())
        specialist.assert_not_awaited()

    async def test_worker_signals_retry_for_transient_timeout(self):
        specialist = AsyncMock(side_effect=TimeoutError)
        client = AsyncMock()
        await execute_lease(client, self.registry(specialist), "worker", self.lease())
        self.assertEqual(client.post.await_args.args[1]["outcome"], "RETRY")
        self.assertEqual(client.post.await_args.args[1]["errorCode"], "INVESTIGATION_TIMEOUT")

    def test_worker_origin_must_be_internal_configuration(self):
        for invalid in ("http://public.example", "https://user@host.example", "http://127.0.0.1/path"):
            with self.assertRaises(ValueError):
                QueueClient(invalid, "example")

    async def test_checkpoint_write_replay_uses_the_same_revision_and_operation(self):
        client = AsyncMock()
        client.post.side_effect = [None, QueueUnavailable(), None, {}, None]
        specialist = AsyncMock(return_value={"mode": "discovery"})
        lease = {**self.lease(), "agent": "credit", "attempt": 1, "elapsedMillis": 0, "researchRevision": 0}
        registry = Orchestrator()
        registry.register(Agent("credit", "Fixture", None, None, investigate_objective=specialist))
        await execute_lease(client, registry, "worker", lease)
        writes = [call for call in client.post.await_args_list if call.args[0].endswith("/research")]
        self.assertEqual(len(writes), 2)
        self.assertEqual(writes[0], writes[1])
        specialist.assert_awaited_once()

    async def test_credit_resumes_confirmed_scans_and_charges_unknown_provider_calls(self):
        state = None
        first_scan = "https://one.example/prestamo"
        second_scan = "https://two.example/prestamo"
        reserved = asyncio.Event()
        first_saved = asyncio.Event()
        calls = []

        async def save(_revision, snapshot):
            nonlocal state
            state = deepcopy(snapshot)
            checkpoint = state["checkpoint"]
            if checkpoint and checkpoint.get("visited"):
                first_saved.set()

        async def search(_objective, **_options):
            budget = current_budget.get()
            ticket = await budget.authorize("search")
            await budget.settle(ticket, kind="search", total_tokens=2500)
            return {"leads": [{"url": url, "host": url.split("/")[2]} for url in (first_scan, second_scan)],
                    "search_requests": 1, "stop_reason": "READY_TO_NAVIGATE"}

        async def scan(url, _objective, *, previous_urls=()):
            calls.append(url)
            if url == second_scan and not reserved.is_set():
                await first_saved.wait()
                ticket = await current_budget.get().authorize("model")
                self.assertEqual(ticket, 2)
                reserved.set()
                await asyncio.Future()
            return {"url": url, "status": "CHANNEL_REVIEW_REQUIRED", "observed_forms": [],
                    "fields": [], "navigation": {"stop_reason": "FINISHED", "errors": [],
                                                 "page_urls": [url], "domains_visited": 1},
                    "public_evidence": [{"kind": "amount", "source": url, "text": "Desde S/ 1000"}]}

        lease = {"attempt": 1, "elapsedMillis": 0, "researchRevision": 0}
        specialist = Agent("credit", "Fixture", None, None, investigate_objective=discover)
        objective = {"amount": 1300, "research_only": True}
        with patch.dict("os.environ", {"SARELA_SEARCH_MAX_REQUESTS": "1"}), \
             patch("agent_service.agents.credit.discovery.research_market", side_effect=search) as market, \
             patch("agent_service.agents.credit.discovery.inspect", side_effect=scan), \
             patch("agent_service.agents.credit.discovery.catalog.load", return_value=[]), \
             patch("agent_service.agents.credit.discovery.catalog.save"):
            first = DurableResearch(lease, save, monotonic())
            task = asyncio.create_task(investigate(specialist, objective, None, first))
            try:
                await asyncio.wait_for(reserved.wait(), 2)
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            self.assertEqual(list(state["budget"]["pending"]), ["2"])
            with patch.dict("os.environ", {"SARELA_SEARCH_MAX_REQUESTS": "5"}):
                second = DurableResearch({**lease, "attempt": 2, "elapsedMillis": 8000, "researchState": state},
                                         save, monotonic())
            await second.save(second.checkpoint)
            result = await investigate(specialist, objective, None, second)
            market.assert_awaited_once()
            self.assertEqual(calls, [first_scan, second_scan, second_scan])
            self.assertEqual(result["mode"], "discovery")
            self.assertEqual(result["research_usage"]["reported_tokens"], 2500)
            self.assertEqual(result["research_usage"]["interrupted_calls"], 1)
            self.assertGreaterEqual(result["research_usage"]["elapsed_ms"], 8000)
            self.assertGreater(result["research_usage"]["estimated_used_tokens"], 2500)
            self.assertEqual(result["research_usage"]["cost"]["status"], "UNAVAILABLE")
            self.assertEqual(state["checkpoint"]["result"], result)
            third = DurableResearch({**lease, "attempt": 3, "elapsedMillis": 16000, "researchState": state},
                                    save, monotonic())
            replay = await investigate(specialist, objective, None, third)
            self.assertEqual(replay["results"], result["results"])
            self.assertEqual(replay["research_usage"]["attempt"], 3)
            self.assertEqual(replay["research_usage"]["reported_tokens"], 2500)
            self.assertGreaterEqual(replay["research_usage"]["elapsed_ms"], 16000)
            self.assertEqual(calls.count(second_scan), 2)

    async def test_concurrent_reservations_use_unique_tickets_after_a_call_finishes_out_of_order(self):
        held = {}

        async def write(revision, state):
            await asyncio.sleep(0)
            held[revision] = state

        budget = DurableResearch({"attempt": 1, "elapsedMillis": 0, "researchRevision": 0}, write, monotonic())
        first, second = await asyncio.gather(budget.authorize("model"), budget.authorize("model"))
        self.assertEqual({first, second}, {1, 2})
        await budget.settle(second, kind="model", total_tokens=125)
        self.assertEqual(await budget.authorize("model"), 3)
        self.assertEqual(set(held[3]["budget"]["pending"]), {"1", "3"})

    async def test_checkpoint_freezes_evidence_and_pending_actions_before_waiting_for_write_lock(self):
        write = AsyncMock()
        research = DurableResearch({"attempt": 1, "elapsedMillis": 0, "researchRevision": 0}, write, monotonic())
        pending = ["second"]
        async with research.lock:
            task = asyncio.create_task(research.save({"visited": ["first"], "pending": pending}))
            await asyncio.sleep(0)
            pending.clear()
        await task
        self.assertEqual(write.await_args.args[1]["checkpoint"], {"visited": ["first"], "pending": ["second"]})

    async def test_credit_reuses_fresh_citations_and_rechecks_expired_ones_without_sending_memory_to_tools(self):
        sources = [f"https://{host}.example/prestamo" for host in ("one", "two", "three")]
        now = datetime.now(timezone.utc)
        memory = {"preferences": [{"value": "private preference"}],
                  "candidates": [{"taskId": "historical private task"}], "payloadBytes": 1210,
                  "publicKnowledge": [
                      {"kind": "PRODUCT_TERMS", "sourceUrl": sources[1], "verification": "PUBLICLY_OBSERVED",
                       "verifiedAt": now.isoformat(), "expiresAt": (now + timedelta(hours=1)).isoformat(),
                       "content": {"statements": {"amount": ["Desde S/ 500 hasta S/ 8000"]}}},
                      {"kind": "PRODUCT_TERMS", "sourceUrl": sources[2], "verification": "EXPIRED",
                       "verifiedAt": (now - timedelta(days=3)).isoformat(),
                       "expiresAt": (now - timedelta(days=1)).isoformat(),
                       "content": {"statements": {"amount": ["Desde S/ 500 hasta S/ 99999"]}}},
                  ]}
        objective = {"purpose": "personal", "amount": 1600}
        market = AsyncMock(return_value={"leads": [{"url": url} for url in sources], "search_requests": 1,
                                         "stop_reason": "FINISHED", "refinement_stop_reason": "SATURATION"})

        async def inspect(url, received_objective, *, previous_urls=()):
            self.assertEqual(received_objective, objective)
            return {"url": url, "status": "CHANNEL_REVIEW_REQUIRED", "fields": [], "observed_forms": [],
                    "public_evidence": [{"kind": "amount", "text": "Hasta S/ 4000", "source": url}],
                    "navigation": {"stop_reason": "FINISHED", "errors": [], "page_urls": [url],
                                   "domains_visited": 1, "pages_inspected": 1}}

        specialist = Agent("credit", "Fixture", None, None, investigate_objective=discover)
        budget = DurableResearch({"attempt": 1, "elapsedMillis": 0, "researchRevision": 0}, AsyncMock(), monotonic())
        with patch("agent_service.agents.credit.discovery.research_market", market), \
             patch("agent_service.agents.credit.discovery.inspect", side_effect=inspect) as browser:
            result = await investigate(specialist, objective, None, budget, memory)
        market.assert_awaited_once()
        self.assertEqual(market.await_args.args, (objective,))
        self.assertEqual([call.args[0] for call in browser.await_args_list], [sources[0], sources[2]])
        self.assertEqual(result["memory_metrics"]["public_reused"], 1)
        self.assertEqual(result["memory_metrics"]["requires_reverification"], 1)
        self.assertEqual(result["memory_metrics"]["model_context_tokens_from_memory"], 0)
        self.assertEqual(result["amount_summary"]["highest_published"], 8000)
        self.assertNotIn("historical private task", str(budget.checkpoint))
        self.assertNotIn("private preference", str(budget.checkpoint))

    async def test_credit_reuses_observed_amount_and_term_from_fresh_product(self):
        sources = [f"https://{host}.example/prestamo" for host in ("one", "two", "three")]
        now = datetime.now(timezone.utc)
        memory = {"preferences": [{"value": "private preference"}],
                  "candidates": [{"taskId": "historical private task"}], "payloadBytes": 1210,
                  "publicKnowledge": [
                      {"kind": "PRODUCT_TERMS", "sourceUrl": sources[1], "verification": "PUBLICLY_OBSERVED",
                       "verifiedAt": now.isoformat(), "expiresAt": (now + timedelta(hours=1)).isoformat(),
                       "content": {"product_observed": True, "statements": {"amount": ["Desde S/ 500 hasta S/ 8000"], "term": ["De 3 a 36 meses"]}}},
                      {"kind": "PRODUCT_TERMS", "sourceUrl": sources[2], "verification": "EXPIRED",
                       "verifiedAt": (now - timedelta(days=3)).isoformat(),
                       "expiresAt": (now - timedelta(days=1)).isoformat(),
                       "content": {"statements": {"amount": ["Desde S/ 500 hasta S/ 99999"]}}},
                  ]}
        objective = {"purpose": "personal", "amount": 1600, "term_months": 12}
        market = AsyncMock(return_value={"leads": [{"url": url} for url in sources], "search_requests": 1,
                                         "stop_reason": "FINISHED", "refinement_stop_reason": "SATURATION"})

        async def inspect(url, received_objective, *, previous_urls=()):
            self.assertEqual(received_objective, objective)
            return {"url": url, "status": "CHANNEL_REVIEW_REQUIRED", "fields": [], "observed_forms": [],
                    "public_evidence": [{"kind": "amount", "text": "Hasta S/ 4000", "source": url}],
                    "navigation": {"stop_reason": "FINISHED", "errors": [], "page_urls": [url],
                                   "domains_visited": 1, "pages_inspected": 1}}

        specialist = Agent("credit", "Fixture", None, None, investigate_objective=discover)
        budget = DurableResearch({"attempt": 1, "elapsedMillis": 0, "researchRevision": 0}, AsyncMock(), monotonic())
        with patch("agent_service.agents.credit.discovery.research_market", market), \
             patch("agent_service.agents.credit.discovery.inspect", side_effect=inspect) as browser:
            result = await investigate(specialist, objective, None, budget, memory)
        market.assert_awaited_once()
        self.assertEqual(market.await_args.args, (objective,))
        self.assertEqual([call.args[0] for call in browser.await_args_list], [sources[0], sources[2]])
        self.assertEqual(result["memory_metrics"]["public_reused"], 1)
        self.assertEqual(result["memory_metrics"]["requires_reverification"], 1)
        self.assertEqual(result["memory_metrics"]["model_context_tokens_from_memory"], 0)
        self.assertEqual(result["amount_summary"]["highest_published"], 8000)
        self.assertNotIn("historical private task", str(budget.checkpoint))
        self.assertNotIn("private preference", str(budget.checkpoint))
