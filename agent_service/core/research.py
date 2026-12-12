"""Shared research planning, provider accounting and per-investigation limits."""
from contextvars import ContextVar
from dataclasses import dataclass, field
import json
import logging
import math
import os
from uuid import uuid4

from .budget import integer_env

logger = logging.getLogger(__name__)
current_budget = ContextVar("research_budget", default=None)
current_research = ContextVar("durable_research", default=None)


class ResearchPersistenceError(RuntimeError):
    """The active attempt cannot confirm its durable state."""


@dataclass
class ResearchPlan:
    objective: dict
    tools: frozenset
    criteria: dict
    constraints: tuple
    stages: tuple
    limits: dict = field(default_factory=dict)
    evidence: dict = field(default_factory=dict)
    stage: str | None = None

    def __post_init__(self):
        if len(self.stages) > 8 or len(set(self.stages)) != len(self.stages) or not set(self.stages) <= self.tools:
            raise ValueError("Invalid research stages")
        if len(self.criteria) > 12 or any(type(value) is not int or value < 1 for value in self.criteria.values()):
            raise ValueError("Invalid evidence criteria")
        if len(self.limits) > 12 or any(type(value) is not int or value < 1 for value in self.limits.values()):
            raise ValueError("Invalid research limits")

    def observe(self, **counts):
        self.evidence.update({key: counts[key] for key in self.criteria if key in counts})

    def enter(self, stage):
        if stage not in self.stages:
            raise ValueError("Stage not authorized")
        self.stage = stage

    @property
    def gaps(self):
        return [key for key, minimum in self.criteria.items() if self.evidence.get(key, 0) < minimum]

    def snapshot(self):
        return {"stages": list(self.stages), "completion_criteria": self.criteria,
                "stage": self.stage, "evidence": dict(self.evidence), "gaps": self.gaps,
                "constraints": list(self.constraints), "budget": self.limits,
                "pending_actions": list(self.stages[self.stages.index(self.stage) + 1:]) if self.stage else list(self.stages)}


def provider_usage(data):
    usage = data.get("usage") or {}
    details = usage.get("input_tokens_details") or usage.get("prompt_tokens_details") or {}
    output = usage.get("output_tokens_details") or usage.get("completion_tokens_details") or {}
    values = {
        "input_tokens": usage.get("input_tokens", usage.get("prompt_tokens")),
        "output_tokens": usage.get("output_tokens", usage.get("completion_tokens")),
        "cached_tokens": details.get("cached_tokens"),
        "reasoning_tokens": output.get("reasoning_tokens"),
        "total_tokens": usage.get("total_tokens"),
    }
    return {key: value for key, value in values.items() if type(value) is int and value >= 0}


@dataclass
class UsageBudget:
    id: str = field(default_factory=lambda: uuid4().hex)
    tokens: int = field(default_factory=lambda: integer_env("SARELA_RESEARCH_TOKENS", 100000, 1000, 1000000))
    calls: int = field(default_factory=lambda: integer_env("SARELA_RESEARCH_CALLS", 32, 1, 120))
    records: list = field(default_factory=list)
    pending: dict = field(default_factory=dict)
    next_ticket: int = 1

    def reserve(self, kind):
        estimate = (integer_env("SARELA_SEARCH_TOKEN_RESERVE", 11000, 1000, 80000) if kind == "search"
                    else integer_env("SARELA_MODEL_TOKEN_RESERVE", 4000, 500, 40000))
        used = sum(row.get("total_tokens", row["reserved_tokens"]) for row in self.records)
        if len(self.records) + len(self.pending) >= self.calls or used + sum(self.pending.values()) + estimate > self.tokens:
            return None
        ticket = self.next_ticket
        self.next_ticket += 1
        self.pending[ticket] = estimate
        return ticket

    def finish(self, ticket, **row):
        row.update(call_id=ticket, reserved_tokens=self.pending.pop(ticket))
        self.records.append(row)
        logger.info("research_usage id=%s %s", self.id, row)

    async def authorize(self, kind):
        return self.reserve(kind)

    async def settle(self, ticket, **row):
        self.finish(ticket, **row)

    def snapshot(self):
        return {"id": self.id, "token_limit": self.tokens, "call_limit": self.calls,
                "calls": len(self.records), "unreported_calls": sum("total_tokens" not in r for r in self.records),
                "reported_tokens": sum(r.get("total_tokens", 0) for r in self.records),
                "cost": estimate_cost(self.records)}


def estimate_cost(records):
    """Rates by operation and effective model. Never infer a rate or tool charge."""
    try:
        rates = json.loads(os.getenv("SARELA_RESEARCH_RATES_JSON", "{}"))
        total = 0.0
        for row in records:
            rate = rates[row["kind"]][row["model"]]
            cached = row["cached_tokens"]
            tool_cost = row["billed_searches"] * rate["per_search_usd"] if row["kind"] == "search" else 0
            prices = [rate[key] for key in ("input_per_million", "cached_per_million", "output_per_million")]
            if any(not math.isfinite(price) or price < 0 for price in [*prices, tool_cost]) or cached > row["input_tokens"]:
                raise ValueError("Invalid rate or usage")
            total += ((row["input_tokens"] - cached) * prices[0] + cached * prices[1]
                      + row["output_tokens"] * prices[2]) / 1000000 + tool_cost
        if records and math.isfinite(total):
            return {"status": "ESTIMATED", "usd": round(total, 8)}
    except (ValueError, KeyError, TypeError, OverflowError):
        pass
    return {"status": "UNAVAILABLE", "usd": None}
