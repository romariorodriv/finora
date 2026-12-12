"""Credit's durable research state for one leased attempt."""
import asyncio
from copy import deepcopy
from time import monotonic

from .budget import investigation_seconds, market_seconds, search_budget
from .research import ResearchPersistenceError, UsageBudget, estimate_cost


class DurableResearch(UsageBudget):
    def __init__(self, lease, write, started):
        super().__init__()
        state = lease.get("researchState")
        self.checkpoint = state["checkpoint"] if state else None
        self.attempt = lease["attempt"]
        self.revision = lease["researchRevision"]
        self.started = started
        self.prior_ms = lease["elapsedMillis"]
        self.write = write
        self.lock = asyncio.Lock()
        self.uncertain = False
        self.pending_kinds = {}
        self.seconds = investigation_seconds()
        self.market_seconds = market_seconds()
        self.search_limit = search_budget()
        if state:
            saved = state["budget"]
            self.id = saved["id"]
            self.tokens = saved["tokens"]
            self.calls = saved["calls"]
            self.seconds = saved["seconds"]
            self.market_seconds = saved["market_seconds"]
            self.search_limit = saved["search_limit"]
            self.records = deepcopy(saved["records"])
            self.next_ticket = saved["next_ticket"]
            # The provider may have received any request whose reservation survived.
            for key, row in saved["pending"].items():
                ticket = int(key)
                self.pending[ticket] = row["tokens"]
                self.finish(ticket, kind=row["kind"], status="INTERRUPTED", attempt=row["attempt"],
                            tools=["web_search"] if row["kind"] == "search" else [])

    @property
    def elapsed_ms(self):
        return self.prior_ms + round((monotonic() - self.started) * 1000)

    @property
    def searches(self):
        return sum(row["kind"] == "search" for row in self.records) + list(self.pending_kinds.values()).count("search")

    def ensure_writable(self):
        if self.uncertain:
            raise ResearchPersistenceError("Research state could not be confirmed")

    async def _persist(self):
        self.ensure_writable()
        state = {"version": 1, "checkpoint": self.checkpoint, "budget": {
            "id": self.id, "tokens": self.tokens, "calls": self.calls, "seconds": self.seconds,
            "market_seconds": self.market_seconds, "search_limit": self.search_limit,
            "elapsed_ms": self.elapsed_ms, "next_ticket": self.next_ticket,
            "records": self.records, "pending": {
                str(ticket): {"tokens": amount, "kind": self.pending_kinds[ticket], "attempt": self.attempt}
                for ticket, amount in self.pending.items()}}}
        try:
            await self.write(self.revision, deepcopy(state))
        except (asyncio.CancelledError, ResearchPersistenceError):
            self.uncertain = True
            raise
        self.revision += 1

    async def save(self, checkpoint):
        # Freeze the evidence and its pending actions together before waiting for another write.
        checkpoint = deepcopy(checkpoint)
        async with self.lock:
            self.ensure_writable()
            self.checkpoint = checkpoint
            await self._persist()

    async def authorize(self, kind):
        async with self.lock:
            self.ensure_writable()
            if self.elapsed_ms >= self.seconds * 1000 or (kind == "search" and self.searches >= self.search_limit):
                return None
            ticket = self.reserve(kind)
            if ticket is not None:
                self.pending_kinds[ticket] = kind
                await self._persist()
            return ticket

    async def settle(self, ticket, **row):
        async with self.lock:
            self.ensure_writable()
            self.pending_kinds.pop(ticket)
            self.finish(ticket, attempt=self.attempt, **row)
            self.records[-1]["cost"] = estimate_cost([self.records[-1]])
            await self._persist()

    def snapshot(self):
        snapshot = super().snapshot()
        costs = [row.get("cost", {}).get("usd") for row in self.records]
        cost = ({"status": "ESTIMATED", "usd": round(sum(costs), 8)}
                if costs and all(value is not None for value in costs) and not self.pending else
                {"status": "UNAVAILABLE", "usd": None})
        return {**snapshot, "cost": cost, "attempt": self.attempt, "elapsed_ms": self.elapsed_ms,
                "pending_calls": len(self.pending), "reserved_tokens": sum(self.pending.values()),
                "estimated_used_tokens": sum(row.get("total_tokens", row["reserved_tokens"]) for row in self.records),
                "interrupted_calls": sum(row.get("status") == "INTERRUPTED" for row in self.records)}
