"""Stateless specialist execution and summary helpers."""
import asyncio
import copy
import math

from .budget import investigation_seconds
from .memory import current_memory
from .research import current_research


async def investigate(agent, objective, report, research=None, memory=None):
    if agent.investigate_objective and objective:
        work = agent.investigate_objective(report, objective)
    elif agent.investigate_with_progress:
        work = agent.investigate_with_progress(report)
    else:
        work = agent.investigate()
    token = current_research.set(research)
    memory_token = current_memory.set(memory)
    try:
        remaining = research.seconds - research.elapsed_ms / 1000 if research else investigation_seconds()
        # Give an exhausted Credit task time to assemble and save its partial result.
        return await asyncio.wait_for(work, timeout=max(10, remaining))
    finally:
        current_memory.reset(memory_token)
        current_research.reset(token)


def finish_summary(agent, job, amount, consent, term_months=None):
    if (job["state"] != "WAITING_DATA" or consent is not True or not math.isfinite(amount)
            or not 0.01 <= amount <= 1000000
            or (term_months is not None and (type(term_months) is not int or not 1 <= term_months <= 120))):
        raise ValueError("Invalid state")
    objective = job.get("objective") or {}
    if any(key in objective for key in ("amount", "term_months")) and (
            amount != objective.get("amount") or term_months != objective.get("term_months")):
        raise ValueError("Objective changed; start a new investigation")
    result = copy.deepcopy(job["result"])
    if term_months is not None:
        result["requested_term_months"] = term_months
    return agent.finish(result, amount, consent)
