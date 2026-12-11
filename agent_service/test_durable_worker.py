import asyncio
import unittest
from unittest.mock import AsyncMock

from .core.agent import Agent, Orchestrator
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
